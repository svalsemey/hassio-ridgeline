"""Tests of the Ridgeline sensors."""

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from syrupy.assertion import SnapshotAssertion

from homeassistant.const import (
    CONF_LATITUDE,
    CONF_LONGITUDE,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_registry import RegistryEntryDisabler
from homeassistant.util import dt as dt_util

from .conftest import (
    ENTRY_DATA,
    SUN_ONLY_DATA,
    async_set_sources,
    async_setup_other_entry,
)
from .synthetic import SITE, VOID_SITE

RIDGE_RISE = "sensor.ridgeline_sun_ridge_rise"
RIDGE_SET = "sensor.ridgeline_sun_ridge_set"
MOON_RISE = "sensor.ridgeline_moon_ridge_rise"
MOON_SET = "sensor.ridgeline_moon_ridge_set"
SUN_RIDGE = "sensor.ridgeline_ridge_elevation_toward_the_sun"
MOON_RIDGE = "sensor.ridgeline_ridge_elevation_toward_the_moon"
GROUND = "sensor.ridgeline_ground_altitude"
OBSERVER = "sensor.ridgeline_observer_altitude"
# Position, masking and tilt sensors of the icons laid over the pictures, by
# body and field of its marker.
MARKERS = {
    ("sun", "x"): "sensor.ridgeline_sun_x_position_on_the_image",
    ("sun", "y"): "sensor.ridgeline_sun_y_position_on_the_image",
    ("sun", "masking"): "sensor.ridgeline_sun_masking",
    ("moon", "x"): "sensor.ridgeline_moon_x_position_on_the_image",
    ("moon", "y"): "sensor.ridgeline_moon_y_position_on_the_image",
    ("moon", "masking"): "sensor.ridgeline_moon_masking",
    ("moon", "tilt"): "sensor.ridgeline_moon_tilt",
}
SUN_MARKERS = {entity_id for (body, _), entity_id in MARKERS.items() if body == "sun"}


@pytest.fixture(name="platforms")
def platforms_fixture() -> list[Platform]:
    """Set up the sensor platform only."""
    return [Platform.SENSOR]


@pytest.mark.usefixtures("entity_registry_enabled_by_default", "init_integration")
async def test_entities(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test the sensor entities and their states."""
    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@pytest.mark.usefixtures("init_integration")
async def test_marker_sensors_disabled(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> None:
    """Test that the sensors placing icons over the pictures are disabled by default."""
    for entity_id in MARKERS.values():
        assert (registry_entry := entity_registry.async_get(entity_id)) is not None
        assert registry_entry.disabled_by is RegistryEntryDisabler.INTEGRATION
        assert hass.states.get(entity_id) is None


@pytest.mark.usefixtures("entity_registry_enabled_by_default", "init_integration")
async def test_marker_values(
    hass: HomeAssistant,
    frozen_time: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test that the marker sensors follow the places of the bodies on the pictures.

    The default frame spans the azimuths 60 to 300 and the elevations -6 to
    70; a body outside it has no place, but its masking remains.
    """
    sky = mock_config_entry.runtime_data.data
    assert {
        key: hass.states.get(entity_id).state for key, entity_id in MARKERS.items()
    } == {
        (body, field): str(getattr(getattr(sky, f"{body}_marker"), field))
        for body, field in MARKERS
    }
    assert (sky.sun_marker.x, sky.sun_marker.y) == (31.25, 46.05)

    await async_set_sources(hass, frozen_time, {"sensor.sun_azimuth": "30.0"})

    assert {
        entity_id: hass.states.get(entity_id).state for entity_id in SUN_MARKERS
    } == {
        MARKERS["sun", "x"]: STATE_UNKNOWN,
        MARKERS["sun", "y"]: STATE_UNKNOWN,
        MARKERS["sun", "masking"]: "0.0",
    }


@pytest.mark.usefixtures("init_integration")
async def test_values_follow_sources(
    hass: HomeAssistant,
    frozen_time: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test that the sensors follow the relief, the course and the sources."""
    assert (relief := mock_config_entry.runtime_data.relief) is not None
    assert float(hass.states.get(GROUND).state) == relief.site_ground == 500
    assert (
        float(hass.states.get(OBSERVER).state)
        == relief.observer_altitude
        == 500 + SITE.observer_height
    )
    assert (course := mock_config_entry.runtime_data.data.course) is not None
    assert (rise := course.ridge_rise) is not None
    assert (sunset := course.ridge_set) is not None
    assert (moon_course := mock_config_entry.runtime_data.data.moon_course) is not None
    assert (moonrise := moon_course.ridge_rise) is not None
    assert {
        entity_id: dt_util.parse_datetime(hass.states.get(entity_id).state)
        for entity_id in (RIDGE_RISE, RIDGE_SET, MOON_RISE)
    } == {
        RIDGE_RISE: rise.moment,
        RIDGE_SET: sunset.moment,
        MOON_RISE: moonrise.moment,
    }
    # The moon of the day only rises: it went behind the relief before
    # midnight.
    assert moon_course.ridge_set is None
    assert hass.states.get(MOON_SET).state == STATE_UNKNOWN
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
async def test_ground_altitude_without_data(hass: HomeAssistant) -> None:
    """Test that the ground altitude is unknown where the elevation data has a gap.

    The relief, and the observer altitude with it, stand on the elevation of
    Home Assistant instead.
    """
    entry = await async_setup_other_entry(
        hass,
        {
            **ENTRY_DATA,
            CONF_LATITUDE: VOID_SITE.latitude,
            CONF_LONGITUDE: VOID_SITE.longitude,
        },
        Platform.SENSOR,
    )

    assert hass.states.get(GROUND).state == STATE_UNKNOWN
    assert (relief := entry.runtime_data.relief) is not None
    assert (
        float(hass.states.get(OBSERVER).state)
        == relief.observer_altitude
        == SITE.fallback_ground + SITE.observer_height
    )


@pytest.mark.usefixtures("mock_tiles", "source_states")
async def test_entry_without_moon(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> None:
    """Test that an entry without moon sources creates no moon sensor."""
    entry = await async_setup_other_entry(hass, SUN_ONLY_DATA, Platform.SENSOR)

    assert {
        registry_entry.entity_id
        for registry_entry in er.async_entries_for_config_entry(
            entity_registry, entry.entry_id
        )
    } == {RIDGE_RISE, RIDGE_SET, SUN_RIDGE, GROUND, OBSERVER, *SUN_MARKERS}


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
    } == {RIDGE_RISE, RIDGE_SET, SUN_RIDGE, GROUND, OBSERVER, *SUN_MARKERS}
    assert hass.states.get(MOON_RIDGE) is None
