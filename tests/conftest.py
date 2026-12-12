"""Fixtures for the Ridgeline tests."""

from collections.abc import AsyncGenerator, Generator, Mapping
from datetime import timedelta
from typing import Any, Final
from unittest.mock import AsyncMock, patch

from custom_components.ridgeline import _PLATFORMS as _INTEGRATION_PLATFORMS
from custom_components.ridgeline.const import (
    CONF_OBSERVER_HEIGHT,
    DOMAIN,
    RENDER_COOLDOWN_S,
    SOURCE_ENTITY_KEYS,
)
from custom_components.ridgeline.terrain import TileKey, tile_url
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    DEGREE,
    Platform,
)
from homeassistant.core import HomeAssistant

from .synthetic import SITE, TEST_RADIUS, synthetic_tile_gz

ENTRY_ID: Final = "01JZRIDGELINE0000000000001"
# The only tile touched by the rays of TEST_RADIUS around the test site.
TILE_KEY: Final[TileKey] = (45, 6)
# Source entities of the test entry and the states set by source_states.
SOURCE_STATES: Final = {
    "sensor.sun_azimuth": 135.0,
    "sensor.sun_elevation": 35.0,
    "sensor.moon_azimuth": 220.0,
    "sensor.moon_elevation": 20.0,
    "sensor.moon_tilt": -30.0,
}
ENTRY_DATA: Final = {
    CONF_LATITUDE: SITE.latitude,
    CONF_LONGITUDE: SITE.longitude,
    CONF_OBSERVER_HEIGHT: SITE.observer_height,
    **dict(zip(SOURCE_ENTITY_KEYS, SOURCE_STATES, strict=True)),
}
# Entry data with the sun sources only, the moon ones coming last.
SUN_ONLY_DATA: Final = {
    key: value for key, value in ENTRY_DATA.items() if key not in SOURCE_ENTITY_KEYS[2:]
}


async def async_wait_cooldown(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Let the cooldown of the refresh debouncer elapse, running the pending refresh."""
    freezer.tick(timedelta(seconds=RENDER_COOLDOWN_S))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def async_set_sources(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, states: Mapping[str, str]
) -> None:
    """Set source states, then let the debounced refresh run."""
    for entity_id, state in states.items():
        hass.states.async_set(entity_id, state)
    await hass.async_block_till_done()
    await async_wait_cooldown(hass, freezer)


async def async_setup_other_entry(
    hass: HomeAssistant, data: Mapping[str, Any], platform: Platform
) -> MockConfigEntry:
    """Set up an entry with other data than the test entry, on one platform."""
    entry = MockConfigEntry(domain=DOMAIN, title="Ridgeline", data=data)
    entry.add_to_hass(hass)
    with patch("custom_components.ridgeline._PLATFORMS", [platform]):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
    return entry


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir: str) -> str:
    """Give every test its own configuration directory, hence its own tile cache."""
    return hass_tmp_config_dir


@pytest.fixture(name="tile_payload", scope="session")
def tile_payload_fixture() -> bytes:
    """Return the compressed synthetic tile of the test site."""
    return synthetic_tile_gz(TILE_KEY)


@pytest.fixture(name="mock_tiles")
def mock_tiles_fixture(
    aioclient_mock: AiohttpClientMocker, tile_payload: bytes
) -> AiohttpClientMocker:
    """Serve the synthetic tile of the test site at its skadi URL."""
    aioclient_mock.get(tile_url(TILE_KEY), content=tile_payload)
    return aioclient_mock


@pytest.fixture(name="hass_site", autouse=True)
async def hass_site_fixture(hass: HomeAssistant) -> None:
    """Place the Home Assistant instance at the neutral test site."""
    hass.config.latitude, hass.config.longitude = SITE.latitude, SITE.longitude
    hass.config.elevation = int(SITE.fallback_ground)
    await hass.config.async_set_time_zone("Europe/Paris")


@pytest.fixture(name="frozen_time", autouse=True)
def frozen_time_fixture(freezer: FrozenDateTimeFactory) -> FrozenDateTimeFactory:
    """Freeze the clock on a summer solstice morning."""
    freezer.move_to("2026-06-21 10:00:00+00:00")
    return freezer


@pytest.fixture(name="source_states")
async def source_states_fixture(hass: HomeAssistant) -> None:
    """Set the states of the source entities of the test entry."""
    for entity_id, value in SOURCE_STATES.items():
        hass.states.async_set(entity_id, str(value), {ATTR_UNIT_OF_MEASUREMENT: DEGREE})


@pytest.fixture(name="mock_config_entry")
def mock_config_entry_fixture() -> MockConfigEntry:
    """Return the config entry of the test site with all five sources."""
    return MockConfigEntry(
        domain=DOMAIN,
        entry_id=ENTRY_ID,
        title="Ridgeline",
        data=ENTRY_DATA,
        version=1,
        minor_version=2,
    )


@pytest.fixture(name="test_radius", autouse=True)
def test_radius_fixture() -> Generator[None]:
    """Shorten the rays so the test site involves a single tile."""
    with (
        patch("custom_components.ridgeline.coordinator.RADIUS_M", TEST_RADIUS),
        patch("custom_components.ridgeline.config_flow.RADIUS_M", TEST_RADIUS),
    ):
        yield


@pytest.fixture(name="platforms")
def platforms_fixture() -> list[Platform]:
    """Return the platforms set up by init_integration."""
    return _INTEGRATION_PLATFORMS


@pytest.fixture(name="init_integration")
async def init_integration_fixture(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_tiles: AiohttpClientMocker,
    source_states: None,
    platforms: list[Platform],
) -> AsyncGenerator[MockConfigEntry]:
    """Set up the test entry with the requested platforms and its relief computed."""
    mock_config_entry.add_to_hass(hass)
    with patch("custom_components.ridgeline._PLATFORMS", platforms):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        yield mock_config_entry


@pytest.fixture(name="mock_setup_entry")
def mock_setup_entry_fixture() -> Generator[AsyncMock]:
    """Prevent the config entry from being set up."""
    with patch(
        "custom_components.ridgeline.async_setup_entry", return_value=True
    ) as mock_setup:
        yield mock_setup
