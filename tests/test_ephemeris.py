"""Tests for the sun course and the ridge crossings of the sun and the moon."""

from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
import math
from typing import Final
from zoneinfo import ZoneInfo

from custom_components.ridgeline.ephemeris import (
    COURSE_STEP,
    MOON_SEMI_DIAMETER_DEG,
    PRECISION,
    SUN_SEMI_DIAMETER_DEG,
    Crossing,
    DayCourse,
    RidgeCrossings,
    civil_day,
    clears,
    day_course,
    moon_crossings,
    moon_position,
    pressure,
    refraction,
    sun_position,
)
from custom_components.ridgeline.lunar import moon_topocentric
from custom_components.ridgeline.models import Position
import pytest

PARIS = ZoneInfo("Europe/Paris")
# Neutral test site and its altitude (m).
LATITUDE, LONGITUDE, ALTITUDE = 45.5, 6.5, 500.0
SUMMER, WINTER = date(2026, 6, 21), date(2026, 12, 21)
# True elevation of the sun centre at the conventional sunrise and sunset
# (34' of refraction plus the semi-diameter).
STANDARD_HORIZON_DEG: Final = -0.833


def _margin(
    moment: datetime,
    horizon: Callable[[float], float],
    position: Callable[[float, float, datetime, float], Position] = sun_position,
    semi_diameter: float = SUN_SEMI_DIAMETER_DEG,
) -> float:
    """Return the angle of the upper limb of a body above the relief at the test site."""
    azimuth, elevation = position(LATITUDE, LONGITUDE, moment, pressure(ALTITUDE))
    return elevation + semi_diameter - horizon(azimuth)


def _course(day: date, horizon: Callable[[float], float]) -> DayCourse:
    """Return the course of a local day at the test site."""
    return day_course(LATITUDE, LONGITUDE, ALTITUDE, day, PARIS, horizon)


def _crossing(rising: bool, hour: int) -> Crossing:
    """Return a crossing at a full UTC hour of the summer solstice."""
    return Crossing(
        moment=datetime(2026, 6, 21, hour, tzinfo=UTC),
        rising=rising,
        azimuth=15.0 * hour,
        elevation=5.0,
    )


def _flat(_azimuth: float) -> float:
    """Return the relief angle of a flat horizon."""
    return 0.0


def test_pressure() -> None:
    """Test the standard atmosphere, which vanishes beyond its validity."""
    assert pressure(0.0) == 1013.25
    assert pressure(1500.0) == pytest.approx(845.56, abs=0.01)
    assert pressure(5000.0) == pytest.approx(540.2, abs=0.01)
    assert pressure(1e6) == 0.0


@pytest.mark.parametrize(
    ("geometric", "pressure_hpa", "arcminutes"),
    [
        (10.0, 1010.0, 5.408),
        (0.0, 1010.0, 28.982),
        (-1.0, 1010.0, 38.795),
        (2.0, 916.9, 15.366),
        (-30.0, 1010.0, 26.154),
        (-90.0, 1010.0, 0.0),
    ],
)
def test_refraction_values(
    geometric: float, pressure_hpa: float, arcminutes: float
) -> None:
    """Test the Sæmundsson refraction, tapered below -1 degree."""
    assert refraction(geometric, pressure_hpa) * 60 == pytest.approx(
        arcminutes, abs=1e-3
    )


def test_refraction_continuity() -> None:
    """Test that the refraction stays continuous around -1 degree and at -5.11."""
    site = pressure(ALTITUDE)
    values = [refraction(index / 1000, site) for index in range(-6000, 2001)]
    assert max(abs(second - first) for first, second in pairwise(values)) < 1e-3
    assert refraction(-1 - 1e-9, site) == pytest.approx(refraction(-1 + 1e-9, site))
    assert math.isfinite(refraction(-5.11, site))
    assert refraction(-5.11, site) > 0


def test_refraction_pressure() -> None:
    """Test that the refraction scales with the pressure of the site."""
    for geometric in (-3.0, 0.0, 20.0):
        assert refraction(geometric, pressure(2000.0)) == pytest.approx(
            refraction(geometric, 1013.25) * pressure(2000.0) / 1013.25
        )


# Geometric positions from an independent implementation of the NOAA solar
# position algorithm, which the Astronomical Almanac low precision formula
# confirms within 0.02 degree.
@pytest.mark.parametrize(
    ("latitude", "longitude", "moment", "azimuth", "elevation"),
    [
        (45.5, 6.5, datetime(2026, 6, 21, 10, tzinfo=UTC), 130.601, 60.622),
        (45.5, 6.5, datetime(2026, 6, 21, 4, tzinfo=UTC), 57.013, 1.305),
        (45.5, 6.5, datetime(2026, 12, 21, 11, 30, tzinfo=UTC), 179.492, 21.061),
        (45.5, 6.5, datetime(2026, 3, 20, 17, 45, tzinfo=UTC), 270.685, -0.601),
        (45.5, 6.5, datetime(2026, 10, 25, 23, 30, tzinfo=UTC), 5.363, -56.764),
        (-33.9, 151.2, datetime(2026, 1, 15, 2, tzinfo=UTC), 4.701, 77.207),
        (80.0, 0.0, datetime(2026, 6, 21, tzinfo=UTC), 359.595, 13.438),
        (0.0, -78.5, datetime(2026, 9, 23, 17, tzinfo=UTC), 99.817, 88.398),
    ],
)
def test_sun_position_reference(
    latitude: float,
    longitude: float,
    moment: datetime,
    azimuth: float,
    elevation: float,
) -> None:
    """Test the geometric position (zero pressure) against the reference."""
    position = sun_position(latitude, longitude, moment, 0.0)
    assert (position[0] - azimuth + 180) % 360 - 180 == pytest.approx(0, abs=0.05)
    assert position[1] == pytest.approx(elevation, abs=0.05)


@pytest.mark.parametrize(
    ("moment", "apparent"),
    [
        (datetime(2026, 6, 21, 10, tzinfo=UTC), 60.631),
        (datetime(2026, 6, 21, 4, tzinfo=UTC), 1.641),
        (datetime(2026, 12, 21, 11, 30, tzinfo=UTC), 21.103),
    ],
)
def test_sun_position_apparent(moment: datetime, apparent: float) -> None:
    """Test the apparent elevation against the NOAA refraction at 1010 hPa."""
    assert sun_position(LATITUDE, LONGITUDE, moment, 1010.0)[1] == pytest.approx(
        apparent, abs=0.05
    )


def test_sun_position_local_moment() -> None:
    """Test that a local moment between both midnights gives the UTC position."""
    assert sun_position(
        LATITUDE, LONGITUDE, datetime(2026, 3, 21, 0, 30, tzinfo=PARIS), 1000.0
    ) == sun_position(
        LATITUDE, LONGITUDE, datetime(2026, 3, 20, 23, 30, tzinfo=UTC), 1000.0
    )


@pytest.mark.parametrize(
    ("day", "start", "hours"),
    [
        (date(2026, 3, 29), datetime(2026, 3, 28, 23, tzinfo=UTC), 23),
        (SUMMER, datetime(2026, 6, 20, 22, tzinfo=UTC), 24),
        (date(2026, 10, 25), datetime(2026, 10, 24, 22, tzinfo=UTC), 25),
    ],
)
def test_civil_day(day: date, start: datetime, hours: int) -> None:
    """Test the civil day bounds and the course length on daylight saving days."""
    assert civil_day(day, PARIS) == (start, start + timedelta(hours=hours))
    course = _course(day, _flat)
    assert len(course.track) == hours * timedelta(hours=1) / COURSE_STEP + 1
    assert course.track[0] == sun_position(
        LATITUDE, LONGITUDE, start, pressure(ALTITUDE)
    )
    assert course.track[-1] == sun_position(
        LATITUDE, LONGITUDE, start + timedelta(hours=hours), pressure(ALTITUDE)
    )
    assert len(course.hours) == hours
    assert course.day == day


@pytest.mark.parametrize(
    ("day", "local_hours"),
    [
        (date(2026, 3, 29), [0, 1, *range(3, 24)]),
        (date(2026, 10, 25), [0, 1, 2, *range(2, 24)]),
    ],
)
def test_hours_local_time(day: date, local_hours: list[int]) -> None:
    """Test that the hour dots fall on the full hours of the local clock."""
    course = _course(day, _flat)
    assert [moment.hour for moment, _, _ in course.hours] == local_hours
    assert all(
        moment.tzinfo is PARIS and moment.minute == 0 and moment.date() == day
        for moment, _, _ in course.hours
    )
    assert all(
        (azimuth, elevation)
        == sun_position(LATITUDE, LONGITUDE, moment, pressure(ALTITUDE))
        for moment, azimuth, elevation in course.hours
    )


def test_hours_repeated_on_fall_back() -> None:
    """Test that both 02:00 of the autumn day are distinct moments."""
    first, second = (
        moment
        for moment, _, _ in _course(date(2026, 10, 25), _flat).hours
        if moment.hour == 2
    )
    assert (first.fold, second.fold) == (0, 1)
    assert second.astimezone(UTC) - first.astimezone(UTC) == timedelta(hours=1)


def _step(azimuth: float) -> float:
    """Return a 40 degree ridge from azimuth 90 to 135, flat elsewhere."""
    return 40.0 if 90 <= azimuth % 360 < 135 else 0.0


def _north_ridge(azimuth: float) -> float:
    """Return a 20 degree ridge within 30 degrees of the north, flat elsewhere."""
    return 20.0 if abs((azimuth + 180) % 360 - 180) < 30 else 0.0


@pytest.mark.parametrize(
    ("day", "horizon", "rising"),
    [
        (SUMMER, _flat, [True, False]),
        (WINTER, _flat, [True, False]),
        (SUMMER, _step, [True, False, True, False]),
    ],
)
def test_crossings_bisected(
    day: date, horizon: Callable[[float], float], rising: list[bool]
) -> None:
    """Test that every crossing is the first second of the new visibility."""
    crossings = _course(day, horizon).crossings
    assert [crossing.rising for crossing in crossings] == rising
    assert all(first.moment < second.moment for first, second in pairwise(crossings))
    for crossing in crossings:
        assert crossing.moment.tzinfo is UTC
        assert (_margin(crossing.moment, horizon) > 0) is crossing.rising
        assert (_margin(crossing.moment - PRECISION, horizon) > 0) is not (
            crossing.rising
        )
        assert (crossing.azimuth, crossing.elevation) == sun_position(
            LATITUDE, LONGITUDE, crossing.moment, pressure(ALTITUDE)
        )


@pytest.mark.parametrize(
    ("position", "semi_diameter", "visible"),
    [
        ((180.0, 4.8), SUN_SEMI_DIAMETER_DEG, True),
        ((180.0, 4.7), SUN_SEMI_DIAMETER_DEG, False),
        ((180.0, 4.7), 0.5, True),
        ((180.0, 5.2), -0.5, False),
    ],
)
def test_clears(
    position: tuple[float, float], semi_diameter: float, visible: bool
) -> None:
    """Test that the upper limb, semi_diameter above the centre, must clear the relief."""
    assert clears(lambda _: 5.0, position, semi_diameter) is visible


@pytest.mark.parametrize("day", [SUMMER, WINTER])
def test_flat_horizon_standard_sunrise(day: date) -> None:
    """Test that a flat horizon gives the standard sunrise and sunset."""
    course = _course(day, _flat)
    assert course.ridge_rise is not None
    assert course.ridge_set is not None
    assert [
        sun_position(LATITUDE, LONGITUDE, crossing.moment, 0.0)[1]
        for crossing in (course.ridge_rise, course.ridge_set)
    ] == pytest.approx([STANDARD_HORIZON_DEG] * 2, abs=0.05)


def test_ridge_step() -> None:
    """Test that the sun vanishes at the edge of a ridge and reappears above it."""
    course = _course(SUMMER, _step)
    first, hidden, shown, last = course.crossings
    assert hidden.azimuth == pytest.approx(90, abs=0.01)
    assert hidden.elevation < 40 - SUN_SEMI_DIAMETER_DEG
    assert 90 < shown.azimuth < 135
    assert shown.elevation == pytest.approx(40 - SUN_SEMI_DIAMETER_DEG, abs=0.01)
    assert course.ridge_rise is first
    assert course.ridge_set is last
    assert first.moment.astimezone(PARIS).hour == 5
    assert last.moment.astimezone(PARIS).hour == 21


def test_horizon_above_noon_sun() -> None:
    """Test a relief higher than the winter noon sun: no crossing at all."""
    course = _course(WINTER, lambda _azimuth: 30.0)
    assert max(elevation for _, elevation in course.track) < 30
    assert course.crossings == ()
    assert course.ridge_rise is None
    assert course.ridge_set is None


@pytest.mark.parametrize(
    ("day", "visible"), [(SUMMER, True), (WINTER, False)], ids=["day", "night"]
)
def test_polar(day: date, visible: bool) -> None:
    """Test the polar day and the polar night: no crossing, no exception."""
    course = day_course(80.0, 0.0, 0.0, day, UTC, _flat)
    assert all((elevation > 0) is visible for _, elevation in course.track)
    assert course.crossings == ()
    assert course.ridge_rise is None
    assert course.ridge_set is None


def test_polar_day_behind_ridge() -> None:
    """Test the midnight sun hidden by a northern ridge."""
    course = day_course(80.0, 0.0, 0.0, SUMMER, UTC, _north_ridge)
    rise, setting = course.crossings
    assert (rise.rising, setting.rising) == (True, False)
    assert rise.azimuth == pytest.approx(30, abs=0.01)
    assert setting.azimuth == pytest.approx(330, abs=0.01)
    assert course.ridge_rise is rise
    assert course.ridge_set is setting


def test_ridge_rise_and_set() -> None:
    """Test that ridge rise is the first rising crossing and set the last setting."""
    crossings = (
        _crossing(False, 2),
        _crossing(True, 5),
        _crossing(False, 11),
        _crossing(True, 13),
    )
    course = RidgeCrossings(day=SUMMER, crossings=crossings)
    assert course.ridge_rise is crossings[1]
    assert course.ridge_set is crossings[2]


def test_moon_position_refraction() -> None:
    """Test that the apparent moon is the topocentric one raised by the refraction."""
    moment = datetime(2026, 6, 21, 22, tzinfo=UTC)
    azimuth, geometric = moon_topocentric(LATITUDE, LONGITUDE, moment)
    assert moon_position(LATITUDE, LONGITUDE, moment, 0.0) == (azimuth, geometric)
    assert moon_position(LATITUDE, LONGITUDE, moment, 1010.0) == (
        azimuth,
        geometric + refraction(geometric, 1010.0),
    )


# Moonrises and moonsets at the test site from PyEphem, at the pressure of
# 500 m and 10 °C, the upper limb on the flat horizon; the mean radius of the
# moon taken here moves them by a few seconds. The moon rises later every day:
# its set comes first on some days, and a day can miss its rise or its set.
@pytest.mark.parametrize(
    ("day", "events"),
    [
        (date(2026, 6, 1), [(False, "05:57:23"), (True, "22:54:03")]),
        (date(2026, 6, 3), [(False, "07:47:58")]),
        (date(2026, 6, 18), [(True, "09:25:32")]),
        (SUMMER, [(False, "01:04:45"), (True, "13:12:34")]),
    ],
)
def test_moon_crossings_flat_horizon(day: date, events: list[tuple[bool, str]]) -> None:
    """Test the moonrise and the moonset of a flat horizon against the reference.

    Each crossing is the first second of the new visibility of the upper
    limb, at the apparent position of the moon centre.
    """
    course = moon_crossings(LATITUDE, LONGITUDE, ALTITUDE, day, PARIS, _flat)
    assert course.day == day
    assert [crossing.rising for crossing in course.crossings] == [
        rising for rising, _ in events
    ]
    for crossing, (_, reference) in zip(course.crossings, events, strict=True):
        assert abs(
            crossing.moment
            - datetime.combine(day, time.fromisoformat(reference), PARIS)
        ) < timedelta(seconds=30)
        assert (
            _margin(crossing.moment, _flat, moon_position, MOON_SEMI_DIAMETER_DEG) > 0
        ) is crossing.rising
        assert (
            _margin(
                crossing.moment - PRECISION,
                _flat,
                moon_position,
                MOON_SEMI_DIAMETER_DEG,
            )
            > 0
        ) is not crossing.rising
        assert (crossing.azimuth, crossing.elevation) == moon_position(
            LATITUDE, LONGITUDE, crossing.moment, pressure(ALTITUDE)
        )
    assert course.ridge_rise is next(
        (crossing for crossing in course.crossings if crossing.rising), None
    )
    assert course.ridge_set is next(
        (crossing for crossing in course.crossings if not crossing.rising), None
    )


def test_moon_crossings_behind_ridge() -> None:
    """Test that a relief higher than the moon of the day hides it all day."""
    course = moon_crossings(
        LATITUDE, LONGITUDE, ALTITUDE, SUMMER, PARIS, lambda _azimuth: 60.0
    )
    assert course.crossings == ()
    assert course.ridge_rise is None
    assert course.ridge_set is None
