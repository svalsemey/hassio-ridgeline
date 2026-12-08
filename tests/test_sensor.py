"""Tests of the Ridgeline sensors."""

from unittest.mock import patch

from custom_components.ridgeline.const import DOMAIN
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from syrupy.assertion import SnapshotAssertion

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .conftest import SUN_ONLY_DATA, async_set_sources

RIDGE_RISE = "sensor.ridgeline_ridge_rise"
RIDGE_SET = "sensor.ridgeline_ridge_set"
SUN_RIDGE = "sensor.ridgeline_ridge_elevation_toward_the_sun"
MOON_RIDGE = "sensor.ridgeline_ridge_elevation_toward_the_moon"


@pytest.fixture(name="platforms")
def platforms_fixture() -> list[Platform]:
    """Set up the sensor platform only."""
    return [Platform.SENSOR]


@pytest.mark.usefixtures("init_integration")
async def test_entities(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test the sensor entities and their states."""
    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@pytest.mark.usefixtures("init_integration")
async def test_values_follow_sources(
    hass: HomeAssistant,
    frozen_time: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test that the sensors follow the relief, the course and the sources."""
    assert (relief := mock_config_entry.runtime_data.relief) is not None
    assert (course := mock_config_entry.runtime_data.data.course) is not None
    assert (rise := course.ridge_rise) is not None
    assert (sunset := course.ridge_set) is not None
    assert dt_util.parse_datetime(hass.states.get(RIDGE_RISE).state) == rise.moment
    assert dt_util.parse_datetime(hass.states.get(RIDGE_SET).state) == sunset.moment
    assert rise.moment < sunset.moment
    assert {
        entity_id: float(hass.states.get(entity_id).state)
        for entity_id in (SUN_RIDGE, MOON_RIDGE)
    } == {
        SUN_RIDGE: round(relief.horizon(135.0), 2),
        MOON_RIDGE: round(relief.horizon(220.0), 2),
    }

    await async_set_sources(
        hass,
        frozen_time,
        {"sensor.sun_azimuth": "250.0", "sensor.moon_elevation": STATE_UNAVAILABLE},
    )

    assert float(hass.states.get(SUN_RIDGE).state) == round(relief.horizon(250.0), 2)
    assert hass.states.get(MOON_RIDGE).state == STATE_UNKNOWN


@pytest.mark.usefixtures("mock_tiles", "source_states")
async def test_entry_without_moon(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> None:
    """Test that an entry without moon sources creates no moon sensor."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Ridgeline",
        data=SUN_ONLY_DATA,
    )
    entry.add_to_hass(hass)
    with patch("custom_components.ridgeline._PLATFORMS", [Platform.SENSOR]):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)

    assert {
        registry_entry.entity_id
        for registry_entry in er.async_entries_for_config_entry(
            entity_registry, entry.entry_id
        )
    } == {RIDGE_RISE, RIDGE_SET, SUN_RIDGE}


async def test_moon_sources_removed(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    init_integration: MockConfigEntry,
) -> None:
    """Test that the moon sensor leaves the registry with the moon sources."""
    assert entity_registry.async_get(MOON_RIDGE) is not None

    hass.config_entries.async_update_entry(init_integration, data=SUN_ONLY_DATA)
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert {
        registry_entry.entity_id
        for registry_entry in er.async_entries_for_config_entry(
            entity_registry, init_integration.entry_id
        )
    } == {RIDGE_RISE, RIDGE_SET, SUN_RIDGE}
    assert hass.states.get(MOON_RIDGE) is None
