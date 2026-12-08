"""Tests for the relief extraction and its SVG body."""

from collections.abc import Callable
from functools import cache, partial
from itertools import pairwise
import math
from pathlib import Path
import re

from custom_components.ridgeline.const import TERRESTRIAL_REFRACTION
from custom_components.ridgeline.models import Frame, Relief, Site
from custom_components.ridgeline.relief import (
    Line,
    _breaks,
    _crests,
    _link,
    _relief_lines,
    _runs,
    _stroke,
    compute_relief,
)
from custom_components.ridgeline.svg import Point
from custom_components.ridgeline.terrain import (
    EARTH_RADIUS_M,
    TerrainError,
    TileKey,
    ray_grid,
)
import numpy as np
import pytest

from .synthetic import SITE, TEST_RADIUS, coastal_tile, write_tile

KEY: TileKey = (45, 6)
NORTH = Frame(azimuth_min=300, azimuth_max=60)
FULL_TURN = Frame(azimuth_min=0, azimuth_max=0)
FRAMES = [Frame(), NORTH, FULL_TURN]
GROUP = '<g class="l" fill="none" stroke-linejoin="round" stroke-linecap="round">'
NUMBER = re.compile(r"-?(?:\d+\.?\d*|\.\d+)")
PATH = re.compile(
    r'<path stroke-width="([^"]+)" style="--w:\1" stroke-opacity="([^"]+)"'
    r' vector-effect="non-scaling-stroke" d="(M[^"]+)"/>'
)


@pytest.fixture(name="tiles", scope="module")
def tiles_fixture(tmp_path_factory: pytest.TempPathFactory) -> dict[TileKey, Path]:
    """Return the raw synthetic tile around the test site."""
    return {KEY: write_tile(tmp_path_factory.mktemp("tiles"), KEY)}


@pytest.fixture(name="relief_of", scope="module")
def relief_of_fixture(tiles: dict[TileKey, Path]) -> Callable[[Frame], Relief]:
    """Return a function computing the relief of the synthetic tile, once per frame."""
    return cache(partial(compute_relief, SITE, tiles=tiles, radius=TEST_RADIUS))


def _subpaths(data: str) -> list[list[Point]]:
    """Return the absolute points of every subpath of relative path data."""
    subpaths: list[list[Point]] = []
    for part in data.split("M")[1:]:
        values = [float(value) for value in NUMBER.findall(part)]
        points = [(values[0], values[1])]
        for dx, dy in zip(values[2::2], values[3::2], strict=True):
            points.append((points[-1][0] + dx, points[-1][1] + dy))
        subpaths.append(points)
    return subpaths


def test_profile(
    relief_of: Callable[[Frame], Relief], tiles: dict[TileKey, Path]
) -> None:
    """Test the profile: highest angle of every ray of the full turn, rounded."""
    relief = relief_of(Frame())
    grid = ray_grid(SITE, tiles, 0.2, TEST_RADIUS)
    assert relief.profile == tuple(
        np.round(np.nanmax(grid.angles.astype(np.float64), axis=1), 2).tolist()
    )
    assert len(relief.profile) == 1800
    assert 5 < min(relief.profile) < max(relief.profile) < 20
    assert relief.horizon(45.1) == pytest.approx(
        (relief.profile[225] + relief.profile[226]) / 2
    )
    assert relief_of(NORTH).profile == relief_of(FULL_TURN).profile == relief.profile


def test_statistics(
    relief_of: Callable[[Frame], Relief], tiles: dict[TileKey, Path]
) -> None:
    """Test the description of the computation."""
    relief = relief_of(Frame())
    assert (relief.observer_altitude, relief.site_ground) == (502, 500)
    assert relief.tiles == 1
    assert relief.voids == ray_grid(SITE, tiles, 0.2, TEST_RADIUS).voids > 0
    assert relief.silhouettes > 0
    assert relief.details > 0
    assert 0 <= relief.duration < 60


def test_deterministic(
    relief_of: Callable[[Frame], Relief], tiles: dict[TileKey, Path]
) -> None:
    """Test that the same site and frame always give the same relief."""
    assert {
        **compute_relief(SITE, Frame(), tiles, TEST_RADIUS).as_dict(),
        "duration": 0,
    } == {**relief_of(Frame()).as_dict(), "duration": 0}


@pytest.mark.parametrize("frame", FRAMES)
def test_ground(relief_of: Callable[[Frame], Relief], frame: Frame) -> None:
    """Test that the ground outline follows the skyline of the frame."""
    relief = relief_of(frame)
    assert relief.ground == frame.ground(
        (azimuth, relief.profile[ray])
        for azimuth, ray in zip(frame.azimuths, frame.ray_indices, strict=True)
    )
    assert relief.ground.startswith("M0 760l")


@pytest.mark.parametrize("frame", FRAMES)
def test_body(relief_of: Callable[[Frame], Relief], frame: Frame) -> None:
    """Test the relief body: one path per stroke class, lightest first, in frame."""
    relief = relief_of(frame)
    body = relief.body
    assert re.fullmatch(f"{re.escape(GROUP)}(?:{PATH.pattern})+</g>", body)
    paths = PATH.findall(body)
    assert len(paths) > 1
    classes = [(float(width), float(opacity)) for width, opacity, _ in paths]
    assert classes == sorted(set(classes))
    assert all(
        0.5 <= width <= 3.5
        and 0 < opacity <= 1
        and math.isclose(width * 10, round(width * 10))
        and math.isclose(opacity * 20, round(opacity * 20))
        for width, opacity in classes
    )
    points = [
        point for *_, data in paths for subpath in _subpaths(data) for point in subpath
    ]
    assert min(x for x, _ in points) >= -0.05
    assert max(x for x, _ in points) <= frame.size[0] + 0.05
    # The highest point drawn is the top of the skyline.
    assert min(y for _, y in points) == pytest.approx(
        frame.xy(0, max(relief.profile[ray] for ray in frame.ray_indices))[1],
        abs=0.5,
    )


def test_body_north(relief_of: Callable[[Frame], Relief]) -> None:
    """Test that the lines of a frame facing north run across azimuth 0."""
    assert any(
        min(x for x, _ in subpath) < 600 < max(x for x, _ in subpath)
        for *_, data in PATH.findall(relief_of(NORTH).body)
        for subpath in _subpaths(data)
    )


def test_without_data() -> None:
    """Test the flat relief of a site without elevation data."""
    relief = compute_relief(SITE, Frame(), {}, TEST_RADIUS)
    assert set(relief.profile) == {0.0}
    assert (relief.observer_altitude, relief.site_ground) == (502, None)
    assert relief.tiles == 0
    assert relief.voids == 1800 * 449
    assert (relief.silhouettes, relief.details) == (0, 0)
    # The skyline is the astronomical horizon at the end of the rays.
    assert relief.body == (
        f'{GROUP}<path stroke-width="1.5" style="--w:1.5" stroke-opacity="0.65"'
        ' vector-effect="non-scaling-stroke" d="M0 700l2400 0"/></g>'
    )
    assert relief.ground == "M0 760l0-60 2400 0 0 60Z"


def test_summit(tiles: dict[TileKey, Path]) -> None:
    """Test that the real angle of the highest sample is kept when it is negative."""
    relief = compute_relief(
        Site(latitude=45.5, longitude=6.5, observer_height=4000),
        Frame(),
        tiles,
        TEST_RADIUS,
    )
    assert max(relief.profile) < 0
    assert relief.horizon(180) < 0


def test_sea(tmp_path: Path) -> None:
    """Test that the sea gives the dip of its horizon and no line over the seabed.

    The observer stands 4 m above the sea, 2 m above the land west of the
    shore; the apparent horizon dips by sqrt(2 h (1 - k) / R).
    """
    relief = compute_relief(
        SITE,
        Frame(azimuth_min=0, azimuth_max=0),
        {KEY: write_tile(tmp_path, KEY, coastal_tile(0))},
        TEST_RADIUS,
    )
    assert [relief.horizon(azimuth) for azimuth in (90, 270)] == pytest.approx(
        [
            -math.degrees(
                math.sqrt(2 * height * (1 - TERRESTRIAL_REFRACTION) / EARTH_RADIUS_M)
            )
            for height in (4, 2)
        ],
        abs=0.005,
    )
    assert relief.details == 0


def test_frame_above_relief(tiles: dict[TileKey, Path]) -> None:
    """Test that no line is drawn in a frame above the relief."""
    relief = compute_relief(
        SITE, Frame(elevation_min=40, elevation_max=90), tiles, TEST_RADIUS
    )
    assert relief.body == f"{GROUP}</g>"
    assert (relief.silhouettes, relief.details) == (0, 0)


def test_unusable_tile(tmp_path: Path) -> None:
    """Test that a tile file of the wrong size is refused."""
    (path := tmp_path / "N45E006.hgt").write_bytes(b"truncated")
    with pytest.raises(TerrainError):
        compute_relief(SITE, Frame(), {KEY: path}, TEST_RADIUS)


@pytest.mark.parametrize(
    ("distance", "significance", "stroke"),
    [
        (300, 1, (3.5, 1)),
        (0, 1, (3.5, 1)),
        (300, 2, (3.5, 1)),
        (50_000, 1, (1.3, 0.6)),
        (100_000, 1, (1.3, 0.6)),
        (10, 0, (1.05, 0.3)),
        (300, -1, (1.05, 0.3)),
        (1_000_000, 0, (0.5, 0.18)),
    ],
)
def test_stroke(
    distance: float, significance: float, stroke: tuple[float, float]
) -> None:
    """Test the stroke of a line point: depth and significance, clamped."""
    assert _stroke(distance, significance) == pytest.approx(stroke)


def _line(distances: list[float], significance: float = 1.0) -> Line:
    """Return a line along the azimuths, one point per distance."""
    return [
        (index * 0.2, 5.0, distance, significance)
        for index, distance in enumerate(distances)
    ]


def test_runs() -> None:
    """Test that lines are cut where the stroke changes, runs sharing their joints."""
    assert _runs(_line([1000] * 5)) == [_line([1000] * 5)]
    assert _runs(_line([1000])) == []
    farther = _line([1000] * 3 + [5000] * 3)
    assert _runs(farther) == [farther[:4], farther[3:]]
    nearer = _line([5000] * 3 + [1000] * 3)
    assert _runs(nearer) == [nearer[:3], nearer[2:5], nearer[4:]]
    assert _runs(end := _line([1000] * 3 + [5000])) == [end]
    receding = _line([300 + 100 * index for index in range(40)])
    runs = _runs(receding)
    assert len(runs) > 2
    assert all(previous[-1] == run[0] for previous, run in pairwise(runs))
    assert [point for run in runs for point in run[1:]] == receding[1:]


def test_link() -> None:
    """Test the chaining of crests across azimuths by distance continuity."""
    azimuths = [359 + index * 0.2 for index in range(20)]
    columns: list[list[tuple[float, float, float]]] = [[] for _ in azimuths]
    for index in [*range(6), *range(8, 14)]:
        columns[index].append((5000, 8.0, 1.0))
    for index in [*range(6), *range(9, 16)]:
        columns[index].append((20_000, 9.0, 0.5))
    for index in range(3):
        columns[index].append((50_000, 10.0, 0.5))
    for index in range(6):
        columns[index].append((1000 if index < 3 else 1300, 7.0, 0.5))
    lines = _link(azimuths, columns, 1.0)
    assert sorted(
        (line[0][2], round(line[0][0], 1), round(line[-1][0], 1), len(line))
        for line in lines
    ) == [
        (5000, 359.0, 361.6, 12),
        (20_000, 359.0, 360.0, 6),
        (20_000, 360.8, 362.0, 7),
    ]


def test_link_tolerance() -> None:
    """Test the chaining of breaks within an absolute distance tolerance."""
    azimuths = [index * 0.2 for index in range(16)]
    columns = [[(1000.0 + 5 * index, 1.0, 0.5)] for index in range(8)] + [
        [(1100.0 + 5 * index, 1.0, 0.5)] for index in range(8)
    ]
    assert [len(line) for line in _link(azimuths, columns, 1.0, 45)] == [8, 8]
    assert [len(line) for line in _link(azimuths, columns, 1.0)] == [16]


def test_crests() -> None:
    """Test the crests seen against higher terrain, voids skipped."""
    angles = np.array(
        [
            [1, 3, 2, 2.5, 4, 3.9, 3.95],
            [np.nan, 2, np.nan, 1.9, 2.5, np.nan, np.nan],
            [1, 1.02, 1.01, 1.5, 1.4, 1.6, 1.7],
            [np.nan] * 7,
        ],
        dtype=np.float32,
    )
    distances = np.arange(100.0, 1400, 200)
    crests = _crests(angles, _visible(angles), distances)
    assert crests[0] == [(300, 3, 1)]
    assert crests[1] == [(300, 2, pytest.approx(0.1, abs=1e-6))]
    assert crests[2:] == [[(700, pytest.approx(1.5), pytest.approx(0.1, abs=1e-6))], []]


def _visible(angles: np.ndarray) -> np.ndarray:
    """Return the visibility of samples computed one by one."""
    visible = np.zeros(angles.shape, dtype=bool)
    for row, ray in enumerate(angles.tolist()):
        highest = -math.inf
        for index, angle in enumerate(ray):
            if angle > highest:
                visible[row, index], highest = True, angle
    return visible


def test_breaks() -> None:
    """Test the convex and concave slope breaks along the rays."""
    heights = np.array(
        [
            [0] * 10 + [30 * index for index in range(1, 11)],
            [30 * index for index in range(10)] + [270] * 10,
            [30 * index for index in range(20)],
        ],
        dtype=np.float32,
    )
    # A void within the baselines of a straight slope makes no break.
    heights[2, 6] = np.nan
    angles = np.zeros_like(heights)
    visible = np.ones(heights.shape, dtype=bool)
    convex, concave = _breaks(heights, angles, visible, np.arange(200.0, 800, 30))
    assert convex == [[], [(470, 0, pytest.approx(0.6))], []]
    assert concave == [[(470, 0, pytest.approx(0.6))], [], []]


def test_relief_lines() -> None:
    """Test the chaining of spur and gully cells along the distance."""
    cells = np.zeros((25, 8), dtype=np.float32)
    cells[2, :6] = 0.25
    cells[[6, 7, 8, 9], [0, 1, 2, 3]] = 0.25
    cells[12, [0, 1, 3, 4]] = -0.5
    cells[22, [0, 1, 4, 5, 6, 7]] = -0.5
    azimuths = [index * 0.2 for index in range(25)]
    lines = _relief_lines(
        cells,
        np.zeros_like(cells),
        azimuths,
        np.arange(7000.0, 7240, 30),
        0.2,
    )
    assert [(line[0][0], len(line), line[0][3]) for line in lines] == [
        (azimuths[6], 4, 0.25),
        (azimuths[12], 4, 0.5),
        (azimuths[2], 6, 0.25),
        (azimuths[22], 4, 0.5),
    ]
    assert [point[0] for point in lines[0]] == azimuths[6:10]
