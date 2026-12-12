"""Tests of the coordinator of the Ridgeline integration."""

from datetime import date
from unittest.mock import patch

from custom_components.ridgeline.const import (
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_COLOR_SCHEME,
    CONF_ELEVATION_MAX,
    CONF_ELEVATION_MIN,
    CONF_RELIEF_COLOR,
    CONF_RELIEF_CUSTOM_COLOR,
    CONF_SHOW_COURSE,
    CONF_SUN_AZIMUTH_ENTITY,
    CONF_TIME_FORMAT,
    CONF_VISIBILITY_MARGIN,
    DOMAIN,
    SOURCE_ENTITY_KEYS,
    SUN_ENTITY_KEYS,
    ColorScheme,
)
from custom_components.ridgeline.coordinator import RidgelineCoordinator, RidgelineSky
from custom_components.ridgeline.ephemeris import (
    SUN_SEMI_DIAMETER_DEG,
    DayCourse,
    day_course,
)
from custom_components.ridgeline.models import Frame, Position
from custom_components.ridgeline.relief import compute_relief
from custom_components.ridgeline.render import Marker, Style
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, Platform
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util

from .conftest import (
    ENTRY_DATA,
    ENTRY_ID,
    SOURCE_STATES,
    SUN_ONLY_DATA,
    async_set_sources,
    async_wait_cooldown,
)

ISSUE_ID = f"source_missing_{ENTRY_ID}"


@pytest.fixture(name="platforms")
def platforms_fixture() -> list[Platform]:
    """Set up no platform: the coordinator is tested on its own."""
    return []


@pytest.fixture(name="coordinator")
def coordinator_fixture(init_integration: MockConfigEntry) -> RidgelineCoordinator:
    """Return the coordinator of the set up test entry."""
    return init_integration.runtime_data


async def test_sky(coordinator: RidgelineCoordinator) -> None:
    """Test the sky built from the sources and the relief of the test site."""
    sky, relief = coordinator.data, coordinator.relief
    assert relief is not None
    assert sky.course is not None
    assert sky.course.day == date(2026, 6, 21)
    assert (rise := sky.course.ridge_rise) is not None
    assert (set_ := sky.course.ridge_set) is not None
    assert sky.moon_course is not None
    assert sky.moon_course.day == date(2026, 6, 21)
    # The moon of the day only rises: it went behind the relief before
    # midnight.
    assert (moon_rise := sky.moon_course.ridge_rise) is not None
    assert sky.moon_course.ridge_set is None
    assert sky == RidgelineSky(
        sun=(135.0, 35.0),
        moon=(220.0, 20.0),
        moon_tilt=-30.0,
        course=sky.course,
        moon_course=sky.moon_course,
        zone=dt_util.get_default_time_zone(),
        sun_ridge_elevation=round(relief.horizon(135.0), 2),
        moon_ridge_elevation=round(relief.horizon(220.0), 2),
        sun_visible=True,
        moon_visible=True,
        sun_marker=Marker(x=31.25, y=46.05, masking=0.0),
        moon_marker=Marker(x=66.67, y=65.79, masking=0.0, tilt=-28.5),
    )
    assert (sky.ridge_rise, sky.ridge_set) == (rise.moment, set_.moment)
    assert rise.moment < set_.moment
    assert (sky.moon_ridge_rise, sky.moon_ridge_set) == (moon_rise.moment, None)
    assert coordinator.has_moon
    assert coordinator.sources == dict(
        zip(SOURCE_ENTITY_KEYS, SOURCE_STATES, strict=True)
    )
    assert coordinator.frame == Frame()
    assert coordinator.style == Style()
    assert coordinator.margin == 0.0


@pytest.mark.parametrize(
    "course",
    [
        pytest.param(None, id="no_course"),
        pytest.param(
            DayCourse(day=date(2026, 6, 21), track=(), hours=(), crossings=()),
            id="no_crossing",
        ),
    ],
)
def test_sky_without_crossing(course: DayCourse | None) -> None:
    """Test that a sky without courses or crossings has no ridge rise or set."""
    sky = RidgelineSky(
        sun=None,
        moon=None,
        moon_tilt=None,
        course=course,
        moon_course=course,
        sun_ridge_elevation=None,
        moon_ridge_elevation=None,
        sun_visible=None,
        moon_visible=None,
        sun_marker=Marker(),
        moon_marker=Marker(),
    )
    assert (
        sky.ridge_rise,
        sky.ridge_set,
        sky.moon_ridge_rise,
        sky.moon_ridge_set,
    ) == (None, None, None, None)


async def test_hidden_bodies(
    hass: HomeAssistant,
    coordinator: RidgelineCoordinator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test that a body is hidden when its upper limb does not clear the ridge."""
    ridge = coordinator.data.sun_ridge_elevation
    assert ridge is not None
    await async_set_sources(
        hass,
        freezer,
        {"sensor.sun_elevation": str(ridge - 0.3), "sensor.moon_elevation": "-5.0"},
    )
    assert coordinator.data.sun_visible is False
    assert coordinator.data.moon_visible is False


async def test_visibility_against_exact_ridge(
    hass: HomeAssistant,
    coordinator: RidgelineCoordinator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test that the limb is compared with the exact ridge, as the images do.

    Between two rays the ridge is interpolated; with the upper limb between
    the rounded ridge and the exact one, the sun is hidden, and only the
    reported ridge elevation is rounded.
    """
    assert (relief := coordinator.relief) is not None
    azimuth, ridge = next(
        (azimuth, ridge)
        for azimuth in (step / 100 for step in range(36000))
        if round(ridge := relief.horizon(azimuth), 2) < ridge - 1e-4
    )
    await async_set_sources(
        hass,
        freezer,
        {
            "sensor.sun_azimuth": str(azimuth),
            "sensor.sun_elevation": str(ridge - 5e-5 - SUN_SEMI_DIAMETER_DEG),
        },
    )
    assert coordinator.data.sun_ridge_elevation == round(ridge, 2)
    assert coordinator.data.sun_visible is False


async def test_debounced_refresh(
    hass: HomeAssistant,
    coordinator: RidgelineCoordinator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test that the changes made during a cooldown are merged into one refresh.

    The new azimuth of a burst is never paired with the previous elevation,
    and a change following a refresh waits for the end of the next cooldown.
    """
    suns: list[Position | None] = []
    coordinator.async_add_listener(lambda: suns.append(coordinator.data.sun))
    hass.states.async_set("sensor.sun_azimuth", "136.0")
    hass.states.async_set("sensor.sun_elevation", "37.0")
    await hass.async_block_till_done()
    assert coordinator.data.sun == (135.0, 35.0)
    await async_wait_cooldown(hass, freezer)
    hass.states.async_set("sensor.sun_elevation", "38.0")
    await hass.async_block_till_done()
    assert coordinator.data.sun == (136.0, 37.0)
    await async_wait_cooldown(hass, freezer)
    assert suns == [(136.0, 37.0), (136.0, 38.0)]


async def _async_move_to(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, moment: str
) -> None:
    """Move the clock, then let the refresh it schedules and its cooldown elapse."""
    freezer.move_to(moment)
    async_fire_time_changed(hass)
    await async_wait_cooldown(hass, freezer)
    await async_wait_cooldown(hass, freezer)


async def test_course_after_midnight(
    hass: HomeAssistant,
    coordinator: RidgelineCoordinator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test that the course is computed once per local day, after midnight.

    The hourly refresh at midnight runs at the end of the cooldown, and the
    later ones of the day keep the course.
    """
    with patch(
        "custom_components.ridgeline.coordinator.day_course", wraps=day_course
    ) as spy:
        await _async_move_to(hass, freezer, "2026-06-21 23:00:00+02:00")
        await async_set_sources(hass, freezer, {"sensor.sun_elevation": "-20.0"})
        assert coordinator.data.sun == (135.0, -20.0)
        assert spy.call_count == 0
        freezer.move_to("2026-06-22 00:00:00+02:00")
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert spy.call_count == 0
        await async_wait_cooldown(hass, freezer)
        assert spy.call_count == 1
        await _async_move_to(hass, freezer, "2026-06-22 01:00:00+02:00")
    assert spy.call_count == 1
    assert (course := coordinator.data.course) is not None
    assert course.day == date(2026, 6, 22)
    assert course.hours[0][0].isoformat() == "2026-06-22T00:00:00+02:00"
    assert (moon_course := coordinator.data.moon_course) is not None
    assert moon_course.day == date(2026, 6, 22)


async def test_course_without_midnight(
    hass: HomeAssistant,
    coordinator: RidgelineCoordinator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test the course of a day whose midnight does not exist.

    In Santiago, daylight saving time starts at midnight: the day starts at
    01:00, when the hourly refresh brings its course.
    """
    await hass.config.async_set_time_zone("America/Santiago")
    await _async_move_to(hass, freezer, "2026-09-05 23:00:00-04:00")
    assert (course := coordinator.data.course) is not None
    assert course.day == date(2026, 9, 5)
    await _async_move_to(hass, freezer, "2026-09-06 01:00:00-03:00")
    assert (course := coordinator.data.course) is not None
    assert course.day == date(2026, 9, 6)
    assert course.hours[0][0].isoformat() == "2026-09-06T01:00:00-03:00"


@pytest.mark.parametrize("state", ["unknown", "unavailable", "", "east", "nan", "inf"])
async def test_non_numeric_source(
    hass: HomeAssistant,
    coordinator: RidgelineCoordinator,
    freezer: FrozenDateTimeFactory,
    state: str,
) -> None:
    """Test that a source without a finite number hides its body only."""
    await async_set_sources(hass, freezer, {"sensor.sun_azimuth": state})
    sky = coordinator.data
    assert (sky.sun, sky.sun_ridge_elevation, sky.sun_visible) == (None, None, None)
    assert sky.moon == (220.0, 20.0)
    assert sky.moon_visible is True


@pytest.mark.usefixtures("mock_tiles", "source_states")
async def test_without_moon(hass: HomeAssistant) -> None:
    """Test an entry whose sources are the sun pair only."""
    (
        entry := MockConfigEntry(
            domain=DOMAIN,
            title="Ridgeline",
            data=SUN_ONLY_DATA,
        )
    ).add_to_hass(hass)
    with patch("custom_components.ridgeline._PLATFORMS", []):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
    coordinator: RidgelineCoordinator = entry.runtime_data
    assert not coordinator.has_moon
    assert list(coordinator.sources) == list(SUN_ENTITY_KEYS)
    sky = coordinator.data
    assert (sky.sun, sky.sun_visible) == ((135.0, 35.0), True)
    assert (sky.moon, sky.moon_tilt, sky.moon_visible) == (None, None, None)


async def test_options(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test that the frame and the style come from the entry options."""
    hass.config_entries.async_update_entry(
        init_integration,
        options={
            CONF_AZIMUTH_MIN: 300.0,
            CONF_AZIMUTH_MAX: 60.0,
            CONF_ELEVATION_MIN: -10.0,
            CONF_ELEVATION_MAX: 40.0,
            CONF_COLOR_SCHEME: "dark",
            CONF_RELIEF_COLOR: "custom",
            CONF_RELIEF_CUSTOM_COLOR: [255, 128, 0],
            CONF_SHOW_COURSE: False,
            CONF_TIME_FORMAT: "12h",
            CONF_VISIBILITY_MARGIN: 1.5,
        },
    )
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    coordinator: RidgelineCoordinator = init_integration.runtime_data
    assert coordinator.frame == Frame(
        azimuth_min=300.0, azimuth_max=60.0, elevation_min=-10.0, elevation_max=40.0
    )
    assert coordinator.style == Style(
        color_scheme=ColorScheme.DARK,
        relief_color=(255, 128, 0),
        show_course=False,
        hour_24=False,
    )
    assert coordinator.margin == 1.5
    assert coordinator.site.fallback_ground == 500.0
    assert coordinator.relief is not None


async def test_visibility_margin(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test that the visibility margin raises the ridge the limbs must clear.

    The reported ridge elevations stay those of the relief.
    """
    hass.config_entries.async_update_entry(
        init_integration, options={CONF_VISIBILITY_MARGIN: 1.5}
    )
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    coordinator: RidgelineCoordinator = init_integration.runtime_data
    assert (relief := coordinator.relief) is not None
    ridge = relief.horizon(135.0)
    for elevation, visible in ((ridge + 1.0, False), (ridge + 1.3, True)):
        await async_set_sources(hass, freezer, {"sensor.sun_elevation": str(elevation)})
        assert coordinator.data.sun_visible is visible
        assert coordinator.data.sun_ridge_elevation == round(ridge, 2)


async def test_source_missing(
    hass: HomeAssistant,
    issue_registry: ir.IssueRegistry,
    coordinator: RidgelineCoordinator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test that the issue lists the missing sources until they exist again."""
    hass.states.async_remove("sensor.moon_tilt")
    await async_wait_cooldown(hass, freezer)
    issue = issue_registry.async_get_issue(DOMAIN, ISSUE_ID)
    assert issue is not None
    assert issue.translation_key == "source_missing"
    assert issue.severity is ir.IssueSeverity.WARNING
    assert not issue.is_fixable
    assert issue.translation_placeholders == {
        "title": "Ridgeline",
        "entities": "sensor.moon_tilt",
    }
    assert coordinator.data.moon_tilt is None
    await async_set_sources(hass, freezer, {"sensor.moon_tilt": "-25.0"})
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None
    assert coordinator.data.moon_tilt == -25.0


async def test_source_registered_without_state(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    issue_registry: ir.IssueRegistry,
    coordinator: RidgelineCoordinator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test that a registered source without a state is not reported."""
    hass.states.async_remove("sensor.moon_tilt")
    await async_wait_cooldown(hass, freezer)
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is not None
    entity_registry.async_get_or_create(
        "sensor", "test", "moon_tilt", suggested_object_id="moon_tilt"
    )
    await coordinator.async_refresh()
    assert coordinator.data.moon_tilt is None
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None


async def test_source_disabled(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    issue_registry: ir.IssueRegistry,
    coordinator: RidgelineCoordinator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test that a disabled source, which never gets a state, is reported."""
    hass.states.async_remove("sensor.moon_tilt")
    entity_registry.async_get_or_create(
        "sensor",
        "test",
        "moon_tilt",
        suggested_object_id="moon_tilt",
        disabled_by=er.RegistryEntryDisabler.INTEGRATION,
    )
    await async_wait_cooldown(hass, freezer)
    issue = issue_registry.async_get_issue(DOMAIN, ISSUE_ID)
    assert issue is not None
    assert issue.translation_placeholders == {
        "title": "Ridgeline",
        "entities": "sensor.moon_tilt",
    }


@pytest.mark.usefixtures("mock_tiles", "source_states")
async def test_source_renamed(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    issue_registry: ir.IssueRegistry,
    mock_config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test that a source renamed in the registry is followed, the relief reused.

    The entry data takes the new entity id and the entry reloads with its
    stored relief; other changes of the registry entry are ignored.
    """
    hass.states.async_remove("sensor.sun_azimuth")
    entity_registry.async_get_or_create(
        "sensor", "test", "sun_azimuth", suggested_object_id="sun_azimuth"
    )
    hass.states.async_set("sensor.sun_azimuth", SOURCE_STATES["sensor.sun_azimuth"])
    mock_config_entry.add_to_hass(hass)
    with (
        patch("custom_components.ridgeline._PLATFORMS", []),
        patch(
            "custom_components.ridgeline.coordinator.compute_relief",
            wraps=compute_relief,
        ) as compute_spy,
    ):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        entity_registry.async_update_entity("sensor.sun_azimuth", name="Sun azimuth")
        await hass.async_block_till_done()
        assert mock_config_entry.data == ENTRY_DATA
        entity_registry.async_update_entity(
            "sensor.sun_azimuth", new_entity_id="sensor.solar_azimuth"
        )
        hass.states.async_set("sensor.solar_azimuth", "150.0")
        await hass.async_block_till_done(wait_background_tasks=True)
        await async_wait_cooldown(hass, freezer)
    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert mock_config_entry.data == {
        **ENTRY_DATA,
        CONF_SUN_AZIMUTH_ENTITY: "sensor.solar_azimuth",
    }
    coordinator: RidgelineCoordinator = mock_config_entry.runtime_data
    assert coordinator.sources[CONF_SUN_AZIMUTH_ENTITY] == "sensor.solar_azimuth"
    assert coordinator.data.sun == (150.0, 35.0)
    assert compute_spy.call_count == 1
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None


@pytest.mark.usefixtures("mock_tiles", "source_states")
async def test_source_missing_at_startup(
    hass: HomeAssistant,
    issue_registry: ir.IssueRegistry,
    mock_config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test that missing sources are only reported once Home Assistant started."""
    hass.states.async_remove("sensor.sun_azimuth")
    hass.set_state(CoreState.not_running)
    mock_config_entry.add_to_hass(hass)
    with patch("custom_components.ridgeline._PLATFORMS", []):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert mock_config_entry.runtime_data.relief is not None
        assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None
        hass.set_state(CoreState.running)
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await hass.async_block_till_done()
        assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None
        await async_wait_cooldown(hass, freezer)
    issue = issue_registry.async_get_issue(DOMAIN, ISSUE_ID)
    assert issue is not None
    assert issue.translation_placeholders == {
        "title": "Ridgeline",
        "entities": "sensor.sun_azimuth",
    }
