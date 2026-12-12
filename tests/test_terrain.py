"""Tests for the elevation tiles and the terrain rays."""

import gzip
import math
from pathlib import Path
import tracemalloc
import zlib

from custom_components.ridgeline.const import MAX_TILES, RADIUS_M
from custom_components.ridgeline.models import Site
from custom_components.ridgeline.terrain import (
    EARTH_RADIUS_M,
    TILE_BYTES,
    TILE_SIZE,
    TILE_VOID,
    TerrainError,
    TileKey,
    _destinations,
    fine_count,
    ray_distances,
    ray_grid,
    site_ground,
    store_tile,
    tile_keys,
    tile_name,
    tile_url,
    visibility,
)
import numpy as np
import pytest

from .synthetic import (
    SITE,
    TEST_RADIUS,
    VOID_SITE,
    coastal_tile,
    synthetic_tile,
    synthetic_tile_gz,
    write_tile,
)

KEY: TileKey = (45, 6)


@pytest.fixture(name="tile_path", scope="module")
def tile_path_fixture(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Return the raw synthetic tile around the test site."""
    return write_tile(tmp_path_factory.mktemp("tiles"), KEY)


@pytest.mark.parametrize(
    ("key", "name"),
    [
        ((45, 6), "N45E006"),
        ((-12, -77), "S12W077"),
        ((0, 0), "N00E000"),
        ((-1, -1), "S01W001"),
        ((59, 179), "N59E179"),
        ((-90, -180), "S90W180"),
    ],
)
def test_tile_name(key: TileKey, name: str) -> None:
    """Test the skadi names of tiles in every quadrant."""
    assert tile_name(key) == name


@pytest.mark.parametrize(
    ("key", "url"),
    [
        (
            (45, 6),
            "https://s3.amazonaws.com/elevation-tiles-prod/skadi/N45/N45E006.hgt.gz",
        ),
        (
            (-12, -77),
            "https://s3.amazonaws.com/elevation-tiles-prod/skadi/S12/S12W077.hgt.gz",
        ),
    ],
)
def test_tile_url(key: TileKey, url: str) -> None:
    """Test the download URLs of tiles."""
    assert tile_url(key) == url


@pytest.mark.parametrize(
    ("site", "radius", "keys"),
    [
        (SITE, TEST_RADIUS, [(45, 6)]),
        (
            SITE,
            RADIUS_M,
            [(band, column) for band in (44, 45, 46) for column in (5, 6, 7)],
        ),
        (
            Site(latitude=10.5, longitude=179.9, observer_height=2),
            30_000,
            [(10, -180), (10, 179)],
        ),
        (
            Site(latitude=-10, longitude=-180, observer_height=2),
            30_000,
            [(-11, -180), (-11, 179), (-10, -180), (-10, 179)],
        ),
        (
            Site(latitude=0.05, longitude=-0.05, observer_height=2),
            30_000,
            [(-1, -1), (-1, 0), (0, -1), (0, 0)],
        ),
        (
            Site(latitude=-33.9, longitude=18.4, observer_height=2),
            RADIUS_M,
            [(band, column) for band in (-35, -34) for column in (17, 18, 19)],
        ),
    ],
)
def test_tile_keys(site: Site, radius: float, keys: list[TileKey]) -> None:
    """Test the tiles touched by the disc around a site, antimeridian included.

    Every sample of the rays, cast every 0.1 degree, lies in one of them.
    """
    assert tile_keys(site, radius) == keys
    latitudes, longitudes = _destinations(
        site, np.arange(3600) * 0.1, ray_distances(radius)
    )
    assert {
        (int(band), int(column))
        for band, column in zip(
            np.floor(latitudes).ravel(),
            np.floor((longitudes + 180) % 360 - 180).ravel(),
            strict=True,
        )
    } <= set(keys)


@pytest.mark.parametrize(
    ("latitude", "radius"), [(80, RADIUS_M), (89.9, 30_000), (-90, 30_000)]
)
def test_tile_keys_too_many(latitude: float, radius: float) -> None:
    """Test that sites needing too many tiles, near the poles, are refused."""
    with pytest.raises(TerrainError, match=f"at most {MAX_TILES} allowed"):
        tile_keys(Site(latitude=latitude, longitude=0, observer_height=2), radius)


def test_store_tile(tmp_path: Path) -> None:
    """Test that a payload is inflated over the previous file, without leftovers."""
    (path := tmp_path / "N45E006.hgt").write_bytes(b"previous")
    store_tile(synthetic_tile_gz(KEY), path)
    assert path.read_bytes() == synthetic_tile(KEY)
    assert [item.name for item in tmp_path.iterdir()] == [path.name]


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (b"not gzip", "invalid gzip payload"),
        (b"", "0 bytes inflated"),
        (gzip.compress(bytes(1000)), "1000 bytes inflated"),
        (slice(1_000_000), "bytes inflated"),
        (slice(-8), f"{TILE_BYTES} bytes inflated"),
    ],
    ids=["not_gzip", "empty", "short", "truncated", "without_trailer"],
)
def test_store_tile_invalid(
    tmp_path: Path, payload: bytes | slice, message: str
) -> None:
    """Test that invalid payloads leave the previous file and no temporary file.

    A slice cuts the payload of a valid tile.
    """
    (path := tmp_path / "N45E006.hgt").write_bytes(b"previous")
    with pytest.raises(TerrainError, match=message):
        store_tile(
            synthetic_tile_gz(KEY)[payload] if isinstance(payload, slice) else payload,
            path,
        )
    assert path.read_bytes() == b"previous"
    assert [item.name for item in tmp_path.iterdir()] == [path.name]


def test_store_tile_bad_gzip_cause(tmp_path: Path) -> None:
    """Test that a payload that is not gzip keeps the zlib error as cause."""
    with pytest.raises(TerrainError) as info:
        store_tile(b"not gzip", tmp_path / "N45E006.hgt")
    assert isinstance(info.value.__cause__, zlib.error)


def test_store_tile_memory(tmp_path: Path) -> None:
    """Test that the inflation never holds a copy of the remaining payload.

    The payload is fed by bounded slices: the memory used stays below the
    size of the payload, whatever it is.
    """
    payload = bytearray(synthetic_tile_gz(KEY))
    tracemalloc.start()
    try:
        store_tile(payload, tmp_path / "N45E006.hgt")
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < len(payload)


def test_store_tile_bomb(tmp_path: Path) -> None:
    """Test that a decompression bomb is cut one chunk past the tile size."""
    with pytest.raises(TerrainError) as info:
        store_tile(gzip.compress(bytes(4 * TILE_BYTES), 9), tmp_path / "bomb.hgt")
    assert TILE_BYTES < int(str(info.value).split()[0]) <= TILE_BYTES + (1 << 20)
    assert not list(tmp_path.iterdir())


def test_ray_distances() -> None:
    """Test the sample distances: fine steps up to the fine range, then far steps."""
    distances = ray_distances(TEST_RADIUS)
    assert distances.dtype == np.float64
    assert fine_count() == 265
    assert distances[:3].tolist() == [50, 80, 110]
    assert distances[fine_count() - 1 : fine_count() + 2].tolist() == [7970, 8000, 8120]
    assert distances[-1] == 29_960
    assert len(distances) == fine_count() + 184
    assert ray_distances(TEST_RADIUS + 0.9).tolist() == distances.tolist()
    assert ray_distances(8120)[-1] == 8120


def _reference_angle(tile: np.ndarray, azimuth: float, distance: float) -> float:
    """Return the apparent angle of a sample computed sample by sample.

    Same formulas as the original command-line tool: great circle, bilinear
    interpolation, no height over a void, curvature with refraction.
    """
    latitude, longitude, bearing = map(
        math.radians, (SITE.latitude, SITE.longitude, azimuth)
    )
    angular = distance / EARTH_RADIUS_M
    target = math.asin(
        math.sin(latitude) * math.cos(angular)
        + math.cos(latitude) * math.sin(angular) * math.cos(bearing)
    )
    row = (KEY[0] + 1 - math.degrees(target)) * (TILE_SIZE - 1)
    col = (
        math.degrees(
            longitude
            + math.atan2(
                math.sin(bearing) * math.sin(angular) * math.cos(latitude),
                math.cos(angular) - math.sin(latitude) * math.sin(target),
            )
        )
        - KEY[1]
    ) * (TILE_SIZE - 1)
    row_index, col_index = int(row), int(col)
    corners = tile[row_index : row_index + 2, col_index : col_index + 2].astype(float)
    if (corners == TILE_VOID).any():
        return math.nan
    north = corners[0, 0] + (corners[0, 1] - corners[0, 0]) * (col - col_index)
    south = corners[1, 0] + (corners[1, 1] - corners[1, 0]) * (col - col_index)
    height = north + (south - north) * (row - row_index)
    drop = 502 + distance * distance * (1 - 0.13) / (2 * EARTH_RADIUS_M)
    return math.degrees(math.atan2(height - drop, distance))


def test_ray_grid(tile_path: Path) -> None:
    """Test the rays sampled over the synthetic tile against a scalar reference."""
    grid = ray_grid(SITE, {KEY: tile_path}, 0.2, TEST_RADIUS)
    assert grid.azimuths.shape == (1800,)
    assert grid.azimuths[[0, 1, -1]].tolist() == pytest.approx([0, 0.2, 359.8])
    assert grid.distances.tolist() == ray_distances(TEST_RADIUS).tolist()
    assert grid.heights.shape == grid.angles.shape == (1800, len(grid.distances))
    assert grid.heights.dtype == grid.angles.dtype == np.float32
    assert (grid.site_ground, grid.observer_altitude) == (500, 502)
    assert grid.voids == np.isnan(grid.heights).sum() > 0
    assert (np.isnan(grid.angles) == np.isnan(grid.heights)).all()
    # The void patch lies about 5 km toward azimuth 127.
    assert np.isnan(grid.heights[634, 165])
    tile = np.frombuffer(synthetic_tile(KEY), dtype=">i2").reshape(TILE_SIZE, -1)
    for ray in [*range(0, 1800, 37), 634]:
        for index in range(0, len(grid.distances), 7):
            assert grid.angles[ray, index] == pytest.approx(
                _reference_angle(tile, ray * 0.2, grid.distances[index]),
                abs=1e-4,
                nan_ok=True,
            )


def test_ray_grid_extra_tile(tile_path: Path) -> None:
    """Test that a listed tile no ray reaches changes nothing."""
    grid = ray_grid(SITE, {(44, 6): tile_path, KEY: tile_path}, 1, TEST_RADIUS)
    assert np.array_equal(
        grid.angles,
        ray_grid(SITE, {KEY: tile_path}, 1, TEST_RADIUS).angles,
        equal_nan=True,
    )


@pytest.mark.parametrize(
    ("site", "tiles", "expected"),
    [
        pytest.param(SITE, True, 500, id="data"),
        pytest.param(VOID_SITE, True, None, id="void"),
        pytest.param(SITE, False, None, id="no_tile"),
    ],
)
def test_site_ground(
    tile_path: Path, site: Site, tiles: bool, expected: float | None
) -> None:
    """Test the ground altitude at a site, None over a void or outside the tiles."""
    assert site_ground(site, {KEY: tile_path} if tiles else {}) == expected


def test_ray_grid_without_data() -> None:
    """Test that unlisted tiles give voids over the fallback ground."""
    grid = ray_grid(SITE, {}, 1, TEST_RADIUS)
    assert np.isnan(grid.heights).all()
    assert np.isnan(grid.angles).all()
    assert grid.site_ground is None
    assert grid.observer_altitude == 502
    assert grid.voids == grid.heights.size == 360 * len(grid.distances)


@pytest.mark.parametrize(
    ("level", "floor"),
    [pytest.param(0, 0, id="coast"), pytest.param(-500, -498, id="basin")],
)
def test_ray_grid_sea_level(tmp_path: Path, level: int, floor: float) -> None:
    """Test that the seabed is raised to sea level, or to the ground of a lower site.

    West of the shore the land keeps its height; east of it every sample,
    seabed down to 3000 m deep, stands at the floor.
    """
    grid = ray_grid(
        SITE, {KEY: write_tile(tmp_path, KEY, coastal_tile(level))}, 1, TEST_RADIUS
    )
    assert grid.site_ground == level + 2
    assert np.nanmin(grid.heights) == floor
    assert (grid.heights[90, grid.distances > 400] == floor).all()
    assert (grid.heights[270] == level + 2).all()


def test_ray_grid_bad_tile(tmp_path: Path) -> None:
    """Test that a tile file of the wrong size is refused."""
    (path := tmp_path / "N45E006.hgt").write_bytes(bytes(1000))
    with pytest.raises(TerrainError, match="N45E006.hgt is not a 3601 x 3601 tile"):
        ray_grid(SITE, {KEY: path}, 1, TEST_RADIUS)


@pytest.mark.parametrize(
    ("angles", "visible"),
    [
        ([1, 2, 2, 1, 3, math.nan, 4], [1, 1, 0, 0, 1, 0, 1]),
        ([math.nan, -5, -6, -4, -4.5], [0, 1, 0, 1, 0]),
        ([math.nan, math.nan], [0, 0]),
        ([-1], [1]),
    ],
)
def test_visibility(angles: list[float], visible: list[int]) -> None:
    """Test that a sample is visible above every nearer one, voids never."""
    assert visibility(np.array([angles], dtype=np.float32)).tolist() == [
        [bool(flag) for flag in visible]
    ]
    assert visibility(np.array(angles)).tolist() == [bool(flag) for flag in visible]
