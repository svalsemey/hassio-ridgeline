"""Tests of the download of the elevation tiles."""

import asyncio
from http import HTTPStatus
from pathlib import Path
from typing import Any
from unittest.mock import patch

from aiohttp import ClientError
from custom_components.ridgeline.const import DOMAIN
from custom_components.ridgeline.downloader import (
    RidgelineDownloadError,
    async_ensure_tiles,
    async_prune_tile_cache,
    tile_cache_dir,
)
from custom_components.ridgeline.terrain import TileKey, tile_url
import pytest
from pytest_homeassistant.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from homeassistant.core import HomeAssistant

from .conftest import TILE_KEY
from .synthetic import synthetic_tile, write_tile

# Neighbours of the tile of the test site.
EAST_KEY: TileKey = (45, 7)
NORTH_KEY: TileKey = (46, 6)


def tile_path(hass: HomeAssistant, name: str) -> Path:
    """Return the path of a file of the tile cache."""
    return tile_cache_dir(hass) / name


async def test_download(hass: HomeAssistant, mock_tiles: AiohttpClientMocker) -> None:
    """Test that a missing tile is downloaded, inflated, then read from the cache."""
    path = tile_path(hass, "N45E006.hgt")
    assert await async_ensure_tiles(hass, [TILE_KEY]) == {TILE_KEY: path}
    assert path.read_bytes() == synthetic_tile(TILE_KEY)
    assert await async_ensure_tiles(hass, [TILE_KEY]) == {TILE_KEY: path}
    assert mock_tiles.call_count == 1
    assert [file.name for file in tile_cache_dir(hass).iterdir()] == ["N45E006.hgt"]


async def test_cache_dir(hass: HomeAssistant) -> None:
    """Test that the tiles are kept in the cache directory, out of the backups."""
    assert tile_cache_dir(hass) == Path(hass.config.config_dir, ".cache", DOMAIN)


@pytest.mark.parametrize("status", [HTTPStatus.FORBIDDEN, HTTPStatus.NOT_FOUND])
async def test_tile_refused(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    tile_payload: bytes,
    status: HTTPStatus,
) -> None:
    """Test that a tile the host refuses is an error, never a flat relief.

    The bucket holds every tile, so a 403 or a 404 comes from a moved bucket
    or a filtering proxy; nothing is cached, and the tile is requested again
    once the host serves it.
    """
    aioclient_mock.get(tile_url(TILE_KEY), status=status)
    aioclient_mock.get(tile_url(EAST_KEY), content=tile_payload)
    with pytest.raises(RidgelineDownloadError) as raised:
        await async_ensure_tiles(hass, [TILE_KEY, EAST_KEY])
    assert str(status.value) in raised.value.error
    # The download of the other tile goes on and stores it.
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [file.name for file in tile_cache_dir(hass).iterdir()] == ["N45E007.hgt"]
    aioclient_mock.clear_requests()
    aioclient_mock.get(tile_url(TILE_KEY), content=tile_payload)
    assert await async_ensure_tiles(hass, [TILE_KEY, EAST_KEY]) == {
        TILE_KEY: tile_path(hass, "N45E006.hgt"),
        EAST_KEY: tile_path(hass, "N45E007.hgt"),
    }
    assert aioclient_mock.call_count == 1


async def test_cached_tiles(
    hass: HomeAssistant, mock_tiles: AiohttpClientMocker
) -> None:
    """Test that only the tiles not stored yet are downloaded."""
    (cache := tile_cache_dir(hass)).mkdir(parents=True)
    stored = write_tile(cache, EAST_KEY)
    assert await async_ensure_tiles(hass, [TILE_KEY, EAST_KEY]) == {
        TILE_KEY: cache / "N45E006.hgt",
        EAST_KEY: stored,
    }
    assert [url for _, url, _, _ in mock_tiles.mock_calls] == [URL(tile_url(TILE_KEY))]


async def test_progress(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, tile_payload: bytes
) -> None:
    """Test that the share of the downloads done is reported as each tile is stored."""
    (cache := tile_cache_dir(hass)).mkdir(parents=True)
    write_tile(cache, EAST_KEY)
    for key in (TILE_KEY, NORTH_KEY):
        aioclient_mock.get(tile_url(key), content=tile_payload)
    reported: list[float] = []
    assert set(
        await async_ensure_tiles(hass, [TILE_KEY, EAST_KEY, NORTH_KEY], reported.append)
    ) == {TILE_KEY, EAST_KEY, NORTH_KEY}
    assert reported == [0.5, 1.0]


async def test_shared_download(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, tile_payload: bytes
) -> None:
    """Test that concurrent callers share one download that none of them cancels."""
    started, release = asyncio.Event(), asyncio.Event()

    async def respond(method: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        """Answer once the test releases the transfer."""
        started.set()
        await release.wait()
        return AiohttpClientMockResponse(method, url, response=tile_payload)

    aioclient_mock.get(tile_url(TILE_KEY), side_effect=respond)
    first, abandoned, second = (
        hass.async_create_task(async_ensure_tiles(hass, [TILE_KEY])) for _ in range(3)
    )
    await started.wait()
    abandoned.cancel()
    release.set()
    path = tile_path(hass, "N45E006.hgt")
    assert await asyncio.gather(first, second) == [{TILE_KEY: path}] * 2
    assert abandoned.cancelled()
    assert aioclient_mock.call_count == 1
    assert path.stat().st_size == len(synthetic_tile(TILE_KEY))


async def test_size_cap(
    hass: HomeAssistant, mock_tiles: AiohttpClientMocker, tile_payload: bytes
) -> None:
    """Test that a payload larger than a raw tile is rejected while it streams."""
    with (
        patch(
            "custom_components.ridgeline.downloader.TILE_BYTES", len(tile_payload) - 1
        ),
        pytest.raises(RidgelineDownloadError) as error,
    ):
        await async_ensure_tiles(hass, [TILE_KEY])
    assert error.value.translation_key == "tiles_download_failed"
    assert error.value.translation_placeholders == {
        "error": "download larger than a raw tile"
    }
    assert not any(tile_cache_dir(hass).iterdir())


@pytest.mark.parametrize(
    ("response", "error"),
    [
        pytest.param({"exc": ClientError("unreachable")}, "unreachable", id="network"),
        pytest.param({"exc": TimeoutError()}, "TimeoutError", id="timeout"),
        pytest.param(
            {"status": HTTPStatus.INTERNAL_SERVER_ERROR},
            "500, message='', url='http://example.com'",
            id="server",
        ),
        pytest.param(
            {"content": b"not a gzip stream"},
            "invalid gzip payload: Error -3 while decompressing data: incorrect header check",
            id="payload",
        ),
    ],
)
async def test_download_error(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    tile_payload: bytes,
    response: dict[str, Any],
    error: str,
) -> None:
    """Test that a failed download raises a translated error, and is retried later."""
    aioclient_mock.get(tile_url(TILE_KEY), **response)
    with pytest.raises(RidgelineDownloadError) as raised:
        await async_ensure_tiles(hass, [TILE_KEY])
    assert raised.value.translation_domain == DOMAIN
    assert raised.value.translation_placeholders == {"error": error}
    assert not any(tile_cache_dir(hass).iterdir())
    aioclient_mock.clear_requests()
    aioclient_mock.get(tile_url(TILE_KEY), content=tile_payload)
    assert await async_ensure_tiles(hass, [TILE_KEY]) == {
        TILE_KEY: tile_path(hass, "N45E006.hgt")
    }


async def test_cache_unwritable(hass: HomeAssistant) -> None:
    """Test that a cache directory that cannot be created raises a download error."""
    (cache := tile_cache_dir(hass)).parent.mkdir(parents=True)
    cache.touch()
    with pytest.raises(RidgelineDownloadError) as raised:
        await async_ensure_tiles(hass, [TILE_KEY])
    assert isinstance(raised.value.__cause__, FileExistsError)


async def test_prune_tile_cache(hass: HomeAssistant) -> None:
    """Test that the tiles not kept are deleted, the whole cache without any kept.

    A tile being written, under a temporary name, is left alone; a missing
    cache is ignored.
    """
    (cache := tile_cache_dir(hass)).mkdir(parents=True)
    for key in (TILE_KEY, EAST_KEY, NORTH_KEY):
        write_tile(cache, key, b"")
    (cache / ".N44E006.hgt.x1y2.part").touch()
    await async_prune_tile_cache(hass, {TILE_KEY})
    assert sorted(file.name for file in cache.iterdir()) == [
        ".N44E006.hgt.x1y2.part",
        "N45E006.hgt",
    ]
    await async_prune_tile_cache(hass, set())
    assert not cache.exists()
    await async_prune_tile_cache(hass, {TILE_KEY})
    await async_prune_tile_cache(hass, set())
    assert not cache.exists()
