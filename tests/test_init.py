"""Tests of the setup, unload and removal of the Ridgeline integration."""

import asyncio
from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock, patch

from aiohttp import ClientError
from custom_components.ridgeline.const import (
    CONF_AZIMUTH_MIN,
    CONF_COURSE_COLOR,
    CONF_COURSE_CUSTOM_COLOR,
    CONF_RELIEF_COLOR,
    CONF_RELIEF_CUSTOM_COLOR,
    CONF_RIDGE_TIMES_COLOR,
    CONF_RIDGE_TIMES_CUSTOM_COLOR,
    CONF_VISIBILITY_MARGIN,
    DOMAIN,
)
from custom_components.ridgeline.coordinator import _SETUP_DOWNLOAD_S
from custom_components.ridgeline.downloader import tile_cache_dir
from custom_components.ridgeline.models import Relief
from custom_components.ridgeline.relief import compute_relief
from custom_components.ridgeline.render import Style
from custom_components.ridgeline.terrain import TerrainError, tile_url
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_LATITUDE, STATE_ON, STATE_UNAVAILABLE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .conftest import ENTRY_DATA, ENTRY_ID, TILE_KEY

STORE_KEY = f"{DOMAIN}.{ENTRY_ID}"


@pytest.fixture(name="platforms")
def platforms_fixture() -> list[Platform]:
    """Set up the binary sensors only, enough to see the availability."""
    return [Platform.BINARY_SENSOR]


@pytest.fixture(name="compute_spy")
def compute_spy_fixture() -> Generator[MagicMock]:
    """Count the relief computations."""
    with patch(
        "custom_components.ridgeline.coordinator.compute_relief", wraps=compute_relief
    ) as spy:
        yield spy


async def test_setup_computes_relief(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    issue_registry: ir.IssueRegistry,
    mock_tiles: AiohttpClientMocker,
    init_integration: MockConfigEntry,
) -> None:
    """Test that a first setup downloads the tile, then computes and stores the relief."""
    assert init_integration.state is ConfigEntryState.LOADED
    assert (relief := init_integration.runtime_data.relief) is not None
    assert relief.tiles == 1
    assert Relief.from_dict(hass_storage[STORE_KEY]["data"]["relief"]) == relief
    assert mock_tiles.call_count == 1
    assert hass.states.get("binary_sensor.ridgeline_sun_visible").state == STATE_ON
    assert not issue_registry.issues


async def test_setup_with_stored_relief(
    hass: HomeAssistant,
    mock_tiles: AiohttpClientMocker,
    compute_spy: MagicMock,
    init_integration: MockConfigEntry,
) -> None:
    """Test that a reload with the same settings reuses the stored relief."""
    relief = init_integration.runtime_data.relief
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert init_integration.state is ConfigEntryState.LOADED
    assert init_integration.runtime_data.relief == relief
    assert compute_spy.call_count == 1
    assert mock_tiles.call_count == 1


@pytest.mark.parametrize(
    ("stored_key", "options"),
    [
        pytest.param("outdated", {}, id="version"),
        pytest.param(None, {CONF_AZIMUTH_MIN: 90}, id="frame"),
    ],
)
async def test_stored_relief_outdated(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    compute_spy: MagicMock,
    init_integration: MockConfigEntry,
    stored_key: str | None,
    options: dict[str, Any],
) -> None:
    """Test that a relief stored for other settings is computed again."""
    if stored_key is not None:
        hass_storage[STORE_KEY]["data"]["key"] = stored_key
    hass.config_entries.async_update_entry(init_integration, options=options)
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert compute_spy.call_count == 2
    assert hass_storage[STORE_KEY]["data"]["key"] != stored_key


async def test_prune_on_setup(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Test that a setup deletes the cached tiles no entry needs."""
    cache = tile_cache_dir(hass)
    (orphan := cache / "N44E006.hgt").write_bytes(b"")
    (partial := cache / ".N44E006.hgt.1.part").write_bytes(b"")
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not orphan.exists()
    assert partial.exists()
    assert (cache / "N45E006.hgt").is_file()


async def test_setup_while_downloading(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    tile_payload: bytes,
) -> None:
    """Test that a setup waiting too long for the tiles is retried.

    The download goes on in the background, so the retry finds the tile in
    the cache.
    """
    requested, served = asyncio.Event(), asyncio.Event()

    async def _async_serve(
        method: str, url: URL, data: Any
    ) -> AiohttpClientMockResponse:
        requested.set()
        await served.wait()
        return AiohttpClientMockResponse(method, url, response=tile_payload)

    aioclient_mock.get(tile_url(TILE_KEY), side_effect=_async_serve)
    mock_config_entry.add_to_hass(hass)
    setup = hass.async_create_task(
        hass.config_entries.async_setup(mock_config_entry.entry_id)
    )
    await requested.wait()
    freezer.tick(_SETUP_DOWNLOAD_S)
    async_fire_time_changed(hass)
    await setup
    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    assert mock_config_entry.error_reason_translation_key == "tiles_downloading"
    served.set()
    await hass.async_block_till_done(wait_background_tasks=True)
    await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert mock_config_entry.runtime_data.relief is not None
    assert aioclient_mock.call_count == 1


async def test_unload(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test that the entry unloads."""
    assert await hass.config_entries.async_unload(init_integration.entry_id)
    assert init_integration.state is ConfigEntryState.NOT_LOADED
    assert hass.states.get("binary_sensor.ridgeline_sun_visible").state == (
        STATE_UNAVAILABLE
    )


async def test_remove(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    init_integration: MockConfigEntry,
) -> None:
    """Test that a removal deletes the stored relief, and the tiles with the last entry."""
    (other := MockConfigEntry(domain=DOMAIN, data=ENTRY_DATA)).add_to_hass(hass)
    hass_storage[f"{DOMAIN}.{other.entry_id}"] = {"version": 1, "data": {}}
    cache = tile_cache_dir(hass)
    await hass.config_entries.async_remove(init_integration.entry_id)
    assert STORE_KEY not in hass_storage
    assert (cache / "N45E006.hgt").is_file()
    await hass.config_entries.async_remove(other.entry_id)
    assert f"{DOMAIN}.{other.entry_id}" not in hass_storage
    assert not cache.exists()


@pytest.mark.parametrize(
    ("data", "error"),
    [
        pytest.param({}, "unreachable", id="network"),
        pytest.param(
            {CONF_LATITUDE: 89.5},
            "67 tiles needed around the site, at most 16 allowed",
            id="polar",
        ),
    ],
)
async def test_tiles_unavailable(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_config_entry: MockConfigEntry,
    data: dict[str, Any],
    error: str,
) -> None:
    """Test that the setup is retried when the tiles cannot be obtained."""
    aioclient_mock.get(tile_url(TILE_KEY), exc=ClientError("unreachable"))
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry, data={**ENTRY_DATA, **data}
    )
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    assert mock_config_entry.error_reason_translation_key == "tiles_unavailable"
    assert mock_config_entry.error_reason_translation_placeholders == {"error": error}


async def test_relief_failed(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    issue_registry: ir.IssueRegistry,
    caplog: pytest.LogCaptureFixture,
    init_integration: MockConfigEntry,
) -> None:
    """Test that a failed relief computation is reported, and cleared by a success."""
    del hass_storage[STORE_KEY]
    with patch(
        "custom_components.ridgeline.coordinator.compute_relief",
        side_effect=TerrainError("unusable tile"),
    ):
        await hass.config_entries.async_reload(init_integration.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
    coordinator = init_integration.runtime_data
    assert init_integration.state is ConfigEntryState.LOADED
    assert coordinator.relief is None
    assert coordinator.data.course is None
    assert coordinator.data.sun_ridge_elevation is None
    assert coordinator.data.sun_visible is None
    assert STORE_KEY not in hass_storage
    assert hass.states.get("binary_sensor.ridgeline_sun_visible").state == (
        STATE_UNAVAILABLE
    )
    assert "The relief of Ridgeline cannot be computed: unusable tile" in caplog.text
    issue = issue_registry.async_get_issue(DOMAIN, f"relief_failed_{ENTRY_ID}")
    assert issue is not None
    assert issue.translation_placeholders == {
        "title": "Ridgeline",
        "error": "unusable tile",
    }
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert init_integration.runtime_data.relief is not None
    assert not issue_registry.issues


async def test_relief_failed_cleared_by_stored_relief(
    hass: HomeAssistant,
    issue_registry: ir.IssueRegistry,
    compute_spy: MagicMock,
    init_integration: MockConfigEntry,
) -> None:
    """Test that the issue of a failed computation goes with the frame that caused it.

    Back to the previous frame, the stored relief is loaded without any
    computation.
    """
    compute_spy.side_effect = TerrainError("unusable tile")
    hass.config_entries.async_update_entry(
        init_integration, options={CONF_AZIMUTH_MIN: 90}
    )
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert issue_registry.async_get_issue(DOMAIN, f"relief_failed_{ENTRY_ID}")
    hass.config_entries.async_update_entry(init_integration, options={})
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert init_integration.runtime_data.relief is not None
    assert compute_spy.call_count == 2
    assert not issue_registry.issues


@pytest.mark.parametrize(
    ("minor_version", "options", "migrated", "style"),
    [
        pytest.param(
            1,
            {CONF_VISIBILITY_MARGIN: 1.5, "line_color": [40, 80, 120]},
            {
                CONF_VISIBILITY_MARGIN: 1.5,
                CONF_RELIEF_COLOR: "custom",
                CONF_RELIEF_CUSTOM_COLOR: [40, 80, 120],
                CONF_COURSE_COLOR: "custom",
                CONF_COURSE_CUSTOM_COLOR: [40, 80, 120],
                CONF_RIDGE_TIMES_COLOR: "custom",
                CONF_RIDGE_TIMES_CUSTOM_COLOR: [40, 80, 120],
            },
            Style(
                relief_color=(40, 80, 120),
                course_color=(40, 80, 120),
                ridge_times_color=(40, 80, 120),
            ),
            id="line_color",
        ),
        pytest.param(
            1,
            {CONF_VISIBILITY_MARGIN: 1.5},
            {CONF_VISIBILITY_MARGIN: 1.5},
            Style(),
            id="palette",
        ),
        pytest.param(
            3,
            {CONF_VISIBILITY_MARGIN: 1.5, "line_color": [40, 80, 120]},
            {CONF_VISIBILITY_MARGIN: 1.5, "line_color": [40, 80, 120]},
            Style(),
            id="newer_minor_version",
        ),
    ],
)
@pytest.mark.usefixtures("mock_tiles", "source_states")
async def test_migrate_entry(
    hass: HomeAssistant,
    minor_version: int,
    options: dict[str, Any],
    migrated: dict[str, Any],
    style: Style,
) -> None:
    """Test that the line colour of minor version 1 colours every element.

    An entry of a later minor version, left by a downgrade, is kept as it is.
    """
    entry = MockConfigEntry(
        domain=DOMAIN,
        entry_id=ENTRY_ID,
        title="Ridgeline",
        data=ENTRY_DATA,
        options=options,
        version=1,
        minor_version=minor_version,
    )
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.minor_version == max(minor_version, 2)
    assert entry.options == migrated
    assert entry.runtime_data.style == style
