"""Tests for the topocentric position of the moon."""

from datetime import UTC, datetime, timedelta
import math
from zoneinfo import ZoneInfo

from custom_components.ridgeline.lunar import moon_equatorial, moon_topocentric
import pytest


def test_moon_equatorial_meeus() -> None:
    """Test the apparent geocentric position of example 47.a of Meeus.

    The example is computed for 1992 April 12 at 0h of Terrestrial Time,
    which the module reaches from Universal Time with its fixed offset.
    """
    right_ascension, declination, distance = moon_equatorial(
        datetime(1992, 4, 12, tzinfo=UTC) - timedelta(seconds=69)
    )
    assert math.degrees(right_ascension) == pytest.approx(134.688470, abs=1e-4)
    assert math.degrees(declination) == pytest.approx(13.768368, abs=1e-4)
    assert distance == pytest.approx(368409.7, abs=0.1)


# Topocentric geometric positions from PyEphem, whose lunar theory and
# ellipsoidal Earth are independent of this implementation.
@pytest.mark.parametrize(
    ("latitude", "longitude", "moment", "azimuth", "elevation"),
    [
        (45.5, 6.5, datetime(2026, 6, 21, 10, tzinfo=UTC), 76.757, -12.844),
        (45.5, 6.5, datetime(2026, 6, 21, 22, tzinfo=UTC), 251.490, 13.103),
        (45.5, 6.5, datetime(2026, 12, 21, 18, 30, tzinfo=UTC), 109.697, 51.289),
        (-33.9, 151.2, datetime(2026, 1, 15, 2, tzinfo=UTC), 267.130, 50.668),
        (80.0, 0.0, datetime(2026, 3, 1, tzinfo=UTC), 208.684, 28.530),
        (0.0, -78.5, datetime(2026, 9, 23, 17, tzinfo=UTC), 114.794, -55.897),
    ],
)
def test_moon_topocentric_reference(
    latitude: float,
    longitude: float,
    moment: datetime,
    azimuth: float,
    elevation: float,
) -> None:
    """Test the position seen from the ground against the reference."""
    position = moon_topocentric(latitude, longitude, moment)
    assert 0 <= position[0] < 360
    assert (position[0] - azimuth + 180) % 360 - 180 == pytest.approx(0, abs=0.01)
    assert position[1] == pytest.approx(elevation, abs=0.01)


def test_moon_topocentric_local_moment() -> None:
    """Test that a local moment gives the position of the same instant in UTC."""
    assert moon_topocentric(
        45.5, 6.5, datetime(2026, 3, 21, 0, 30, tzinfo=ZoneInfo("Europe/Paris"))
    ) == moon_topocentric(45.5, 6.5, datetime(2026, 3, 20, 23, 30, tzinfo=UTC))
