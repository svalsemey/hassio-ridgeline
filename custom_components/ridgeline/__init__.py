"""The Ridgeline integration.

Setting up an entry loads the relief stored for its site and frame. Without
one, the elevation tiles around the site are brought into the cache (the
setup is retried later when a download fails or takes a while) and the
relief is computed in a background task, the entities staying unavailable
meanwhile. The coordinator then places the sun and the moon against the
relief whenever their source entities change.

The tile cache only keeps the tiles of the configured sites: each setup, and
each removal, deletes the others, such as those of a previous site after a
reconfiguration; the cache goes with the last entry.

Entries of minor version 1 had one line colour for the relief, the sun
course and the ridge labels; their migration gives each of them that colour.
"""

from collections.abc import Iterable
from typing import Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import COLOR_OPTIONS, DOMAIN, ColorChoice
from .coordinator import (
    RidgelineConfigEntry,
    RidgelineCoordinator,
    entry_tiles,
    relief_store,
)
from .downloader import async_prune_tile_cache

_PLATFORMS: Final = [Platform.BINARY_SENSOR, Platform.IMAGE, Platform.SENSOR]
# Option of minor version 1: the custom colour, [red, green, blue], of the
# relief, the sun course and the ridge labels, absent for the palette.
_LINE_COLOR: Final = "line_color"


async def _async_prune_tiles(
    hass: HomeAssistant, entries: Iterable[ConfigEntry]
) -> None:
    """Delete the cached tiles none of the entries needs."""
    await async_prune_tile_cache(
        hass, {key for entry in entries for key in entry_tiles(entry)}
    )


async def async_migrate_entry(hass: HomeAssistant, entry: RidgelineConfigEntry) -> None:
    """Migrate an entry of an earlier minor version.

    Minor version 2 replaces the line colour with a colour for each element,
    all three custom in that colour; without it, the defaults apply.
    """
    if entry.minor_version < 2:
        options = dict(entry.options)
        if (color := options.pop(_LINE_COLOR, None)) is not None:
            for key, custom, _ in COLOR_OPTIONS:
                options |= {key: ColorChoice.CUSTOM, custom: list(color)}
        hass.config_entries.async_update_entry(entry, options=options, minor_version=2)


async def async_setup_entry(hass: HomeAssistant, entry: RidgelineConfigEntry) -> None:
    """Set up Ridgeline from a config entry."""
    coordinator = RidgelineCoordinator(hass, entry)
    if not await coordinator.async_load_relief():
        await coordinator.async_ensure_tiles()
        entry.async_create_background_task(
            hass,
            coordinator.async_compute_relief(),
            f"{DOMAIN}_relief_{entry.entry_id}",
        )
    await _async_prune_tiles(hass, hass.config_entries.async_entries(DOMAIN))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, _PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: RidgelineConfigEntry) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, _PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: RidgelineConfigEntry) -> None:
    """Delete the stored relief of a removed entry and the tiles no entry needs."""
    await relief_store(hass, entry).async_remove()
    # The removed entry is no longer listed: the cache goes with the last one.
    await _async_prune_tiles(hass, hass.config_entries.async_entries(DOMAIN))
