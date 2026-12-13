"""Constants of the Ridgeline integration.

This module imports nothing from Home Assistant, so the computation modules
(terrain, relief, ephemeris, render) can share it and stay testable on their
own.
"""

from enum import StrEnum
from typing import Final

DOMAIN: Final = "ridgeline"

## Config entry data

# Form field of the observer location (latitude and longitude), stored as
# CONF_LATITUDE and CONF_LONGITUDE in the entry data.
CONF_LOCATION: Final = "location"
# Height of the observer above the terrain at the site (m): the observer
# altitude is the DEM ground plus this height.
CONF_OBSERVER_HEIGHT: Final = "observer_height"
# Source entities: azimuth (degrees from north, clockwise) and apparent
# elevation (degrees) of the sun, the same for the moon, and the optional
# moon tilt (degrees, clockwise rotation of a phase picture lit on the right
# while waxing, as published by Moon Astro).
CONF_SUN_AZIMUTH_ENTITY: Final = "sun_azimuth_entity"
CONF_SUN_ELEVATION_ENTITY: Final = "sun_elevation_entity"
CONF_MOON_AZIMUTH_ENTITY: Final = "moon_azimuth_entity"
CONF_MOON_ELEVATION_ENTITY: Final = "moon_elevation_entity"
CONF_MOON_TILT_ENTITY: Final = "moon_tilt_entity"
# Source entities in drawing order: the sun pair is required, the moon ones
# are optional.
SUN_ENTITY_KEYS: Final = (CONF_SUN_AZIMUTH_ENTITY, CONF_SUN_ELEVATION_ENTITY)
MOON_ENTITY_KEYS: Final = (
    CONF_MOON_AZIMUTH_ENTITY,
    CONF_MOON_ELEVATION_ENTITY,
    CONF_MOON_TILT_ENTITY,
)
SOURCE_ENTITY_KEYS: Final = (*SUN_ENTITY_KEYS, *MOON_ENTITY_KEYS)

## Config entry options

# Frame of the panorama: azimuth_max below azimuth_min makes a frame facing
# north, equal bounds make a full turn.
CONF_AZIMUTH_MIN: Final = "azimuth_min"
CONF_AZIMUTH_MAX: Final = "azimuth_max"
CONF_ELEVATION_MIN: Final = "elevation_min"
CONF_ELEVATION_MAX: Final = "elevation_max"
# Palette of the pictures: see ColorScheme.
CONF_COLOR_SCHEME: Final = "color_scheme"
# Colour of the relief, of the sun course and of the ridge times: a
# ColorChoice, CUSTOM taking the [red, green, blue] colour of the matching
# custom option.
CONF_RELIEF_COLOR: Final = "relief_color"
CONF_RELIEF_CUSTOM_COLOR: Final = "relief_custom_color"
CONF_COURSE_COLOR: Final = "course_color"
CONF_COURSE_CUSTOM_COLOR: Final = "course_custom_color"
CONF_RIDGE_TIMES_COLOR: Final = "ridge_times_color"
CONF_RIDGE_TIMES_CUSTOM_COLOR: Final = "ridge_times_custom_color"
# Weight level of the relief lines, from MIN_RELIEF_WIDTH (finest) to
# MAX_RELIEF_WIDTH (boldest).
CONF_RELIEF_WIDTH: Final = "relief_width"
# Switches drawing the sun course, the dots of its hours, and the times of
# the ridge rise and set above their crossings.
CONF_SHOW_COURSE: Final = "show_course"
CONF_SHOW_HOUR_DOTS: Final = "show_hour_dots"
CONF_SHOW_RIDGE_TIMES: Final = "show_ridge_times"
# Clock of the ridge times: see TimeFormat.
CONF_TIME_FORMAT: Final = "time_format"
# Whether the pictures draw the sun and the moon: a dashboard may lay its own
# icons over the pictures instead, placed by the position sensors.
CONF_SHOW_SUN: Final = "show_sun"
CONF_SHOW_MOON: Final = "show_moon"
# Diameter of the sun and of the moon on the pictures, in degrees of the
# frame, from MIN_BODY_SIZE to MAX_BODY_SIZE; the masking sensors refer to it,
# drawn or not.
CONF_BODY_SIZE: Final = "body_size"
# Height (degrees) the upper limb of a body must clear above the relief for
# the visible binary sensors: trees and roofs are not in the elevation data.
CONF_VISIBILITY_MARGIN: Final = "visibility_margin"


class ColorScheme(StrEnum):
    """Palette of the pictures; AUTO follows the dark mode of the dashboard."""

    AUTO = "auto"
    LIGHT = "light"
    DARK = "dark"


class ColorChoice(StrEnum):
    """Colour of a drawn element.

    A text colour of the theme, the blue gray of the integration palette, or
    a custom one.
    """

    PRIMARY = "primary"
    SECONDARY = "secondary"
    BLUE_GRAY = "blue_gray"
    CUSTOM = "custom"


class TimeFormat(StrEnum):
    """Clock of the ridge times."""

    H24 = "24h"
    H12 = "12h"


DEFAULT_OBSERVER_HEIGHT_M: Final = 2.0
DEFAULT_AZIMUTH_MIN: Final = 60.0
DEFAULT_AZIMUTH_MAX: Final = 300.0
# The default frame faces south, where the sun passes at noon north of the
# tropics; entries created in the Southern Hemisphere start with this frame
# facing north instead, stored in their options.
SOUTHERN_FRAME: Final = {CONF_AZIMUTH_MIN: 240.0, CONF_AZIMUTH_MAX: 120.0}
# A few degrees below the astronomical horizon keep the slopes falling
# towards the valley in the picture.
DEFAULT_ELEVATION_MIN: Final = -6.0
DEFAULT_ELEVATION_MAX: Final = 70.0
DEFAULT_COLOR_SCHEME: Final = ColorScheme.AUTO
# The relief keeps the blue gray of the palette, softer than a text colour
# on the lines of the foreground; the sun course and the ridge times take the
# more discreet secondary text colour.
DEFAULT_RELIEF_COLOR: Final = ColorChoice.BLUE_GRAY
DEFAULT_COURSE_COLOR: Final = ColorChoice.SECONDARY
DEFAULT_RIDGE_TIMES_COLOR: Final = ColorChoice.SECONDARY
# First value offered for a custom colour: a blue legible on light and dark
# cards.
DEFAULT_CUSTOM_COLOR: Final = (3, 169, 244)
# Weight levels of the relief lines, each scaling the stroke widths computed
# with the relief (see render.py).
MIN_RELIEF_WIDTH: Final = 1
MAX_RELIEF_WIDTH: Final = 10
DEFAULT_RELIEF_WIDTH: Final = 5
DEFAULT_SHOW_COURSE: Final = True
DEFAULT_SHOW_HOUR_DOTS: Final = True
DEFAULT_SHOW_RIDGE_TIMES: Final = True
DEFAULT_TIME_FORMAT: Final = TimeFormat.H24
DEFAULT_SHOW_SUN: Final = True
DEFAULT_SHOW_MOON: Final = True
# Diameter of the sun and of the moon, in degrees of the frame: both bodies
# look about half a degree wide in the sky, so they share it. At 10 px per
# degree, 2 degrees still show the phase of the moon, and 10 degrees stay
# small beside the 240 degrees of the default frame.
MIN_BODY_SIZE: Final = 2.0
MAX_BODY_SIZE: Final = 10.0
DEFAULT_BODY_SIZE: Final = 5.0
# The visible binary sensors are geometric by default, like the images.
DEFAULT_VISIBILITY_MARGIN: Final = 0.0
# Colour option, custom colour option and default colour of the relief, of
# the sun course and of the ridge times, in this order.
COLOR_OPTIONS: Final = (
    (CONF_RELIEF_COLOR, CONF_RELIEF_CUSTOM_COLOR, DEFAULT_RELIEF_COLOR),
    (CONF_COURSE_COLOR, CONF_COURSE_CUSTOM_COLOR, DEFAULT_COURSE_COLOR),
    (CONF_RIDGE_TIMES_COLOR, CONF_RIDGE_TIMES_CUSTOM_COLOR, DEFAULT_RIDGE_TIMES_COLOR),
)
# Bounds of the numeric appearance options, which the renderer checks.
APPEARANCE_RANGES: Final = {
    CONF_RELIEF_WIDTH: (MIN_RELIEF_WIDTH, MAX_RELIEF_WIDTH),
    CONF_BODY_SIZE: (MIN_BODY_SIZE, MAX_BODY_SIZE),
}
# Appearance options of the moon, left out for an entry without moon sources.
MOON_APPEARANCE_KEYS: Final = (CONF_SHOW_MOON,)

## Panorama geometry

# Drawing scale and azimuth resolution of the rays: 10 px per degree gives
# the 2400 x 760 px picture of the default frame, and 0.2 degree is 2 px.
PX_PER_DEG: Final = 10.0
STEP_DEG: Final = 0.2
# Ray length: the farthest relief that can stand out above nearer ridges.
RADIUS_M: Final = 100_000
# Rays are sampled every NEAR_STEP_M from MIN_DISTANCE_M (which skips the
# building itself) up to FINE_RANGE_M, where the foreground detail is drawn,
# then every FAR_STEP_M.
MIN_DISTANCE_M: Final = 50
NEAR_STEP_M: Final = 30
FINE_RANGE_M: Final = 8_000
FAR_STEP_M: Final = 120
# Terrestrial refraction coefficient k: light rays bend with the curvature of
# the Earth and lift distant relief by d² k / (2 R).
TERRESTRIAL_REFRACTION: Final = 0.13
# A site whose disc of RADIUS_M covers more tiles than this (polar regions)
# is refused rather than downloading hundreds of megabytes.
MAX_TILES: Final = 16

## Updates and storage

# Bursts of source changes (azimuth and elevation are written one after the
# other) collapse into one render; the sun moves 0.25 degree, 2.5 px, a
# minute.
RENDER_COOLDOWN_S: Final = 60.0
STORAGE_VERSION: Final = 1
# Version of the relief computation, part of the stored relief key: raising
# it recomputes the reliefs stored by earlier releases.
RELIEF_VERSION: Final = 2
# Credit required by the elevation data.
ATTRIBUTION: Final = (
    "Terrain: SRTM data courtesy of the U.S. Geological Survey, tiles by Mapzen"
)
