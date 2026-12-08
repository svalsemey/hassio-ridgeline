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
# Line colour as [red, green, blue], absent for the automatic palette.
CONF_LINE_COLOR: Final = "line_color"
# Switch of the options form showing the line colour field; it is not stored,
# the presence of the line colour telling its state.
CONF_CUSTOM_LINE_COLOR: Final = "custom_line_color"
CONF_COLOR_SCHEME: Final = "color_scheme"
CONF_TIME_FORMAT: Final = "time_format"
# Height (degrees) the upper limb of a body must clear above the relief for
# the visible binary sensors: trees and roofs are not in the elevation data.
CONF_VISIBILITY_MARGIN: Final = "visibility_margin"


class ColorScheme(StrEnum):
    """Palette of the pictures; AUTO follows the dark mode of the dashboard."""

    AUTO = "auto"
    LIGHT = "light"
    DARK = "dark"


class TimeFormat(StrEnum):
    """Clock of the ridge labels."""

    H24 = "24h"
    H12 = "12h"


DEFAULT_OBSERVER_HEIGHT_M: Final = 2.0
DEFAULT_AZIMUTH_MIN: Final = 60.0
DEFAULT_AZIMUTH_MAX: Final = 300.0
# A few degrees below the astronomical horizon keep the slopes falling
# towards the valley in the picture.
DEFAULT_ELEVATION_MIN: Final = -6.0
DEFAULT_ELEVATION_MAX: Final = 70.0
DEFAULT_COLOR_SCHEME: Final = ColorScheme.AUTO
DEFAULT_TIME_FORMAT: Final = TimeFormat.H24
# The visible binary sensors are geometric by default, like the images.
DEFAULT_VISIBILITY_MARGIN: Final = 0.0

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
RELIEF_VERSION: Final = 1
# Credit required by the elevation data.
ATTRIBUTION: Final = (
    "Terrain: SRTM data courtesy of the U.S. Geological Survey, tiles by Mapzen"
)
