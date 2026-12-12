"""Tests of the diagnostics of the Ridgeline integration."""

from collections.abc import Generator
from itertools import count
import json
from unittest.mock import patch

from custom_components.ridgeline.const import DOMAIN
from custom_components.ridgeline.terrain import TerrainError
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry
from pytest_homeassistant.typing import ClientSessionGenerator
from syrupy.assertion import SnapshotAssertion

from homeassistant.const import (
    CONF_LATITUDE,
    CONF_LONGITUDE,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
)
from homeassistant.core import HomeAssistant

from .conftest import ENTRY_DATA, SOURCE_STATES


@pytest.fixture(name="platforms")
def platforms_fixture() -> list[Platform]:
    """Set up no platform: the diagnostics only read the coordinator."""
    return []


@pytest.fixture(autouse=True)
def relief_clock() -> Generator[None]:
    """Make the duration of the relief computation 125 ms."""
    with patch(
        "custom_components.ridgeline.relief.perf_counter", side_effect=count(0, 0.125)
    ):
        yield


async def test_diagnostics(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    init_integration: MockConfigEntry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the diagnostics of an entry with its relief and its sky."""
    assert (
        await get_diagnostics_for_config_entry(hass, hass_client, init_integration)
        == snapshot
    )


async def test_diagnostics_without_relief(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    mock_config_entry: MockConfigEntry,
    mock_tiles: None,
    source_states: None,
) -> None:
    """Test the diagnostics of an entry whose relief could not be computed."""
    mock_config_entry.add_to_hass(hass)
    with (
        patch("custom_components.ridgeline._PLATFORMS", []),
        patch(
            "custom_components.ridgeline.coordinator.compute_relief",
            side_effect=TerrainError("unusable tile"),
        ),
    ):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
    diagnostics = await get_diagnostics_for_config_entry(
        hass, hass_client, mock_config_entry
    )
    assert diagnostics["relief"] is None
    assert diagnostics["sky"] == {
        "sun": [135.0, 35.0],
        "moon": [220.0, 20.0],
        "moon_tilt": -30.0,
        "sun_ridge_elevation": None,
        "moon_ridge_elevation": None,
        "sun_visible": None,
        "moon_visible": None,
        "sun_crossings": None,
        "moon_crossings": None,
    }


async def test_diagnostics_source_status(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    init_integration: MockConfigEntry,
) -> None:
    """Test that the diagnostics describe each source state without its value."""
    hass.states.async_set("sensor.sun_azimuth", STATE_UNAVAILABLE)
    hass.states.async_set("sensor.sun_elevation", "high")
    hass.states.async_set("sensor.moon_azimuth", STATE_UNKNOWN)
    hass.states.async_remove("sensor.moon_tilt")
    diagnostics = await get_diagnostics_for_config_entry(
        hass, hass_client, init_integration
    )
    assert diagnostics["sources"] == {
        "sun_azimuth_entity": "unavailable",
        "sun_elevation_entity": "not_numeric",
        "moon_azimuth_entity": "unknown",
        "moon_elevation_entity": "numeric",
        "moon_tilt_entity": "missing",
    }


@pytest.mark.usefixtures("mock_tiles")
async def test_diagnostics_rounding(
    hass: HomeAssistant, hass_client: ClientSessionGenerator
) -> None:
    """Test that precise locations and sky positions never reach the diagnostics.

    The location is rounded to 0.1 degree, the angles of the sky too.
    """
    for entity_id, precise in zip(
        SOURCE_STATES,
        ("135.123", "35.678", "220.456", "20.987", "-30.26"),
        strict=True,
    ):
        hass.states.async_set(entity_id, precise)
    (
        entry := MockConfigEntry(
            domain=DOMAIN,
            title="Ridgeline",
            data={**ENTRY_DATA, CONF_LATITUDE: 45.5123456, CONF_LONGITUDE: 6.5432109},
        )
    ).add_to_hass(hass)
    with patch("custom_components.ridgeline._PLATFORMS", []):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, entry)

    data, sky = diagnostics["entry"]["data"], diagnostics["sky"]
    assert (data[CONF_LATITUDE], data[CONF_LONGITUDE]) == (45.5, 6.5)
    assert (sky["sun"], sky["moon"], sky["moon_tilt"]) == (
        [135.1, 35.7],
        [220.5, 21.0],
        -30.3,
    )
    for angle in (sky["sun_ridge_elevation"], sky["moon_ridge_elevation"]):
        assert round(angle, 1) == angle
    assert diagnostics["relief"]["observer_altitude"] % 100 == 0
    serialized = json.dumps(diagnostics)
    assert not [
        precise
        for precise in (
            "45.512",
            "6.543",
            "135.12",
            "35.67",
            "220.45",
            "20.98",
            "30.26",
        )
        if precise in serialized
    ]
