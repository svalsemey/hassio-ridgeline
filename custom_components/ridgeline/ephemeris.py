"""Sun course and ridge crossings of a civil day.

The geometric position of the sun comes from astral 2.2, which Home Assistant
ships (NOAA algorithm, within 1.5 arcminutes of VSOP87); the atmospheric
refraction is added here with the Sæmundsson formula at the standard pressure
of the site, as astral's own refraction ignores the altitude. Moments are
always handed to astral in UTC: it combines the calendar date of an aware
datetime with its UTC time of day, which shifts the moments between local and
UTC midnight by one day.

A single scanner finds the ridge crossings: the margin of the upper limb over
the relief is sampled every SCAN_STEP across the civil day, which lasts 23 or
25 hours when the zone changes its offset, and each sign change is bisected to
PRECISION. Polar days and nights simply yield no crossing.
"""

from bisect import bisect_left
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from functools import partial
from itertools import pairwise
import math
from typing import Final

from astral import Observer
from astral.sun import zenith_and_azimuth

from .models import Position

# Apparent radius of the sun: its upper limb shows SUN_SEMI_DIAMETER_DEG
# above the centre.
SUN_SEMI_DIAMETER_DEG: Final = 0.267
# Air temperature of the refraction, the standard conditions of the
# Sæmundsson formula being 1010 hPa and 10 °C.
REFRACTION_TEMPERATURE_C: Final = 10.0
# Spacing of the course points drawn on the panorama.
COURSE_STEP: Final = timedelta(minutes=10)
# The sun moves half a degree in two minutes: a ridge notch narrower than
# that may be skipped by the scan.
SCAN_STEP: Final = timedelta(minutes=2)
# astral ignores the fraction of a second, so the bisection stops there.
PRECISION: Final = timedelta(seconds=1)


@dataclass(frozen=True, slots=True, kw_only=True)
class Crossing:
    """Moment the upper limb of the sun crosses the relief.

    rising is True when the limb appears above the relief; azimuth and
    elevation are the apparent position of the sun centre at that moment.
    """

    moment: datetime
    rising: bool
    azimuth: float
    elevation: float


@dataclass(frozen=True, slots=True, kw_only=True)
class DayCourse:
    """Course of the sun over a local civil day.

    track holds the apparent positions every COURSE_STEP from local midnight
    to the next one, both included; hours the aware local time and position
    of every full local hour of the day (23 or 25 on daylight saving days);
    crossings every ridge crossing of the upper limb, in order.
    """

    day: date
    track: tuple[Position, ...]
    hours: tuple[tuple[datetime, float, float], ...]
    crossings: tuple[Crossing, ...]

    @property
    def ridge_rise(self) -> Crossing | None:
        """Return the first appearance of the sun above the relief."""
        return next((crossing for crossing in self.crossings if crossing.rising), None)

    @property
    def ridge_set(self) -> Crossing | None:
        """Return the last disappearance of the sun behind the relief."""
        return next(
            (crossing for crossing in reversed(self.crossings) if not crossing.rising),
            None,
        )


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
    return azimuth, (geometric := 90 - zenith) + refraction(geometric, pressure_hpa)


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
    moments: Iterable[datetime],
) -> Iterator[Crossing]:
    """Yield the crossings of the upper limb between consecutive moments.

    Visibility is compared between consecutive moments, so a hidden or
    visible spell shorter than their spacing is missed; each change is
    bisected down to the first PRECISION tick showing the new visibility.
    """
    for (start, before), (end, rising) in pairwise(
        (moment, clears(horizon, position(moment))) for moment in moments
    ):
        if before != rising:
            moment = start + PRECISION * bisect_left(
                range((end - start) // PRECISION),
                True,
                lo=1,
                key=lambda tick: (
                    clears(horizon, position(start + PRECISION * tick)) == rising
                ),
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
    start, end = civil_day(day, zone)
    track = {moment: position(moment) for moment in _moments(start, end, COURSE_STEP)}
    return DayCourse(
        day=day,
        track=tuple(track.values()),
        hours=tuple(
            (local, *point)
            for moment, point in track.items()
            if moment < end and (local := moment.astimezone(zone)).minute == 0
        ),
        crossings=tuple(_crossings(position, horizon, _moments(start, end, SCAN_STEP))),
    )
