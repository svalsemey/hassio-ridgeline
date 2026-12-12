"""Topocentric position of the moon.

The geocentric position of the moon comes from the lunar theory ELP-2000/82
as truncated by Jean Meeus (Astronomical Algorithms, 2nd edition, chapter
47), within about 10 arcseconds in longitude and 4 in latitude; the nutation
keeps the four main terms of chapter 22, within half an arcsecond. The
apparent ecliptic position is turned to the true equator of date, then to
the horizon of the observer by the apparent sidereal time (chapter 12).

Seen from the surface of the Earth, one Earth radius nearer than its centre
while the moon is only about 60 away, the moon stands lower by its parallax,
up to one degree near the horizon. The Earth is taken as a sphere, which
shifts the moon by about ten arcseconds at most, a second of time on a
crossing. The refraction is left to the caller.

Pure computation without Home Assistant imports, testable on its own.
"""

from collections.abc import Iterable, Iterator
from datetime import datetime
import math
import operator
from typing import Final

from .models import Position

# Seconds of Terrestrial Time, the time scale of the lunar theory, ahead of
# Universal Time: about 69 s through the 2020s, while the moon moves half an
# arcsecond a second against the stars.
_DELTA_T_S: Final = 69.0
# Julian dates of the Unix epoch and of the J2000.0 epoch, from which the
# theory counts its Julian centuries.
_UNIX_EPOCH_JD: Final = 2440587.5
_J2000_JD: Final = 2451545.0
_SECONDS_PER_DAY: Final = 86400
_DAYS_PER_CENTURY: Final = 36525
# Mean radius of the Earth (km), the distance of the observer from its
# centre.
_EARTH_RADIUS_KM: Final = 6371.0
# Mean distance of the moon (km), which the periodic terms correct.
_MEAN_DISTANCE_KM: Final = 385000.56
# Periodic terms of the longitude and of the distance: multiples of the mean
# elongation D, of the mean anomalies M of the sun and M' of the moon and of
# the argument of latitude F, then the coefficients of the sine of their sum
# in the longitude (1e-6 degree) and of its cosine in the distance (m).
_LONGITUDE_DISTANCE_TERMS: Final = (
    (0, 0, 1, 0, 6288774, -20905355),
    (2, 0, -1, 0, 1274027, -3699111),
    (2, 0, 0, 0, 658314, -2955968),
    (0, 0, 2, 0, 213618, -569925),
    (0, 1, 0, 0, -185116, 48888),
    (0, 0, 0, 2, -114332, -3149),
    (2, 0, -2, 0, 58793, 246158),
    (2, -1, -1, 0, 57066, -152138),
    (2, 0, 1, 0, 53322, -170733),
    (2, -1, 0, 0, 45758, -204586),
    (0, 1, -1, 0, -40923, -129620),
    (1, 0, 0, 0, -34720, 108743),
    (0, 1, 1, 0, -30383, 104755),
    (2, 0, 0, -2, 15327, 10321),
    (0, 0, 1, 2, -12528, 0),
    (0, 0, 1, -2, 10980, 79661),
    (4, 0, -1, 0, 10675, -34782),
    (0, 0, 3, 0, 10034, -23210),
    (4, 0, -2, 0, 8548, -21636),
    (2, 1, -1, 0, -7888, 24208),
    (2, 1, 0, 0, -6766, 30824),
    (1, 0, -1, 0, -5163, -8379),
    (1, 1, 0, 0, 4987, -16675),
    (2, -1, 1, 0, 4036, -12831),
    (2, 0, 2, 0, 3994, -10445),
    (4, 0, 0, 0, 3861, -11650),
    (2, 0, -3, 0, 3665, 14403),
    (0, 1, -2, 0, -2689, -7003),
    (2, 0, -1, 2, -2602, 0),
    (2, -1, -2, 0, 2390, 10056),
    (1, 0, 1, 0, -2348, 6322),
    (2, -2, 0, 0, 2236, -9884),
    (0, 1, 2, 0, -2120, 5751),
    (0, 2, 0, 0, -2069, 0),
    (2, -2, -1, 0, 2048, -4950),
    (2, 0, 1, -2, -1773, 4130),
    (2, 0, 0, 2, -1595, 0),
    (4, -1, -1, 0, 1215, -3958),
    (0, 0, 2, 2, -1110, 0),
    (3, 0, -1, 0, -892, 3258),
    (2, 1, 1, 0, -810, 2616),
    (4, -1, -2, 0, 759, -1897),
    (0, 2, -1, 0, -713, -2117),
    (2, 2, -1, 0, -700, 2354),
    (2, 1, -2, 0, 691, 0),
    (2, -1, 0, -2, 596, 0),
    (4, 0, 1, 0, 549, -1423),
    (0, 0, 4, 0, 537, -1117),
    (4, -1, 0, 0, 520, -1571),
    (1, 0, -2, 0, -487, -1739),
    (2, 1, 0, -2, -399, 0),
    (0, 0, 2, -2, -381, -4421),
    (1, 1, 1, 0, 351, 0),
    (3, 0, -2, 0, -340, 0),
    (4, 0, -3, 0, 330, 0),
    (2, -1, 2, 0, 327, 0),
    (0, 2, 1, 0, -323, 1165),
    (1, 1, -1, 0, 299, 0),
    (2, 0, 3, 0, 294, 0),
    (2, 0, -1, -2, 0, 8752),
)
# Periodic terms of the latitude: multiples of D, M, M' and F, then the
# coefficient of the sine of their sum (1e-6 degree).
_LATITUDE_TERMS: Final = (
    (0, 0, 0, 1, 5128122),
    (0, 0, 1, 1, 280602),
    (0, 0, 1, -1, 277693),
    (2, 0, 0, -1, 173237),
    (2, 0, -1, 1, 55413),
    (2, 0, -1, -1, 46271),
    (2, 0, 0, 1, 32573),
    (0, 0, 2, 1, 17198),
    (2, 0, 1, -1, 9266),
    (0, 0, 2, -1, 8822),
    (2, -1, 0, -1, 8216),
    (2, 0, -2, -1, 4324),
    (2, 0, 1, 1, 4200),
    (2, 1, 0, -1, -3359),
    (2, -1, -1, 1, 2463),
    (2, -1, 0, 1, 2211),
    (2, -1, -1, -1, 2065),
    (0, 1, -1, -1, -1870),
    (4, 0, -1, -1, 1828),
    (0, 1, 0, 1, -1794),
    (0, 0, 0, 3, -1749),
    (0, 1, -1, 1, -1565),
    (1, 0, 0, 1, -1491),
    (0, 1, 1, 1, -1475),
    (0, 1, 1, -1, -1410),
    (0, 1, 0, -1, -1344),
    (1, 0, 0, -1, -1335),
    (0, 0, 3, 1, 1107),
    (4, 0, 0, -1, 1021),
    (4, 0, -1, 1, 833),
    (0, 0, 1, -3, 777),
    (4, 0, -2, 1, 671),
    (2, 0, 0, -3, 607),
    (2, 0, 2, -1, 596),
    (2, -1, 1, -1, 491),
    (2, 0, -2, 1, -451),
    (0, 0, 3, -1, 439),
    (2, 0, 2, 1, 422),
    (2, 0, -3, -1, 421),
    (2, 1, -1, 1, -366),
    (2, 1, 0, 1, -351),
    (4, 0, 0, 1, 331),
    (2, -1, 1, 1, 315),
    (2, -2, 0, -1, 302),
    (0, 0, 1, 3, -283),
    (2, 1, 1, -1, -229),
    (1, 1, 0, -1, 223),
    (1, 1, 0, 1, 223),
    (0, 1, -2, -1, -220),
    (2, 1, -1, -1, -220),
    (1, 0, 1, 1, -185),
    (2, -1, -2, -1, 181),
    (0, 1, 2, 1, -177),
    (4, 0, -2, -1, 176),
    (4, -1, -1, -1, 166),
    (1, 0, 1, -1, -164),
    (4, 0, 1, -1, 132),
    (1, 0, -1, -1, -119),
    (4, -1, 0, -1, 115),
    (2, -2, 0, 1, 107),
)


def _centuries(moment: datetime, seconds: float = 0.0) -> float:
    """Return the Julian centuries from J2000.0 to an aware moment, plus seconds."""
    return (
        (moment.timestamp() + seconds) / _SECONDS_PER_DAY + _UNIX_EPOCH_JD - _J2000_JD
    ) / _DAYS_PER_CENTURY


def _angle(t: float, *coefficients: float) -> float:
    """Return the angle (radians) of a polynomial of t in degrees, constant first."""
    return math.radians(
        math.fsum(
            coefficient * t**power for power, coefficient in enumerate(coefficients)
        )
    )


def _arcseconds(*terms: float) -> float:
    """Return the angle (radians) of a sum of arcseconds."""
    return math.radians(math.fsum(terms) / 3600)


def _nutation(t: float) -> tuple[float, float]:
    """Return the nutation in longitude and the true obliquity (radians) at t.

    The four main terms depend on the ascending node of the orbit of the
    moon and on the mean longitudes of the sun and of the moon.
    """
    node, sun, moon = (
        _angle(t, *coefficients)
        for coefficients in (
            (125.04452, -1934.136261),
            (280.4665, 36000.7698),
            (218.3165, 481267.8813),
        )
    )
    return _arcseconds(
        -17.20 * math.sin(node),
        -1.32 * math.sin(2 * sun),
        -0.23 * math.sin(2 * moon),
        0.21 * math.sin(2 * node),
    ), _angle(t, 23.4392911, -0.0130042) + _arcseconds(
        9.20 * math.cos(node),
        0.57 * math.cos(2 * sun),
        0.10 * math.cos(2 * moon),
        -0.09 * math.cos(2 * node),
    )


def _terms(
    table: Iterable[tuple[int, ...]],
    fundamentals: tuple[float, float, float, float],
    eccentricity: float,
) -> Iterator[tuple[float, tuple[float, ...]]]:
    """Yield the argument (radians) and the coefficients of each periodic term.

    The coefficients of the terms in the anomaly M of the sun are weighted by
    the eccentricity factor of the orbit of the Earth, which decreases: once
    for M, twice for 2M.
    """
    for row in table:
        yield (
            math.fsum(map(operator.mul, row[:4], fundamentals, strict=True)),
            tuple(coefficient * eccentricity ** abs(row[1]) for coefficient in row[4:]),
        )


def moon_equatorial(moment: datetime) -> tuple[float, float, float]:
    """Return the apparent geocentric position of the moon at an aware moment.

    The right ascension and the declination are in radians, referred to the
    true equator and equinox of date; the distance between the centres of
    the Earth and the moon is in km.
    """
    fundamentals = (
        _angle(
            t := _centuries(moment, _DELTA_T_S),
            297.8501921,
            445267.1114034,
            -0.0018819,
            1 / 545868,
            -1 / 113065000,
        ),
        _angle(t, 357.5291092, 35999.0502909, -0.0001535, 1 / 24490000),
        moon_anomaly := _angle(
            t, 134.9633964, 477198.8675055, 0.0087414, 1 / 69699, -1 / 14712000
        ),
        latitude_argument := _angle(
            t, 93.272095, 483202.0175233, -0.0036539, -1 / 3526000, 1 / 863310000
        ),
    )
    mean_longitude = _angle(
        t, 218.3164477, 481267.88123421, -0.0015786, 1 / 538841, -1 / 65194000
    )
    # Additive terms of the action of Venus and Jupiter and of the flattening
    # of the Earth.
    venus, jupiter, flattening = (
        _angle(t, *coefficients)
        for coefficients in (
            (119.75, 131.849),
            (53.09, 479264.29),
            (313.45, 481266.484),
        )
    )
    eccentricity = 1 - 0.002516 * t - 0.0000074 * t * t
    terms = list(_terms(_LONGITUDE_DISTANCE_TERMS, fundamentals, eccentricity))
    nutation, obliquity = _nutation(t)
    longitude = (
        mean_longitude
        + nutation
        + math.radians(
            math.fsum(
                (
                    3958 * math.sin(venus),
                    1962 * math.sin(mean_longitude - latitude_argument),
                    318 * math.sin(jupiter),
                    *(
                        coefficients[0] * math.sin(argument)
                        for argument, coefficients in terms
                    ),
                )
            )
            / 1e6
        )
    )
    latitude = math.radians(
        math.fsum(
            (
                -2235 * math.sin(mean_longitude),
                382 * math.sin(flattening),
                175 * math.sin(venus - latitude_argument),
                175 * math.sin(venus + latitude_argument),
                127 * math.sin(mean_longitude - moon_anomaly),
                -115 * math.sin(mean_longitude + moon_anomaly),
                *(
                    coefficient * math.sin(argument)
                    for argument, (coefficient,) in _terms(
                        _LATITUDE_TERMS, fundamentals, eccentricity
                    )
                ),
            )
        )
        / 1e6
    )
    return (
        math.atan2(
            math.sin(longitude) * math.cos(obliquity)
            - math.tan(latitude) * math.sin(obliquity),
            math.cos(longitude),
        ),
        math.asin(
            math.sin(latitude) * math.cos(obliquity)
            + math.cos(latitude) * math.sin(obliquity) * math.sin(longitude)
        ),
        _MEAN_DISTANCE_KM
        + math.fsum(
            coefficients[1] * math.cos(argument) for argument, coefficients in terms
        )
        / 1000,
    )


def moon_topocentric(latitude: float, longitude: float, moment: datetime) -> Position:
    """Return the azimuth and elevation (degrees) of the moon centre from the ground.

    moment must be aware. The azimuth is counted from north clockwise; the
    elevation is geometric, lowered by the parallax, without refraction.
    """
    right_ascension, declination, distance = moon_equatorial(moment)
    nutation, obliquity = _nutation(t := _centuries(moment))
    # Hour angle from the apparent sidereal time at Greenwich.
    hour_angle = (
        _angle(t, 280.46061837, 13185000.770053742, 0.000387933, -1 / 38710000)
        + nutation * math.cos(obliquity)
        + math.radians(longitude)
        - right_ascension
    )
    site = math.radians(latitude)
    geocentric = math.asin(
        math.sin(site) * math.sin(declination)
        + math.cos(site) * math.cos(declination) * math.cos(hour_angle)
    )
    return (
        math.degrees(
            math.atan2(
                -math.cos(declination) * math.sin(hour_angle),
                math.sin(declination) * math.cos(site)
                - math.cos(declination) * math.sin(site) * math.cos(hour_angle),
            )
        )
        % 360,
        math.degrees(
            math.atan2(
                math.sin(geocentric) - _EARTH_RADIUS_KM / distance,
                math.cos(geocentric),
            )
        ),
    )
