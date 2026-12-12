"""Download of the SRTM tiles, the only network access of the integration.

The tiles live in the cache directory of Home Assistant, which backups leave
out, as "<name>.hgt" files holding the raw samples written by
terrain.store_tile; every entry shares them, and the tiles no entry needs
any more are pruned. The bucket holds every tile of the grid, the oceans
included with the depth of their seabed, so any failed request, a 404
included, is an error: a moved bucket or a filtering proxy never passes for
a flat relief.

Concurrent callers (config flow, entry setups) share one download per tile:
the task lives in hass.data and each caller awaits it through asyncio.shield,
so an abandoned config flow never cancels a download another caller waits
for. At most _PARALLEL_DOWNLOADS tiles are transferred and inflated at once,
and a payload larger than a raw tile is rejected while it streams.
"""

import asyncio
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, field
from functools import partial
from itertools import count
import logging
from pathlib import Path
import shutil
from typing import Final

from aiohttp import ClientError, ClientTimeout

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .terrain import TILE_BYTES, TerrainError, TileKey, store_tile, tile_name, tile_url

_LOGGER = logging.getLogger(__name__)

# No overall limit: a tile of tens of megabytes may take minutes on a slow
# link, while a stalled connection still fails within a minute.
_TIMEOUT: Final = ClientTimeout(total=None, connect=30, sock_read=60)
_CHUNK_BYTES: Final = 1 << 20
# Tiles transferred at once, whatever the number of callers, to stay gentle
# with the public bucket and the local link, and to bound the memory of the
# payloads being inflated.
_PARALLEL_DOWNLOADS: Final = 2
_TILE_SUFFIX: Final = ".hgt"


@dataclass(slots=True)
class _Downloads:
    """Tile downloads in flight, shared by every caller."""

    tasks: dict[TileKey, asyncio.Task[Path]] = field(default_factory=dict)
    slots: asyncio.Semaphore = field(
        default_factory=partial(asyncio.Semaphore, _PARALLEL_DOWNLOADS)
    )


_DOWNLOADS: Final[HassKey[_Downloads]] = HassKey(f"{DOMAIN}_downloads")


class RidgelineDownloadError(HomeAssistantError):
    """Raised when an elevation tile cannot be downloaded or stored.

    error describes the cause alone, to be quoted by other messages.
    """

    def __init__(self, error: str) -> None:
        """Initialize the error with the description of its cause."""
        super().__init__(
            translation_domain=DOMAIN,
            translation_key="tiles_download_failed",
            translation_placeholders={"error": error},
        )
        self.error = error


def error_cause(err: Exception) -> str:
    """Return the cause of an error, to be quoted by a message.

    A download error gives its cause alone, without its own message.
    """
    return err.error if isinstance(err, RidgelineDownloadError) else str(err)


def tile_cache_dir(hass: HomeAssistant) -> Path:
    """Return the directory of the tile cache."""
    return Path(hass.config.cache_path(DOMAIN))


def _tile_path(cache: Path, key: TileKey) -> Path:
    """Return the path of a tile in the cache."""
    return cache / f"{tile_name(key)}{_TILE_SUFFIX}"


def _stored_tiles(cache: Path, keys: Iterable[TileKey]) -> dict[TileKey, Path]:
    """Return the tiles already stored, creating the cache.

    Runs in the executor.
    """
    cache.mkdir(parents=True, exist_ok=True)
    return {key: path for key in keys if (path := _tile_path(cache, key)).is_file()}


async def _async_download(
    hass: HomeAssistant, downloads: _Downloads, path: Path, key: TileKey
) -> Path:
    """Download a tile into the cache and return its path.

    The task forgets itself when it ends, so a failed tile is requested
    again by the next caller.
    """
    try:
        async with downloads.slots:
            async with async_get_clientsession(hass).get(
                tile_url(key), timeout=_TIMEOUT
            ) as response:
                response.raise_for_status()
                payload = bytearray()
                async for chunk in response.content.iter_chunked(_CHUNK_BYTES):
                    # A gzip tile is always smaller than the raw samples it
                    # holds.
                    if len(payload) + len(chunk) > TILE_BYTES:
                        raise TerrainError("download larger than a raw tile")
                    payload += chunk
            await hass.async_add_executor_job(store_tile, payload, path)
        return path
    finally:
        downloads.tasks.pop(key, None)


def _shared_download(
    hass: HomeAssistant, downloads: _Downloads, cache: Path, key: TileKey
) -> asyncio.Future[Path]:
    """Return the shielded download of a tile, joining the one in flight."""
    if (task := downloads.tasks.get(key)) is None:
        # The task is registered before it runs, so it always finds itself
        # in the table when it ends.
        task = downloads.tasks[key] = hass.async_create_background_task(
            _async_download(hass, downloads, _tile_path(cache, key), key),
            f"{DOMAIN}_tile_download",
            eager_start=False,
        )
    return asyncio.shield(task)


async def async_ensure_tiles(
    hass: HomeAssistant,
    keys: Iterable[TileKey],
    progress: Callable[[float], None] | None = None,
) -> dict[TileKey, Path]:
    """Return the path of every tile, downloading the ones not in the cache.

    progress, when given, receives the share of the downloads done, from 0
    to 1, as each tile is stored. Raises RidgelineDownloadError when a tile
    cannot be downloaded or stored.
    """
    cache = tile_cache_dir(hass)
    downloads = hass.data.setdefault(_DOWNLOADS, _Downloads())
    try:
        tiles = await hass.async_add_executor_job(
            _stored_tiles, cache, keys := list(keys)
        )
        if missing := [key for key in keys if key not in tiles]:
            _LOGGER.info("Downloading %s elevation tiles", len(missing))
            futures = [_shared_download(hass, downloads, cache, key) for key in missing]
            if progress is not None:
                # Each download done reports once, in the order they end.
                done = count(1)
                for future in futures:
                    future.add_done_callback(
                        lambda _: progress(next(done) / len(futures))
                    )
            tiles |= zip(missing, await asyncio.gather(*futures), strict=True)
    except (ClientError, TimeoutError, OSError, TerrainError) as err:
        # A timeout comes without a message: its type describes it.
        raise RidgelineDownloadError(str(err) or type(err).__name__) from err
    return tiles


def _prune(cache: Path, keep: set[str]) -> None:
    """Delete the stored tiles whose name is not kept.

    Runs in the executor; files being written have another suffix.
    """
    for path in cache.glob(f"*{_TILE_SUFFIX}"):
        if path.stem not in keep:
            path.unlink(missing_ok=True)


async def async_prune_tile_cache(
    hass: HomeAssistant, keys: Collection[TileKey]
) -> None:
    """Delete the stored tiles other than keys, the whole cache without any key."""
    cache = tile_cache_dir(hass)
    await hass.async_add_executor_job(
        partial(_prune, cache, {tile_name(key) for key in keys})
        if keys
        else partial(shutil.rmtree, cache, ignore_errors=True)
    )
