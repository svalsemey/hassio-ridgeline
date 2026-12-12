"""Sun course and ridge crossings of the sun and of the moon over a civil day.

The geometric position of the sun comes from astral 2.2, which Home Assistant
ships (NOAA algorithm, within 1.5 arcminutes of VSOP87), and the one of the
moon from lunar.py; the atmospheric refraction is added here with the
Sæmundsson formula at the standard pressure of the site, as astral's own
refraction ignores the altitude. Moments are always handed to astral in UTC:
it combines the calendar date of an aware datetime with its UTC time of day,
which shifts the moments between local and UTC midnight by one day.

A single scanner finds the ridge crossings of both bodies: the margin of the
upper limb over the relief is sampled every SCAN_STEP across the civil day,
which lasts 23 or 25 hours when the zone changes its offset, and each sign
change is bisected to PRECISION. Polar days and nights, and the days the
moon stays up or down, simply yield no crossing.
"""

from bisect import bisect_left
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from functools import partial
from itertools import pairwise
import math
from typing import Final

from astral import Observer
from astral.sun import zenith_and_azimuth

from .lunar import moon_topocentric
from .models import Position

# Apparent radii of the sun and of the moon: their upper limb shows that far
# above their centre. The moon takes its mean radius, which ranges from 0.245
# to 0.279 degree between apogee and perigee.
SUN_SEMI_DIAMETER_DEG: Final = 0.267
MOON_SEMI_DIAMETER_DEG: Final = 0.259
# Air temperature of the refraction, the standard conditions of the
# Sæmundsson formula being 1010 hPa and 10 °C.
REFRACTION_TEMPERATURE_C: Final = 10.0
# Spacing of the course points drawn on the panorama.
COURSE_STEP: Final = timedelta(minutes=10)
# The sun and the moon move half a degree in about two minutes: a ridge notch
# narrower than that may be skipped by the scan.
SCAN_STEP: Final = timedelta(minutes=2)
# astral ignores the fraction of a second, so the bisection stops there.
PRECISION: Final = timedelta(seconds=1)


@dataclass(frozen=True, slots=True, kw_only=True)
class Crossing:
    """Moment the upper limb of the sun or of the moon crosses the relief.

    rising is True when the limb appears above the relief; azimuth and
    elevation are the apparent position of the body centre at that moment.
    """

    moment: datetime
    rising: bool
    azimuth: float
    elevation: float


@dataclass(frozen=True, slots=True, kw_only=True)
class RidgeCrossings:
    """Ridge crossings of the upper limb of a body over a local civil day.

    crossings holds every crossing of the day, in order.
    """

    day: date
    crossings: tuple[Crossing, ...]

    @property
    def ridge_rise(self) -> Crossing | None:
        """Return the first appearance of the body above the relief."""
        return next((crossing for crossing in self.crossings if crossing.rising), None)

    @property
    def ridge_set(self) -> Crossing | None:
        """Return the last disappearance of the body behind the relief."""
        return next(
            (crossing for crossing in reversed(self.crossings) if not crossing.rising),
            None,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class DayCourse(RidgeCrossings):
    """Course of the sun over a local civil day, with its ridge crossings.

    track holds the apparent positions every COURSE_STEP from local midnight
    to the next one, both included; hours the aware local time and position
    of every full local hour of the day (23 or 25 on daylight saving days).
    """

    track: tuple[Position, ...]
    hours: tuple[tuple[datetime, float, float], ...]


def clears(
    horizon: Callable[[float], float],
    position: Position,
    semi_diameter: float = SUN_SEMI_DIAMETER_DEG,
) -> bool:
    """Tell whether the upper limb of a body centred on a position clears the relief.

    horizon gives the apparent relief angle toward an azimuth; the limb
    stands semi_diameter degrees above the centre.
    """
    return position[1] + semi_diameter > horizon(position[0])


def pressure(altitude: float) -> float:
    """Return the standard atmosphere pressure (hPa) at an altitude (m)."""
    return 1013.25 * math.pow(max(1 - 2.25577e-5 * altitude, 0.0), 5.25588)


def refraction(geometric: float, pressure_hpa: float) -> float:
    """Return the atmospheric refraction (degrees) of a true elevation (degrees).

    The Sæmundsson formula at REFRACTION_TEMPERATURE_C, scaled by the
    pressure, diverges at -5.11 degrees: below -1 degree it keeps its value at
    -1 degree, tapered linearly to zero at -90 degrees, so the course stays
    continuous down to the nadir.
    """
    return (
        1.02
        / math.tan(math.radians((low := max(geometric, -1.0)) + 10.3 / (low + 5.11)))
        / 60
        * pressure_hpa
        / 1010
        * 283
        / (273 + REFRACTION_TEMPERATURE_C)
        * min((geometric + 90) / 89, 1.0)
    )


def _refracted(position: Position, pressure_hpa: float) -> Position:
    """Return a geometric position raised by the refraction at a pressure."""
    return position[0], position[1] + refraction(position[1], pressure_hpa)


def sun_position(
    latitude: float, longitude: float, moment: datetime, pressure_hpa: float
) -> Position:
    """Return the apparent azimuth and elevation (degrees) of the sun centre.

    moment must be aware; a zero pressure gives the geometric position.
    """
    zenith, azimuth = zenith_and_azimuth(
        Observer(latitude, longitude, 0.0),
        moment.astimezone(UTC),
        with_refraction=False,
    )
    return _refracted((azimuth, 90 - zenith), pressure_hpa)


def moon_position(
    latitude: float, longitude: float, moment: datetime, pressure_hpa: float
) -> Position:
    """Return the apparent azimuth and elevation (degrees) of the moon centre.

    The position is seen from the ground, lowered by the parallax; moment
    must be aware, and a zero pressure gives the geometric position.
    """
    return _refracted(moon_topocentric(latitude, longitude, moment), pressure_hpa)


def civil_day(day: date, zone: tzinfo) -> tuple[datetime, datetime]:
    """Return the UTC bounds of a local calendar day.

    The day lasts 23 or 25 hours when the zone changes its offset.
    """
    return (
        datetime.combine(day, time(), zone).astimezone(UTC),
        datetime.combine(day + timedelta(days=1), time(), zone).astimezone(UTC),
    )


def _moments(start: datetime, end: datetime, step: timedelta) -> list[datetime]:
    """Return the moments from start every step, end included."""
    return [
        *(start + step * index for index in range(math.ceil((end - start) / step))),
        end,
    ]


def _crossings(
    position: Callable[[datetime], Position],
    horizon: Callable[[float], float],
    bounds: tuple[datetime, datetime],
    semi_diameter: float,
) -> Iterator[Crossing]:
    """Yield the crossings of the upper limb of a body between two moments.

    Visibility is compared every SCAN_STEP, so a hidden or visible spell
    shorter than that is missed; each change is bisected down to the first
    PRECISION tick showing the new visibility.
    """

    def visible(moment: datetime) -> bool:
        """Tell whether the upper limb clears the relief at a moment."""
        return clears(horizon, position(moment), semi_diameter)

    for (start, before), (end, rising) in pairwise(
        (moment, visible(moment)) for moment in _moments(*bounds, SCAN_STEP)
    ):
        if before != rising:
            moment = start + PRECISION * bisect_left(
                range((end - start) // PRECISION),
                True,
                lo=1,
                key=lambda tick: visible(start + PRECISION * tick) == rising,
            )
            azimuth, elevation = position(moment)
            yield Crossing(
                moment=moment, rising=rising, azimuth=azimuth, elevation=elevation
            )


def day_course(
    latitude: float,
    longitude: float,
    altitude: float,
    day: date,
    zone: tzinfo,
    horizon: Callable[[float], float],
) -> DayCourse:
    """Return the course of the sun and its ridge crossings over a local day.

    altitude (m) sets the pressure of the refraction; horizon gives the
    apparent relief angle toward an azimuth.
    """
    position = partial(
        sun_position, latitude, longitude, pressure_hpa=pressure(altitude)
    )
    start, end = bounds = civil_day(day, zone)
    track = {moment: position(moment) for moment in _moments(start, end, COURSE_STEP)}
    return DayCourse(
        day=day,
        track=tuple(track.values()),
        hours=tuple(
            (local, *point)
            for moment, point in track.items()
            if moment < end and (local := moment.astimezone(zone)).minute == 0
        ),
        crossings=tuple(_crossings(position, horizon, bounds, SUN_SEMI_DIAMETER_DEG)),
    )


def moon_crossings(
    latitude: float,
    longitude: float,
    altitude: float,
    day: date,
    zone: tzinfo,
    horizon: Callable[[float], float],
) -> RidgeCrossings:
    """Return the ridge crossings of the moon over a local day.

    altitude (m) sets the pressure of the refraction; horizon gives the
    apparent relief angle toward an azimuth. As the moon rises about 50
    minutes later every day, a day may hold its set before its rise, or only
    one of them.
    """
    return RidgeCrossings(
        day=day,
        crossings=tuple(
            _crossings(
                partial(
                    moon_position, latitude, longitude, pressure_hpa=pressure(altitude)
                ),
                horizon,
                civil_day(day, zone),
                MOON_SEMI_DIAMETER_DEG,
            )
        ),
    )
