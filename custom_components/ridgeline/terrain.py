"""SRTM 1" elevation tiles and terrain rays.

Nothing here imports Home Assistant. Tiles are the public Mapzen "skadi"
files: 3601 x 3601 big-endian int16 samples covering one degree, the last row
and column overlapping the next tile. A downloaded tile is inflated once into
a raw .hgt file, then memory-mapped read-only, so only the pages actually
sampled are read, through the page cache, without copying a tile into the
process heap.

Rays leave the site every step over the full turn and are sampled along great
circles of a spherical Earth: finely up to the foreground range, more coarsely
beyond. Each sample gets its apparent elevation angle, corrected for the
curvature of the Earth and the terrestrial refraction.

The tiles cover the oceans too, with the depth of the seabed: the samples
below sea level are raised to it (to the ground of a site lying lower), so
the seabed never shows as relief.
"""

from collections.abc import Buffer, Mapping
from dataclasses import dataclass
import math
import os
from pathlib import Path
import tempfile
from typing import IO, Final
import zlib

import numpy as np
import numpy.typing as npt

from .const import (
    FAR_STEP_M,
    FINE_RANGE_M,
    MAX_TILES,
    MIN_DISTANCE_M,
    NEAR_STEP_M,
    TERRESTRIAL_REFRACTION,
)
from .models import Site

TILE_SIZE: Final = 3601
TILE_BYTES: Final = TILE_SIZE * TILE_SIZE * 2
TILE_VOID: Final = -32768
EARTH_RADIUS_M: Final = 6_371_008.8
TILE_URL: Final = (
    "https://s3.amazonaws.com/elevation-tiles-prod/skadi/{folder}/{name}.hgt.gz"
)

# A tile is named after the latitude and longitude of its south-west corner.
type TileKey = tuple[int, int]
type FloatArray = npt.NDArray[np.float64]
# Samples of a tile file mapped read-only, rows from north to south.
type _TileMap = np.memmap[tuple[int, int], np.dtype[np.int16]]

# Intervals between samples along a tile side.
_SPAN: Final = TILE_SIZE - 1
# Inflation proceeds by chunks of input and of output: the inflater never
# copies more than a chunk of pending input, and a decompression bomb writes
# at most one chunk past the tile size before it is rejected.
_INFLATE_CHUNK: Final = 1 << 20
# Rays are sampled by blocks of azimuths: the float64 intermediates of a
# block stay around 3 MB with the full ray length.
_BLOCK_RAYS: Final = 64
# Row and column offsets of the four corners of a bilinear cell, in the order
# north-west, north-east, south-west, south-east.
_CORNER_ROWS: Final = np.array([[0], [0], [1], [1]])
_CORNER_COLUMNS: Final = np.array([[0], [1], [0], [1]])
# Margin (degrees) widening the disc of tile_keys, so a sample computed
# exactly on its rim never falls in a tile left out by rounding.
_RIM_MARGIN_DEG: Final = 1e-7


class TerrainError(Exception):
    """Raised for an invalid tile payload, too many tiles or an unusable tile."""


def tile_name(key: TileKey) -> str:
    """Return the skadi name of a tile, such as N45E006 or S12W077."""
    latitude, longitude = key
    return (
        f"{'NS'[latitude < 0]}{abs(latitude):02d}"
        f"{'EW'[longitude < 0]}{abs(longitude):03d}"
    )


def tile_url(key: TileKey) -> str:
    """Return the download URL of a tile."""
    return TILE_URL.format(folder=(name := tile_name(key))[:3], name=name)


def _half_width(latitude: float, angular: float, parallel: float) -> float:
    """Return the longitude half-width (deg) of a disc along a parallel.

    The disc is centred on latitude (rad) with an angular radius (rad), and
    the parallel (rad) crosses it. Along a parallel inside a disc reaching a
    pole the ratio tends to minus infinity: every longitude is covered.
    """
    return math.degrees(
        math.acos(
            max(
                -1.0,
                min(
                    1.0,
                    (math.cos(angular) - math.sin(latitude) * math.sin(parallel))
                    / (math.cos(latitude) * math.cos(parallel)),
                ),
            )
        )
    )


def tile_keys(site: Site, radius: float) -> list[TileKey]:
    """Return the sorted keys of the tiles within radius m of the site.

    The disc is split into one-degree bands of latitude. Its longitude
    half-width along a parallel grows from its southern edge to a single
    maximum, then shrinks to its northern edge, so the widest parallel of a
    band is the one nearest to that maximum. Longitudes wrap at the
    antimeridian. Raises TerrainError beyond MAX_TILES.
    """
    angular = radius / EARTH_RADIUS_M
    latitude = math.radians(site.latitude)
    south, north = (
        site.latitude + sign * (math.degrees(angular) + _RIM_MARGIN_DEG)
        for sign in (-1, 1)
    )
    widest = math.degrees(
        math.asin(max(-1.0, min(1.0, math.sin(latitude) / math.cos(angular))))
    )
    keys = sorted(
        {
            (band, (column + 180) % 360 - 180)
            for band in range(
                max(math.floor(south), -90), min(math.floor(north), 89) + 1
            )
            for half in (
                _half_width(
                    latitude,
                    angular,
                    math.radians(min(max(widest, band, south), band + 1, north)),
                )
                + _RIM_MARGIN_DEG,
            )
            for column in range(
                math.floor(site.longitude - half), math.floor(site.longitude + half) + 1
            )
        }
    )
    if len(keys) > MAX_TILES:
        raise TerrainError(
            f"{len(keys)} tiles needed around the site, at most {MAX_TILES} allowed"
        )
    return keys


def _inflate(payload: Buffer, handle: IO[bytes]) -> None:
    """Write the inflated gzip payload, stopping one chunk past the tile size.

    The payload is fed by slices of a memoryview, so the input pending in
    the inflater, which it copies on every call, is one slice at most; once
    the input is fed, the inflater is drained of its pending output. It is
    never flushed: flush() would inflate the whole remaining input, whatever
    its size.
    """
    inflater = zlib.decompressobj(wbits=zlib.MAX_WBITS | 16)
    view, written = memoryview(payload), 0
    slices = (
        view[start : start + _INFLATE_CHUNK]
        for start in range(0, len(view), _INFLATE_CHUNK)
    )
    while not inflater.eof and written <= TILE_BYTES:
        data = inflater.unconsumed_tail or next(slices, b"")
        if not (block := inflater.decompress(data, _INFLATE_CHUNK)) and not data:
            break
        written += handle.write(block)
    if written != TILE_BYTES or not inflater.eof:
        raise TerrainError(f"{written} bytes inflated, {TILE_BYTES} expected")


def store_tile(payload: Buffer, path: Path) -> None:
    """Inflate a downloaded .hgt.gz payload into a raw .hgt file, atomically.

    The tile is written to a temporary file of the same directory, synced,
    then renamed over path, so path is either absent or complete. Raises
    TerrainError for a payload that is not gzip or not exactly one tile; the
    temporary file is removed whatever happens.
    """
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=f".{path.name}.", suffix=".part", delete_on_close=False
    ) as handle:
        try:
            _inflate(payload, handle)
        except zlib.error as err:
            raise TerrainError(f"invalid gzip payload: {err}") from err
        handle.flush()
        os.fsync(handle.fileno())
        handle.close()
        Path(handle.name).replace(path)


def ray_distances(radius: float) -> FloatArray:
    """Return the sample distances (m) along a ray.

    Every NEAR_STEP_M from MIN_DISTANCE_M up to FINE_RANGE_M excluded, then
    every FAR_STEP_M from FINE_RANGE_M up to radius included.
    """
    return np.concatenate(
        (
            np.arange(MIN_DISTANCE_M, FINE_RANGE_M, NEAR_STEP_M),
            np.arange(FINE_RANGE_M, math.floor(radius) + 1, FAR_STEP_M),
        ),
        dtype=np.float64,
    )


def fine_count() -> int:
    """Return the number of sample distances below FINE_RANGE_M."""
    return len(range(MIN_DISTANCE_M, FINE_RANGE_M, NEAR_STEP_M))


@dataclass(frozen=True, slots=True, kw_only=True)
class RayGrid:
    """Terrain sampled along the rays of the full turn.

    azimuths run north first, clockwise; heights (m) never go below sea
    level, or below the ground of a site lying lower, and are NaN over voids
    and absent tiles; angles are the apparent elevations (deg) of the samples
    seen from observer_altitude, NaN where the height is. site_ground is the
    elevation data at the site itself, None when it has no value there.
    """

    azimuths: FloatArray
    distances: FloatArray
    heights: npt.NDArray[np.float32]
    angles: npt.NDArray[np.float32]
    observer_altitude: float
    site_ground: float | None
    voids: int


def _open_tile(path: Path) -> _TileMap:
    """Map a raw tile read-only, rejecting a file of the wrong size."""
    if path.stat().st_size != TILE_BYTES:
        raise TerrainError(f"{path.name} is not a {TILE_SIZE} x {TILE_SIZE} tile")
    return np.memmap(path, dtype=">i2", mode="r", shape=(TILE_SIZE, TILE_SIZE))


def _sample(
    tiles: Mapping[TileKey, _TileMap],
    latitudes: FloatArray,
    longitudes: FloatArray,
) -> FloatArray:
    """Return the bilinear heights (m) of points, NaN over voids and absent tiles.

    Longitudes are wrapped to [-180, 180) first. A cell with a void corner
    has no height, whatever the weight of that corner.
    """
    longitudes = (longitudes + 180) % 360 - 180
    heights = np.full(latitudes.shape, np.nan)
    bands, columns = np.floor(latitudes), np.floor(longitudes)
    for (band, column), tile in tiles.items():
        if not (mask := (bands == band) & (columns == column)).any():
            continue
        row = (band + 1 - latitudes[mask]) * _SPAN
        col = (longitudes[mask] - column) * _SPAN
        row_index = np.minimum(row.astype(np.intp), _SPAN - 1)
        col_index = np.minimum(col.astype(np.intp), _SPAN - 1)
        corners = tile[row_index + _CORNER_ROWS, col_index + _CORNER_COLUMNS].astype(
            np.float64
        )
        corners[corners == TILE_VOID] = np.nan
        north = corners[0] + (corners[1] - corners[0]) * (col - col_index)
        south = corners[2] + (corners[3] - corners[2]) * (col - col_index)
        heights[mask] = north + (south - north) * (row - row_index)
    return heights


def _destinations(
    site: Site, azimuths: FloatArray, distances: FloatArray
) -> tuple[FloatArray, FloatArray]:
    """Return the latitudes and longitudes (deg) of every azimuth x distance point.

    Great circles of a spherical Earth; longitudes are not wrapped.
    """
    latitude, angular = math.radians(site.latitude), distances / EARTH_RADIUS_M
    bearing = np.radians(azimuths)[:, None]
    sin_latitude = math.sin(latitude) * np.cos(angular) + math.cos(latitude) * np.sin(
        angular
    ) * np.cos(bearing)
    return np.degrees(np.arcsin(sin_latitude)), site.longitude + np.degrees(
        np.arctan2(
            np.sin(bearing) * np.sin(angular) * math.cos(latitude),
            np.cos(angular) - math.sin(latitude) * sin_latitude,
        )
    )


def _ground(
    maps: Mapping[TileKey, _TileMap],
    site: Site,
) -> float | None:
    """Return the height of the elevation data at the site, None where it has none."""
    height = float(
        _sample(maps, np.array([site.latitude]), np.array([site.longitude]))[0]
    )
    return None if math.isnan(height) else height


def site_ground(site: Site, tiles: Mapping[TileKey, Path]) -> float | None:
    """Return the altitude (m) of the ground at the site in the elevation data.

    The same bilinear height as the one the relief stands on: None over a
    void or outside the tiles. Raises TerrainError for a tile file of the
    wrong size.
    """
    return _ground({key: _open_tile(path) for key, path in tiles.items()}, site)


def ray_grid(
    site: Site,
    tiles: Mapping[TileKey, Path],
    step_deg: float,
    radius: float,
) -> RayGrid:
    """Sample the terrain along the rays of the full turn, every step_deg.

    tiles maps the tiles the rays may cross to their raw files; samples in a
    tile missing from the mapping are voids. The observer stands
    site.observer_height above the elevation data at the site, or above
    site.fallback_ground where it has none.
    Samples below sea level are raised to it, as the tiles give the seabed
    under the sea surface; from a site below sea level they are raised to
    its ground only, so a basin such as the Dead Sea keeps its floor. The
    apparent angle of a sample at distance d is atan2(h - (altitude +
    d² (1 - k) / 2R), d). Raises TerrainError for a tile file of the wrong
    size.
    """
    maps = {key: _open_tile(path) for key, path in tiles.items()}
    azimuths = np.arange(round(360 / step_deg), dtype=np.float64) * step_deg
    distances = ray_distances(radius)
    ground = (
        site.fallback_ground if (measured := _ground(maps, site)) is None else measured
    )
    altitude = ground + site.observer_height
    drop = altitude + distances**2 * (1 - TERRESTRIAL_REFRACTION) / (2 * EARTH_RADIUS_M)
    heights = np.empty((len(azimuths), len(distances)), dtype=np.float32)
    angles = np.empty_like(heights)
    for first in range(0, len(azimuths), _BLOCK_RAYS):
        block = slice(first, first + _BLOCK_RAYS)
        # The samples are raised to sea level, or to the ground of a site
        # below it; np.maximum keeps the voids, as NaN wins the comparison.
        heights[block] = (
            sampled := np.maximum(
                _sample(maps, *_destinations(site, azimuths[block], distances)),
                min(0.0, ground),
            )
        )
        angles[block] = np.degrees(np.arctan2(sampled - drop, distances))
    return RayGrid(
        azimuths=azimuths,
        distances=distances,
        heights=heights,
        angles=angles,
        observer_altitude=altitude,
        site_ground=measured,
        voids=int(np.isnan(heights).sum()),
    )


def visibility(angles: npt.NDArray[np.floating]) -> npt.NDArray[np.bool]:
    """Flag the samples rising above every nearer sample of their ray.

    Rays run along the last axis; a NaN sample is never visible and hides
    nothing.
    """
    filled: npt.NDArray[np.floating] = np.where(np.isnan(angles), -np.inf, angles)
    visible: npt.NDArray[np.bool] = np.isfinite(filled)
    visible[..., 1:] &= (
        filled[..., 1:] > np.maximum.accumulate(filled, axis=-1)[..., :-1]
    )
    return visible
