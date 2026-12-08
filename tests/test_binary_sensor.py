"""Tests of the Ridgeline binary sensors."""

from unittest.mock import patch

from custom_components.ridgeline.const import DOMAIN
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from syrupy.assertion import SnapshotAssertion

from homeassistant.const import (
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .conftest import SUN_ONLY_DATA, async_set_sources

SUN_VISIBLE = "binary_sensor.ridgeline_sun_visible"
MOON_VISIBLE = "binary_sensor.ridgeline_moon_visible"


@pytest.fixture(name="platforms")
def platforms_fixture() -> list[Platform]:
    """Set up the binary sensor platform only."""
    return [Platform.BINARY_SENSOR]


@pytest.mark.usefixtures("init_integration")
async def test_entities(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test the binary sensor entities and their states."""
    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@pytest.mark.usefixtures("init_integration")
async def test_values_follow_sources(
    hass: HomeAssistant,
    frozen_time: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test that the visibility follows the sources against the relief."""
    assert (relief := mock_config_entry.runtime_data.relief) is not None
    assert hass.states.get(SUN_VISIBLE).state == STATE_ON
    assert hass.states.get(MOON_VISIBLE).state == STATE_ON

    # The upper limb of the sun hides just below the ridge toward its azimuth,
    # and the moon has no position without its elevation.
    await async_set_sources(
        hass,
        frozen_time,
        {
            "sensor.sun_elevation": str(relief.horizon(135.0) - 0.3),
            "sensor.moon_elevation": STATE_UNAVAILABLE,
        },
    )

    assert hass.states.get(SUN_VISIBLE).state == STATE_OFF
    assert hass.states.get(MOON_VISIBLE).state == STATE_UNKNOWN

    await async_set_sources(
        hass, frozen_time, {"sensor.sun_elevation": str(relief.horizon(135.0))}
    )

    assert hass.states.get(SUN_VISIBLE).state == STATE_ON


@pytest.mark.usefixtures("mock_tiles", "source_states")
async def test_entry_without_moon(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> None:
    """Test that an entry without moon sources creates no moon binary sensor."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Ridgeline",
        data=SUN_ONLY_DATA,
    )
    entry.add_to_hass(hass)
    with patch("custom_components.ridgeline._PLATFORMS", [Platform.BINARY_SENSOR]):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)

    assert [
        registry_entry.entity_id
        for registry_entry in er.async_entries_for_config_entry(
            entity_registry, entry.entry_id
        )
    ] == [SUN_VISIBLE]


async def test_moon_sources_removed(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    init_integration: MockConfigEntry,
) -> None:
    """Test that the moon binary sensor leaves the registry with the moon sources."""
    assert entity_registry.async_get(MOON_VISIBLE) is not None

    hass.config_entries.async_update_entry(init_integration, data=SUN_ONLY_DATA)
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert [
        registry_entry.entity_id
        for registry_entry in er.async_entries_for_config_entry(
            entity_registry, init_integration.entry_id
        )
    ] == [SUN_VISIBLE]
    assert hass.states.get(MOON_VISIBLE) is None
