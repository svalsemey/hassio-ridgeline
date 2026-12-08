"""Tests for the site, frame and relief models."""

import json
import math
from typing import Any

from custom_components.ridgeline.models import Frame, Position, Relief, Site
from custom_components.ridgeline.svg import Point
import pytest

NORTH = Frame(azimuth_min=300, azimuth_max=60)
NORTH_LOW = Frame(azimuth_min=300, azimuth_max=60, elevation_min=-10, elevation_max=45)
FULL_TURN = Frame(azimuth_min=90, azimuth_max=90)


@pytest.mark.parametrize(("latitude", "longitude"), [(90, -180), (-90, 180), (0, 0)])
def test_site(latitude: float, longitude: float) -> None:
    """Test that coordinates within range make a site."""
    assert Site(latitude=latitude, longitude=longitude, observer_height=2).latitude == (
        latitude
    )


@pytest.mark.parametrize(
    ("latitude", "longitude"), [(90.1, 0), (-90.1, 0), (0, 180.5), (0, -181)]
)
def test_site_out_of_range(latitude: float, longitude: float) -> None:
    """Test that coordinates out of range are rejected."""
    with pytest.raises(ValueError, match="out of range"):
        Site(latitude=latitude, longitude=longitude, observer_height=2)


@pytest.mark.parametrize("height", [-0.5, math.nan, math.inf])
def test_site_invalid_observer_height(height: float) -> None:
    """Test that a negative or non-finite observer height is rejected."""
    with pytest.raises(ValueError, match="observer height"):
        Site(latitude=45.5, longitude=6.5, observer_height=height)


@pytest.mark.parametrize(
    ("options", "frame"),
    [
        pytest.param({}, Frame(), id="defaults"),
        pytest.param(
            {
                "azimuth_min": 300.0,
                "azimuth_max": 60.0,
                "elevation_min": -10.0,
                "elevation_max": 45.0,
                "relief_color": "secondary",
                "time_format": "12h",
            },
            NORTH_LOW,
            id="options",
        ),
    ],
)
def test_frame_from_options(options: dict[str, Any], frame: Frame) -> None:
    """Test that the frame takes its bounds from the options, the others ignored."""
    assert Frame.from_options(options) == frame


def test_frame_from_options_invalid() -> None:
    """Test that options making no frame are rejected."""
    with pytest.raises(ValueError, match="must divide"):
        Frame.from_options({"azimuth_min": 60.5})


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"azimuth_min": 360}, "azimuth bounds"),
        ({"azimuth_max": -0.2}, "azimuth bounds"),
        ({"elevation_min": 70}, "elevation min < max"),
        ({"elevation_min": -90.5}, "elevation min < max"),
        ({"elevation_max": 90.5}, "elevation min < max"),
        ({"px_per_deg": 0}, "scale and step"),
        ({"step_deg": 0}, "scale and step"),
        ({"azimuth_min": 0, "azimuth_max": 1, "step_deg": 2}, "scale and step"),
        ({"step_deg": 0.7}, "must divide"),
        ({"azimuth_min": 60.1}, "must divide"),
        ({"azimuth_max": 300.1}, "must divide"),
    ],
)
def test_frame_invalid(options: dict[str, Any], message: str) -> None:
    """Test that inconsistent frames are rejected."""
    with pytest.raises(ValueError, match=message):
        Frame(**options)


@pytest.mark.parametrize(
    ("azimuth_min", "azimuth_max", "step_deg", "columns"),
    [(60.6, 299.9, 0.1, 2393), (33.3, 99.9, 0.3, 222), (0.1, 359.9, 0.1, 3598)],
)
def test_frame_float_steps(
    azimuth_min: float, azimuth_max: float, step_deg: float, columns: int
) -> None:
    """Test that whole numbers of steps are accepted despite float rounding."""
    assert (
        Frame(
            azimuth_min=azimuth_min, azimuth_max=azimuth_max, step_deg=step_deg
        ).columns
        == columns
    )


def test_frame_default() -> None:
    """Test the geometry of the default frame."""
    frame = Frame()
    assert (frame.span, frame.rays, frame.columns) == (240, 1800, 1200)
    assert frame.size == (2400, 760)
    assert len(frame.ray_indices) == len(frame.azimuths) == 1201
    assert (frame.ray_indices[0], frame.ray_indices[-1]) == (300, 1500)
    assert frame.azimuths[0] == 60
    assert frame.azimuths[-1] == pytest.approx(300)
    assert frame.xy(1.234, 10.06) == (12.3, 599.4)
    assert frame.project(60, 70) == (0, 0)
    assert frame.project(300, -6) == (2400, 760)
    assert frame.project(30, 10) is None


def test_frame_north() -> None:
    """Test a frame crossing north: unwrapped azimuths, wrapped rays."""
    assert NORTH.span == 120
    assert NORTH.size == (1200, 760)
    assert NORTH.ray_indices[:2] == [1500, 1501]
    assert NORTH.ray_indices[299:302] == [1799, 0, 1]
    assert NORTH.ray_indices[-1] == 300
    assert NORTH.azimuths[-1] == pytest.approx(420)
    assert NORTH.offset(299) == 359
    assert NORTH.project(10, 0) == (700, 700)
    assert NORTH.project(200, 0) is None
    assert NORTH.contains(10, 0)
    assert not NORTH.contains(10, 70.5)
    assert not NORTH.contains(10, -6.5)
    assert not NORTH.contains(200, 10)


def test_frame_full_turn() -> None:
    """Test that equal azimuth bounds make a full-turn frame."""
    assert FULL_TURN.span == 360
    assert FULL_TURN.size == (3600, 760)
    assert FULL_TURN.columns == 1800
    assert FULL_TURN.ray_indices[0] == FULL_TURN.ray_indices[-1] == 450
    assert FULL_TURN.contains(89.9, 0)


@pytest.mark.parametrize(
    ("frame", "track", "runs"),
    [
        (NORTH, [], []),
        (NORTH, [(350, 10)], []),
        (Frame(), [(10, 10), (20, 10)], []),
        (NORTH, [(350, 10), (10, 20)], [[(500, 600), (700, 500)]]),
        (NORTH, [(340, 10), (0, 10), (20, 10)], [[(400, 600), (600, 600), (800, 600)]]),
        (NORTH, [(50, 10), (70, 10)], [[(1100, 600), (1200, 600)]]),
        (
            NORTH,
            [(50, 10), (70, 10), (90, 20), (40, 10)],
            [[(1100, 600), (1200, 600)], [(1200, 560), (1000, 600)]],
        ),
        (Frame(), [(100, 60), (100, 80)], [[(400, 100), (400, 0)]]),
        (
            Frame(azimuth_min=0, azimuth_max=0),
            [(350, 10), (10, 10)],
            [[(3500, 600), (3600, 600)], [(0, 600), (100, 600)]],
        ),
    ],
)
def test_frame_runs(
    frame: Frame, track: list[Position], runs: list[list[Point]]
) -> None:
    """Test the clipping of sky tracks: north crossing, edges and full-turn seam."""
    assert frame.runs(iter(track)) == runs


def test_frame_ground() -> None:
    """Test the terrain outline below a skyline, points outside the span ignored."""
    assert (
        NORTH.ground([(180, 50), (300, 10), (0, 20), (60, 10)])
        == "M0 760l0-160 600-100 600 100 0 160Z"
    )
    assert NORTH.ground([]) == "M0 760l1200 0Z"


def test_frame_ground_full_turn() -> None:
    """Test that the unwrapped skyline of a full turn closes on the right edge."""
    assert (
        FULL_TURN.ground([(90, 10), (270, 30), (450, 20)])
        == "M0 760l0-160 1800-200 1800 100 0 260Z"
    )


@pytest.mark.parametrize(
    ("azimuth", "elevation"),
    [(0, 0), (45, 5), (90, 10), (315, 15), (-45, 15), (360, 0), (765, 5)],
)
def test_relief_horizon(azimuth: float, elevation: float) -> None:
    """Test the relief angle interpolated around the turn."""
    assert _relief().horizon(azimuth) == pytest.approx(elevation)


def test_relief_round_trip() -> None:
    """Test that a relief survives its JSON serialization."""
    data = json.loads(json.dumps(_relief().as_dict()))
    assert data["profile"] == [0, 10, 20, 30]
    assert Relief.from_dict(data) == _relief()


def _relief() -> Relief:
    """Return a relief with a coarse profile, one ray every 90 degrees."""
    return Relief(
        profile=(0.0, 10.0, 20.0, 30.0),
        ground="M0 760l2400 0Z",
        body='<g class="l"></g>',
        observer_altitude=502.0,
        site_ground=None,
        tiles=1,
        voids=3,
        silhouettes=4,
        details=5,
        duration=0.25,
    )
