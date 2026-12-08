"""Data models shared by the computation modules and Home Assistant.

Nothing here imports Home Assistant: the observer site, the equirectangular
frame of the panorama and the relief computed once per site and frame.
"""

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
import math
from typing import Any, Final, Self

from .const import (
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_ELEVATION_MAX,
    CONF_ELEVATION_MIN,
    DEFAULT_AZIMUTH_MAX,
    DEFAULT_AZIMUTH_MIN,
    DEFAULT_ELEVATION_MAX,
    DEFAULT_ELEVATION_MIN,
    PX_PER_DEG,
    STEP_DEG,
)
from .svg import Point, clip_segment, path_data, simplify

# A direction in the sky: azimuth (degrees from north, clockwise) and
# elevation (degrees above the astronomical horizon).
type Position = tuple[float, float]

# Tolerance of the divisibility checks on float angles.
_EPSILON: Final = 1e-9


def _is_multiple(value: float, step: float) -> bool:
    """Tell whether a value is a whole number of steps, within float rounding."""
    return abs(value / step - round(value / step)) < _EPSILON


@dataclass(frozen=True, slots=True, kw_only=True)
class Site:
    """Observer location.

    fallback_ground is the altitude (m) used when the elevation data has no
    value at the site itself; the observer stands observer_height metres
    above the ground, a finite height that is not negative.
    """

    latitude: float
    longitude: float
    observer_height: float
    fallback_ground: float = 0.0

    def __post_init__(self) -> None:
        """Reject coordinates and observer heights out of range, NaN included."""
        if not -90 <= self.latitude <= 90 or not -180 <= self.longitude <= 180:
            raise ValueError("latitude or longitude out of range")
        if not 0 <= self.observer_height < math.inf:
            raise ValueError("the observer height must be finite and not negative")


@dataclass(frozen=True, slots=True, kw_only=True)
class Frame:
    """Equirectangular frame: azimuth left to right, elevation bottom to top.

    azimuth_max below azimuth_min makes a frame facing north (300 to 60 spans
    120 degrees); equal bounds span the full turn. Rays are cast every
    step_deg over the full turn, and the frame columns are a slice of them,
    so azimuth_min and the span must be whole numbers of steps.
    """

    azimuth_min: float = DEFAULT_AZIMUTH_MIN
    azimuth_max: float = DEFAULT_AZIMUTH_MAX
    elevation_min: float = DEFAULT_ELEVATION_MIN
    elevation_max: float = DEFAULT_ELEVATION_MAX
    px_per_deg: float = PX_PER_DEG
    step_deg: float = STEP_DEG

    def __post_init__(self) -> None:
        """Reject inconsistent geometry."""
        if not (0 <= self.azimuth_min < 360 and 0 <= self.azimuth_max < 360):
            raise ValueError("azimuth bounds must be in [0, 360)")
        if not -90 <= self.elevation_min < self.elevation_max <= 90:
            raise ValueError("expected -90 <= elevation min < max <= 90")
        if self.px_per_deg <= 0 or not 0 < self.step_deg <= self.span:
            raise ValueError("scale and step must be positive, step within the span")
        if not all(
            _is_multiple(value, self.step_deg)
            for value in (360, self.azimuth_min, self.span)
        ):
            raise ValueError("the step must divide 360, the azimuth min and the span")

    @classmethod
    def from_options(cls, options: Mapping[str, Any]) -> Self:
        """Build the frame of config entry options, defaults for the missing bounds.

        The option keys of the bounds are the names of the fields. Raises
        ValueError for inconsistent bounds.
        """
        return cls(
            **{
                key: options[key]
                for key in (
                    CONF_AZIMUTH_MIN,
                    CONF_AZIMUTH_MAX,
                    CONF_ELEVATION_MIN,
                    CONF_ELEVATION_MAX,
                )
                if key in options
            }
        )

    @property
    def span(self) -> float:
        """Return the azimuth span in degrees."""
        return (self.azimuth_max - self.azimuth_min) % 360 or 360.0

    @property
    def rays(self) -> int:
        """Return the number of rays cast over the full turn."""
        return round(360 / self.step_deg)

    @property
    def columns(self) -> int:
        """Return the number of steps across the frame."""
        return round(self.span / self.step_deg)

    @property
    def ray_indices(self) -> list[int]:
        """Return the full-turn ray index of every column, edges included."""
        first = round(self.azimuth_min / self.step_deg)
        return [(first + column) % self.rays for column in range(self.columns + 1)]

    @property
    def azimuths(self) -> list[float]:
        """Return the azimuth of every column, unwrapped across north."""
        return [
            self.azimuth_min + column * self.step_deg
            for column in range(self.columns + 1)
        ]

    @property
    def size(self) -> Point:
        """Return the width and height in px."""
        return self.span * self.px_per_deg, (
            self.elevation_max - self.elevation_min
        ) * self.px_per_deg

    def offset(self, azimuth: float) -> float:
        """Return the azimuth from the left edge, unwrapped across north to [0, 360)."""
        return (azimuth - self.azimuth_min) % 360

    def xy(self, offset: float, elevation: float) -> Point:
        """Return the px position, rounded to 0.1, of an offset and an elevation."""
        return round(offset * self.px_per_deg, 1), round(
            (self.elevation_max - elevation) * self.px_per_deg, 1
        )

    def project(self, azimuth: float, elevation: float) -> Point | None:
        """Return the px position of a direction, None outside the azimuth span.

        The elevation is not checked: a point above or below the frame is
        returned and clipped by the viewport of the picture.
        """
        return (
            None
            if (offset := self.offset(azimuth)) > self.span
            else self.xy(offset, elevation)
        )

    def contains(self, azimuth: float, elevation: float) -> bool:
        """Tell whether a direction lies inside the frame."""
        return (
            self.offset(azimuth) <= self.span
            and self.elevation_min <= elevation <= self.elevation_max
        )

    def runs(self, track: Iterable[Position]) -> list[list[Point]]:
        """Return the px runs of a sky track clipped to the frame.

        Each segment is unwrapped across north from its first point, then
        clipped against the frame and its copies one turn to each side, so a
        segment crossing an edge, or the seam of a full-turn frame, ends its
        run exactly on the edge. A run goes on while consecutive pieces join.
        """
        runs: list[list[Point]] = []
        low, high = (0.0, self.elevation_min), (self.span, self.elevation_max)
        points = iter(track)
        if (previous := next(points, None)) is None:
            return runs
        for azimuth, elevation in points:
            origin = self.offset(previous[0])
            delta = ((azimuth - previous[0] + 180) % 360 - 180, elevation - previous[1])
            for (start, end), shifted in sorted(
                (clip, origin - shift)
                for shift in (-360, 0, 360)
                if (
                    clip := clip_segment(
                        (origin - shift, previous[1]), delta, low, high
                    )
                )
            ):
                first, last = (
                    self.xy(shifted + delta[0] * t, previous[1] + delta[1] * t)
                    for t in (start, end)
                )
                if not runs or runs[-1][-1] != first:
                    runs.append([first])
                runs[-1].append(last)
            previous = (azimuth, elevation)
        return runs

    def _unwrapped_offset(self, azimuth: float) -> float:
        """Return the offset of an azimuth, kept when already unwrapped.

        An azimuth from azimuth_min to azimuth_min + span, as azimuths gives
        them, keeps its place, so the right edge of a full turn stays apart
        from the left one; any other azimuth is wrapped by offset.
        """
        return (
            delta
            if 0 <= (delta := azimuth - self.azimuth_min) <= self.span
            else self.offset(azimuth)
        )

    def ground(self, skyline: Iterable[Position], tolerance: float = 0.5) -> str:
        """Return the path data of the terrain below a skyline, closed at the bottom.

        The skyline points outside the azimuth span are ignored; the outline
        is simplified within tolerance px.
        """
        width, height = self.size
        return (
            path_data(
                [
                    (0.0, height),
                    *simplify(
                        sorted(
                            self.xy(offset, elevation)
                            for azimuth, elevation in skyline
                            if (offset := self._unwrapped_offset(azimuth)) <= self.span
                        ),
                        tolerance,
                    ),
                    (width, height),
                ]
            )
            + "Z"
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Relief:
    """Relief of a site seen through a frame, computed once and stored.

    profile holds the apparent relief angle of every ray of the full turn,
    north first, clockwise, one per frame step; ground is the path data of
    the terrain below the skyline of the frame (the mask hiding the sun and
    the moon behind the relief); body is the SVG markup of the relief lines;
    observer_altitude sets the refraction of the sun course. The other fields
    describe the computation for the diagnostics, site_ground being None
    where the elevation data has no value at the site.
    """

    profile: tuple[float, ...]
    ground: str
    body: str
    observer_altitude: float
    site_ground: float | None
    tiles: int
    voids: int
    silhouettes: int
    details: int
    duration: float

    def horizon(self, azimuth: float) -> float:
        """Return the relief angle toward an azimuth, interpolated around the turn."""
        count = len(self.profile)
        position = azimuth % 360 * count / 360
        index, weight = math.floor(position), position % 1
        return (
            self.profile[index % count] * (1 - weight)
            + self.profile[(index + 1) % count] * weight
        )

    def as_dict(self) -> dict[str, Any]:
        """Return the relief as JSON-serializable data."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Rebuild a relief stored by as_dict."""
        return cls(**{**data, "profile": tuple(data["profile"])})
