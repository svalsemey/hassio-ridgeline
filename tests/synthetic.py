"""Synthetic SRTM tiles of an analytic alpine terrain around a neutral test site.

The terrain is a function of the distance and azimuth from SITE:
- a valley floor at 500 m around the site, then a hillside rising at 12 %
  from 600 m to 6.6 km (slope breaks at both ends) with a terrace step
  around 3.5 km (a convex and a concave break);
- spurs and gullies on the hillside: 18 radial corrugations fading in from
  600 m;
- a ring of ridges between 8 and 20 km whose distance and height change with
  the azimuth, and a higher ring at 25 km re-emerging behind the lower parts
  of the first one (silhouettes);
- a void patch about 5 km south-east of the site, centred on VOID_SITE.

coastal_tile gives a coast instead: flat land west of a straight shore,
seabed east of it, as the skadi tiles describe the sea.
"""

from dataclasses import replace
from functools import cache
import gzip
import math
from pathlib import Path
from typing import Final

from custom_components.ridgeline.models import Site
from custom_components.ridgeline.terrain import (
    EARTH_RADIUS_M,
    TILE_SIZE,
    TILE_VOID,
    TileKey,
    tile_name,
)
import numpy as np

SITE: Final = Site(
    latitude=45.5, longitude=6.5, observer_height=2.0, fallback_ground=500.0
)
# Ray length of the tests: the disc around SITE stays inside tile N45E006.
TEST_RADIUS: Final = 30_000

# Metres per degree of latitude, and of longitude at the site.
_NORTH_M: Final = math.radians(EARTH_RADIUS_M)
_EAST_M: Final = _NORTH_M * math.cos(math.radians(SITE.latitude))
# East and north offsets (m) of the centre of the void patch from SITE.
_VOID_EAST_M: Final = 4000
_VOID_NORTH_M: Final = -3000
# Site at the centre of the void patch, where the elevation data has no
# value.
VOID_SITE: Final = replace(
    SITE,
    latitude=SITE.latitude + _VOID_NORTH_M / _NORTH_M,
    longitude=SITE.longitude + _VOID_EAST_M / _EAST_M,
)


@cache
def synthetic_tile(key: TileKey) -> bytes:
    """Return the raw big-endian int16 samples of a synthetic tile."""
    steps = np.arange(TILE_SIZE, dtype=np.float32) / (TILE_SIZE - 1)
    north = ((key[0] + 1 - steps - SITE.latitude) * _NORTH_M)[:, None]
    east = ((key[1] + steps - SITE.longitude) * _EAST_M)[None, :]
    distance, azimuth = np.hypot(east, north), np.arctan2(east, north)
    heights = (
        500
        + 0.12 * np.clip(distance - 600, 0, 6000)
        + 35 * (1 + np.tanh((distance - 3500) / 80))
        + 45 * np.clip((distance - 600) / 2000, 0, 1) * np.cos(18 * azimuth)
        + (900 + 450 * (1 + np.sin(3 * azimuth)))
        * np.exp(-(((distance - 14000 - 6000 * np.sin(2 * azimuth + 0.5)) / 2500) ** 2))
        + 2200
        * (1 + 0.3 * np.cos(3 * azimuth))
        * np.exp(-(((distance - 25000) / 3000) ** 2))
    )
    heights[np.hypot(east - _VOID_EAST_M, north - _VOID_NORTH_M) < 300] = TILE_VOID
    return np.rint(heights).astype(">i2").tobytes()


@cache
def coastal_tile(level: int) -> bytes:
    """Return the raw samples of tile N45E006 cut by a shore 300 m east of SITE.

    The land lies at level + 2 m west of the shore; the seabed east of it
    starts at level - 10 m and deepens by 5 % down to level - 3000 m, as the
    ocean bathymetry of the skadi tiles.
    """
    east = (6 + np.arange(TILE_SIZE) / (TILE_SIZE - 1) - SITE.longitude) * _EAST_M
    return (
        np.broadcast_to(
            np.rint(
                level
                + np.where(
                    east < 300, 2.0, np.maximum(-10 - (east - 300) * 0.05, -3000)
                )
            ),
            (TILE_SIZE, TILE_SIZE),
        )
        .astype(">i2")
        .tobytes()
    )


@cache
def synthetic_tile_gz(key: TileKey) -> bytes:
    """Return a synthetic tile compressed as the skadi .hgt.gz files."""
    return gzip.compress(synthetic_tile(key), compresslevel=1, mtime=0)


def write_tile(directory: Path, key: TileKey, payload: bytes | None = None) -> Path:
    """Write a raw .hgt file, the synthetic tile by default, and return its path."""
    (path := directory / f"{tile_name(key)}.hgt").write_bytes(
        synthetic_tile(key) if payload is None else payload
    )
    return path
