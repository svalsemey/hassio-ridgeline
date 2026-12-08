"""Relief of the terrain around the observer, drawn as SVG lines.

Nothing here imports Home Assistant. From the rays of terrain.ray_grid:
- the profile is the highest apparent angle of every ray of the full turn (0
  for a ray without data); the skyline of the frame is drawn from it, at the
  distance of that highest sample;
- silhouettes are the crests of nearer relief seen against higher terrain
  behind them, chained across adjacent azimuths by distance continuity;
- foreground detail, within FINE_RANGE_M, is made of the spurs and gullies
  across the rays and of the slope breaks along them.

Every line is drawn from two cues. Depth fades the stroke logarithmically
with the distance of the terrain; significance, in [0, 1], scales it down for
the lines marking little relief. Lines are cut into runs of constant stroke,
and the runs are grouped into one path per stroke class, lightest first.
Widths are screen pixels (non-scaling strokes), so the drawing keeps the same
weight whatever the size of the card displaying it. Each path also carries its
width as the --w custom property, from which the style sheet of the document
scales the weight of the drawing without computing the relief again.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
import math
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Final

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
import numpy.typing as npt

from .const import NEAR_STEP_M, RADIUS_M
from .models import Frame, Relief, Site
from .svg import path_data, simplify
from .terrain import FloatArray, TileKey, fine_count, ray_grid, visibility

# One point of a drawn line: azimuth (deg, unwrapped across north from the
# left edge of the frame), apparent angle (deg), distance (m) and
# significance in [0, 1] (1 for the skyline, less for minor relief).
type LinePoint = tuple[float, float, float, float]
type Line = list[LinePoint]
# A crest or slope break on a ray: distance (m), angle (deg), significance.
type Crest = tuple[float, float, float]
type Float32Array = npt.NDArray[np.float32]
type BoolArray = npt.NDArray[np.bool]

## Strokes

# Depth scale: the near values at _NEAR_DISTANCE_M, the far values at
# _FAR_DISTANCE_M, the farthest relief actually visible rather than the ray
# length; the far values stay legible on small screens.
_NEAR_DISTANCE_M: Final = 300.0
_FAR_DISTANCE_M: Final = 50_000.0
_WIDTH_NEAR: Final = 3.5
_WIDTH_FAR: Final = 1.3
_WIDTH_MIN: Final = 0.5
_OPACITY_NEAR: Final = 1.0
_OPACITY_FAR: Final = 0.6
# Significance scales the stroke down to _DETAIL_MIN_SCALE: the skyline is
# fully significant, a silhouette hiding less than _PROMINENCE_FULL_DEG of
# terrain or a faint spur is drawn lighter whatever its distance.
_DETAIL_MIN_SCALE: Final = 0.3
_PROMINENCE_FULL_DEG: Final = 1.0
# A line is cut into runs of constant stroke once its width drifts by more
# than _WEIGHT_STEP x _WIDTH_NEAR or its opacity by more than _WEIGHT_STEP.
_WEIGHT_STEP: Final = 0.02
# Runs are simplified within a third of a pixel, invisible at any zoom of a
# non-scaling stroke.
_SIMPLIFY_PX: Final = 0.3
_GROUP: Final = (
    '<g class="l" fill="none" stroke-linejoin="round" stroke-linecap="round">',
    "</g>",
)

## Silhouettes

# Ignore the immediate surroundings, require a hidden stretch of at least
# _RIDGE_MIN_GAP_DEG behind the crest, chain crests of adjacent azimuths when
# their distances differ by at most _RIDGE_DISTANCE_TOLERANCE (relative),
# bridge up to _RIDGE_MAX_GAP_COLUMNS azimuths without a match and keep lines
# spanning _RIDGE_MIN_SPAN_DEG. The same tolerance tells a jump to another
# relief along a line.
_RIDGE_MIN_DISTANCE_M: Final = 200.0
_RIDGE_MIN_GAP_DEG: Final = 0.05
_RIDGE_DISTANCE_TOLERANCE: Final = 0.2
_RIDGE_MAX_GAP_COLUMNS: Final = 2
_RIDGE_MIN_SPAN_DEG: Final = 1.0

## Foreground detail

# Facing-slope detail within FINE_RANGE_M: a visible cell is a spur (gully)
# when it is the highest (lowest) of its distance over +/- _DETAIL_WINDOW_M
# across the rays (at most _DETAIL_MAX_HALF_WINDOW rays) and stands at least
# _DETAIL_RELIEF_MIN_M above (below) the mean of the window's ends;
# _DETAIL_RELIEF_FULL_M of relief gives the significance
# _DETAIL_SIGNIFICANCE_MAX. Cells chain along the distance, drifting sideways
# by up to _DETAIL_DRIFT x NEAR_STEP_M per step, and lines shorter than
# _DETAIL_MIN_POINTS are dropped.
_DETAIL_WINDOW_M: Final = 60.0
_DETAIL_MAX_HALF_WINDOW: Final = 25
_DETAIL_RELIEF_MIN_M: Final = 3.0
_DETAIL_RELIEF_FULL_M: Final = 15.0
_DETAIL_SIGNIFICANCE_MAX: Final = 0.6
_DETAIL_DRIFT: Final = 2.0
_DETAIL_MIN_POINTS: Final = 4
# Slope breaks along the rays within FINE_RANGE_M: a visible cell where the
# ground slope, measured over _BREAK_BASELINE steps on each side, changes by
# at least _BREAK_SLOPE_MIN (rise over run) is a convex or concave break;
# _BREAK_SLOPE_FULL gives the significance _DETAIL_SIGNIFICANCE_MAX. Breaks
# chain across azimuths like silhouettes, but only within _BREAK_LINK_STEPS x
# NEAR_STEP_M of distance (a step in distance would draw a stair), and lines
# narrower than _BREAK_MIN_SPAN_DEG are dropped.
_BREAK_BASELINE: Final = 3
_BREAK_SLOPE_MIN: Final = 0.25
_BREAK_SLOPE_FULL: Final = 0.8
_BREAK_LINK_STEPS: Final = 1.5
_BREAK_MIN_SPAN_DEG: Final = 1.5


def _stroke(distance: float, significance: float) -> tuple[float, float]:
    """Return the stroke width (screen px) and opacity of a line point."""
    nearness = 1 - min(
        1.0,
        max(
            0.0,
            math.log(max(distance, 1) / _NEAR_DISTANCE_M)
            / math.log(_FAR_DISTANCE_M / _NEAR_DISTANCE_M),
        ),
    )
    scale = _DETAIL_MIN_SCALE + (1 - _DETAIL_MIN_SCALE) * min(
        1.0, max(0.0, significance)
    )
    return (
        max(_WIDTH_MIN, (_WIDTH_FAR + (_WIDTH_NEAR - _WIDTH_FAR) * nearness) * scale),
        (_OPACITY_FAR + (_OPACITY_NEAR - _OPACITY_FAR) * nearness) * scale,
    )


def _gather(
    indices: npt.NDArray[np.intp],
    significance: FloatArray | Float32Array,
    angles: Float32Array,
    distances: FloatArray,
) -> list[list[Crest]]:
    """Return the crests at flat indices of a column x distance grid, per column.

    Ascending indices give the crests of each column nearest first.
    """
    columns: list[list[Crest]] = [[] for _ in range(len(angles))]
    rows, samples = np.divmod(indices, angles.shape[1])
    for column, distance, angle, weight in zip(
        rows.tolist(),
        distances[samples].tolist(),
        np.take(angles, indices).tolist(),
        significance.tolist(),
        strict=True,
    ):
        columns[column].append((distance, angle, weight))
    return columns


def _crests(
    angles: Float32Array, visible: BoolArray, distances: FloatArray
) -> list[list[Crest]]:
    """Return the crests of nearer relief seen against higher terrain, per column.

    Walking away from the site, a crest is the last visible sample before the
    terrain dips out of sight. It is kept when it lies at least
    _RIDGE_MIN_DISTANCE_M away, when the hidden stretch behind it is at least
    _RIDGE_MIN_GAP_DEG deep and when a farther, higher relief re-emerges,
    which rules out the skyline itself. That depth, relative to
    _PROMINENCE_FULL_DEG, is its significance.
    """
    starts = np.flatnonzero(visible)
    # Every visible sample starts a stretch running up to the next visible
    # one, whose depth is set by its lowest hidden sample; voids are skipped.
    depths = np.take(angles, starts) - np.minimum.reduceat(
        np.where(visible | np.isnan(angles), np.inf, angles).ravel(), starts
    )
    rows, samples = np.divmod(starts, angles.shape[1])
    keep = (
        np.append(rows[1:] == rows[:-1], False)
        & (depths >= _RIDGE_MIN_GAP_DEG)
        & (distances[samples] >= _RIDGE_MIN_DISTANCE_M)
    )
    return _gather(
        starts[keep],
        np.minimum(1.0, depths[keep] / _PROMINENCE_FULL_DEG),
        angles,
        distances,
    )


def _breaks(
    heights: Float32Array,
    angles: Float32Array,
    visible: BoolArray,
    distances: FloatArray,
) -> tuple[list[list[Crest]], ...]:
    """Return the convex and the concave slope breaks along the rays, per column.

    The ground slope is measured over _BREAK_BASELINE samples before and after
    each visible cell; a change of at least _BREAK_SLOPE_MIN that is also a
    local maximum of change along the ray marks a break, convex when the
    slope eases with the distance, concave when it steepens. Cells too close
    to the ends of the rays, or with a void within the baselines, have no
    change.
    """
    base, here = _BREAK_BASELINE, heights[:, _BREAK_BASELINE:-_BREAK_BASELINE]
    change = np.zeros_like(heights)
    change[:, base:-base] = np.nan_to_num(
        np.where(
            visible[:, base:-base] & (distances[base:-base] >= _RIDGE_MIN_DISTANCE_M),
            ((here - heights[:, : -2 * base]) - (heights[:, 2 * base :] - here))
            / (base * NEAR_STEP_M),
            0.0,
        )
    )
    magnitude = np.abs(change)
    peak = np.zeros_like(visible)
    peak[:, 1:-1] = (magnitude[:, 1:-1] >= _BREAK_SLOPE_MIN) & (
        magnitude[:, 1:-1] >= np.maximum(magnitude[:, :-2], magnitude[:, 2:])
    )
    significance = _DETAIL_SIGNIFICANCE_MAX * np.minimum(
        1.0, magnitude / _BREAK_SLOPE_FULL
    )
    return tuple(
        _gather(np.flatnonzero(found), significance[found], angles, distances)
        for found in (peak & (change > 0), peak & (change < 0))
    )


def _relief_cells(
    heights: Float32Array,
    angles: Float32Array,
    visible: BoolArray,
    distances: FloatArray,
    frame: Frame,
) -> Float32Array:
    """Return the signed significance of the spur (+) and gully (-) cells.

    Across each distance, a visible cell at or above the bottom of the frame
    is a spur when it is the highest of its window and stands at least
    _DETAIL_RELIEF_MIN_M above the mean of the window's ends; a gully is the
    mirror case. A window holding a void is rejected, and so are the columns
    closer to the edges than the half window.
    """
    cells = np.zeros_like(heights)
    halves = np.where(
        distances >= _RIDGE_MIN_DISTANCE_M,
        np.clip(
            np.round(_DETAIL_WINDOW_M / (distances * math.radians(frame.step_deg))),
            1,
            _DETAIL_MAX_HALF_WINDOW,
        ),
        0,
    ).astype(np.intp)
    for half in np.unique(halves[halves > 0]).tolist():
        block = heights[:, index := np.flatnonzero(halves == half)]
        centre = block[half:-half]
        relief = centre - (block[: -2 * half] + block[2 * half :]) / 2
        windows = sliding_window_view(block, 2 * half + 1, axis=0)
        cells[half:-half, index] = np.where(
            visible[half:-half, index]
            & (angles[half:-half, index] >= frame.elevation_min)
            & (np.abs(relief) >= _DETAIL_RELIEF_MIN_M)
            & np.where(
                relief > 0,
                centre >= windows.max(axis=-1),
                centre <= windows.min(axis=-1),
            ),
            np.copysign(
                _DETAIL_SIGNIFICANCE_MAX
                * np.minimum(1.0, np.abs(relief) / _DETAIL_RELIEF_FULL_M),
                relief,
            ),
            0.0,
        )
    return cells


def _claim(gaps: Iterable[float], taken: set[int], limit: float) -> int | None:
    """Return the index of the free open line with the smallest gap, and take it.

    None when every free line is farther than limit; ties go to the oldest
    line.
    """
    gap, index = min(
        ((gap, index) for index, gap in enumerate(gaps) if index not in taken),
        default=(math.inf, -1),
    )
    if gap > limit:
        return None
    taken.add(index)
    return index


def _relief_lines(
    cells: Float32Array,
    angles: Float32Array,
    azimuths: Sequence[float],
    distances: FloatArray,
    step_deg: float,
) -> list[Line]:
    """Chain the spur and gully cells into lines along the distance.

    A cell continues the open line of its kind whose last cell is nearest
    across the rays, within the sideways drift a slope can make over one
    step; a line stays open over one distance without a cell.
    """
    closed: list[Line] = []
    # Open lines: points, spur (or gully), last column and last distance index.
    open_lines: list[tuple[Line, bool, int, int]] = []
    for row in np.flatnonzero(distances >= _RIDGE_MIN_DISTANCE_M).tolist():
        distance = float(distances[row])
        shift = (
            math.ceil(_DETAIL_DRIFT * NEAR_STEP_M / (distance * math.radians(step_deg)))
            + 1
        )
        continued: list[tuple[Line, bool, int, int]] = []
        taken: set[int] = set()
        columns = np.flatnonzero(cells[:, row])
        for column, value, angle in zip(
            columns.tolist(),
            cells[columns, row].tolist(),
            angles[columns, row].tolist(),
            strict=True,
        ):
            index = _claim(
                (
                    abs(last - column) if spur == (value > 0) else math.inf
                    for _, spur, last, _ in open_lines
                ),
                taken,
                shift,
            )
            (points := [] if index is None else open_lines[index][0]).append(
                (azimuths[column], angle, distance, abs(value))
            )
            continued.append((points, value > 0, column, row))
        for index, line in enumerate(open_lines):
            if index in taken:
                continue
            if row - line[3] <= 1:
                continued.append(line)
            else:
                closed.append(line[0])
        open_lines = continued
    return [
        points
        for points in (*closed, *(line[0] for line in open_lines))
        if len(points) >= _DETAIL_MIN_POINTS
    ]


def _link(
    azimuths: Sequence[float],
    columns: Sequence[list[Crest]],
    min_span: float,
    tolerance: float | None = None,
) -> list[Line]:
    """Chain the crests of adjacent azimuths into lines by distance continuity.

    Each crest continues the open line whose last point is nearest in
    distance, within tolerance (m) or, when omitted,
    _RIDGE_DISTANCE_TOLERANCE of its distance; a line closes once more than
    _RIDGE_MAX_GAP_COLUMNS consecutive azimuths bring it no crest. Lines
    narrower than min_span (deg) are dropped; azimuths are unwrapped, so a
    line may cross north.
    """
    closed: list[Line] = []
    # Open lines with the number of consecutive azimuths they have missed.
    open_lines: list[tuple[Line, int]] = []
    for azimuth, crests in zip(azimuths, columns, strict=True):
        continued: list[tuple[Line, int]] = []
        taken: set[int] = set()
        for distance, angle, significance in crests:
            index = _claim(
                (abs(points[-1][2] - distance) for points, _ in open_lines),
                taken,
                _RIDGE_DISTANCE_TOLERANCE * distance
                if tolerance is None
                else tolerance,
            )
            (points := [] if index is None else open_lines[index][0]).append(
                (azimuth, angle, distance, significance)
            )
            continued.append((points, 0))
        for index, (points, missed) in enumerate(open_lines):
            if index in taken:
                continue
            if missed < _RIDGE_MAX_GAP_COLUMNS:
                continued.append((points, missed + 1))
            else:
                closed.append(points)
        open_lines = continued
    return [
        points
        for points in (*closed, *(points for points, _ in open_lines))
        if points[-1][0] - points[0][0] >= min_span
    ]


def _in_frame(frame: Frame, points: Sequence[LinePoint]) -> bool:
    """Tell whether points reach the elevation range of the frame."""
    return (
        max(point[1] for point in points) >= frame.elevation_min
        and min(point[1] for point in points) <= frame.elevation_max
    )


def _runs(line: Line) -> list[Line]:
    """Cut a line into runs of constant stroke.

    A run ends where the distance jumps to another relief or where the
    stroke drifts away from the run's first point. Consecutive runs share
    the joining segment's end point so the line stays closed; at a jump that
    segment is the occluding edge and goes to the nearer relief.
    """
    strokes = [_stroke(point[2], point[3]) for point in line]
    runs: list[Line] = []
    start = 0
    for index in range(1, len(line)):
        previous, current = line[index - 1][2], line[index][2]
        jump = abs(current - previous) > _RIDGE_DISTANCE_TOLERANCE * current
        if (
            jump
            or abs(strokes[index][0] - strokes[start][0]) > _WEIGHT_STEP * _WIDTH_NEAR
            or abs(strokes[index][1] - strokes[start][1]) > _WEIGHT_STEP
        ):
            nearer_next = jump and current < previous
            runs.append(line[start : index if nearer_next else index + 1])
            start = index - 1 if nearer_next else index
    runs.append(line[start:])
    return [run for run in runs if len(run) > 1]


def _body(frame: Frame, lines: Iterable[Line]) -> str:
    """Return the SVG group of the relief lines, one path per stroke class.

    A run takes the stroke of its median distance and significance, quantized
    to 0.1 px of width and 0.05 of opacity; runs out of the elevation range
    of the frame are left out. Classes are written lightest first, so the
    bold near relief is drawn over the faint far one.
    """
    classes: defaultdict[tuple[float, float], list[str]] = defaultdict(list)
    for run in (run for line in lines for run in _runs(line) if _in_frame(frame, run)):
        width, opacity = _stroke(
            median(point[2] for point in run), median(point[3] for point in run)
        )
        classes[round(width, 1), round(opacity * 20) / 20].append(
            path_data(
                simplify(
                    [
                        frame.xy(azimuth - frame.azimuth_min, angle)
                        for azimuth, angle, _, _ in run
                    ],
                    _SIMPLIFY_PX,
                )
            )
        )
    # vector-effect is not inherited, so it stays on every path. The style
    # sheet scales the stroke from --w; the presentation attribute keeps the
    # reference width where CSS variables are not supported.
    return "".join(
        f'<path stroke-width="{width:g}" style="--w:{width:g}"'
        f' stroke-opacity="{opacity:g}"'
        f' vector-effect="non-scaling-stroke" d="{"".join(paths)}"/>'
        for (width, opacity), paths in sorted(classes.items())
    ).join(_GROUP)


def compute_relief(
    site: Site,
    frame: Frame,
    tiles: Mapping[TileKey, Path],
    radius: float = RADIUS_M,
) -> Relief:
    """Compute the relief of a site seen through a frame.

    The profile covers the full turn, one ray per frame step, rounded to 0.01
    degree; it keeps the real angle of the highest sample, negative from a
    summit, and is 0 on a ray without data, drawn at the end of the ray. The
    frame columns are the rays from its left edge, with azimuths unwrapped
    across north. Spurs and gullies are searched over a margin of rays on
    each side of the frame, so they reach its edges. Raises TerrainError for
    an unusable tile file.
    """
    start = perf_counter()
    grid = ray_grid(site, tiles, frame.step_deg, radius)
    filled = np.where(np.isnan(grid.angles), -np.inf, grid.angles)
    found = np.isfinite(best := filled.max(axis=1).astype(np.float64))
    profile = np.where(found, np.round(best, 2) + 0.0, 0.0).tolist()
    # The skyline lies at the distance of the highest sample of each ray.
    reach = np.where(
        found, grid.distances[filled.argmax(axis=1)], float(radius)
    ).tolist()
    pad, fine, azimuths = _DETAIL_MAX_HALF_WINDOW, fine_count(), frame.azimuths
    rows = (frame.ray_indices[0] + np.arange(-pad, frame.columns + 1 + pad)) % (
        frame.rays
    )
    angles = grid.angles[rows]
    visible = visibility(angles)
    heights, near = grid.heights[rows, :fine], grid.distances[:fine]
    inner = slice(pad, -pad)
    skyline: Line = [
        (azimuth, profile[ray], reach[ray], 1.0)
        for azimuth, ray in zip(azimuths, frame.ray_indices, strict=True)
    ]
    silhouettes = [
        line
        for line in _link(
            azimuths,
            _crests(angles[inner], visible[inner], grid.distances),
            _RIDGE_MIN_SPAN_DEG,
        )
        if _in_frame(frame, line)
    ]
    details = [
        line
        for line in (
            *_relief_lines(
                _relief_cells(
                    heights, angles[:, :fine], visible[:, :fine], near, frame
                )[inner],
                angles[inner, :fine],
                azimuths,
                near,
                frame.step_deg,
            ),
            *(
                line
                for breaks in _breaks(
                    heights[inner], angles[inner, :fine], visible[inner, :fine], near
                )
                for line in _link(
                    azimuths,
                    breaks,
                    _BREAK_MIN_SPAN_DEG,
                    _BREAK_LINK_STEPS * NEAR_STEP_M,
                )
            ),
        )
        if _in_frame(frame, line)
    ]
    return Relief(
        profile=tuple(profile),
        ground=frame.ground((point[0], point[1]) for point in skyline),
        body=_body(frame, (skyline, *silhouettes, *details)),
        observer_altitude=grid.observer_altitude,
        site_ground=grid.site_ground,
        tiles=len(tiles),
        voids=grid.voids,
        silhouettes=len(silhouettes),
        details=len(details),
        duration=round(perf_counter() - start, 3),
    )
