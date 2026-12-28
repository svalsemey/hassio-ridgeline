"""Tests of the Ridgeline config, reconfigure and options flows."""

from http import HTTPStatus
import json
from operator import attrgetter
from pathlib import Path
import re
from typing import Any, Final
from unittest.mock import AsyncMock

from custom_components.ridgeline.const import (
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_BODY_SIZE,
    CONF_COLOR_SCHEME,
    CONF_COURSE_COLOR,
    CONF_COURSE_CUSTOM_COLOR,
    CONF_ELEVATION_MAX,
    CONF_ELEVATION_MIN,
    CONF_LOCATION,
    CONF_MOON_AZIMUTH_ENTITY,
    CONF_MOON_ELEVATION_ENTITY,
    CONF_MOON_TILT_ENTITY,
    CONF_OBSERVER_HEIGHT,
    CONF_RELIEF_COLOR,
    CONF_RELIEF_CUSTOM_COLOR,
    CONF_RELIEF_WIDTH,
    CONF_RIDGE_TIMES_COLOR,
    CONF_RIDGE_TIMES_CUSTOM_COLOR,
    CONF_SHOW_COURSE,
    CONF_SHOW_HOUR_DOTS,
    CONF_SHOW_MOON,
    CONF_SHOW_RIDGE_TIMES,
    CONF_SHOW_SUN,
    CONF_TIME_FORMAT,
    CONF_VISIBILITY_MARGIN,
    DEFAULT_OBSERVER_HEIGHT_M,
    DOMAIN,
    MAX_TILES,
    MOON_APPEARANCE_KEYS,
    MOON_ENTITY_KEYS,
    SOURCE_ENTITY_KEYS,
)
from custom_components.ridgeline.terrain import TILE_BYTES, tile_name, tile_url
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_capture_events,
    get_schema_suggested_value,
)
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from homeassistant.config_entries import SOURCE_USER, ConfigFlowResult
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import (
    EVENT_DATA_ENTRY_FLOW_PROGRESS_UPDATE,
    FlowResultType,
)

from .conftest import ENTRY_DATA, SUN_ONLY_DATA, TILE_KEY
from .synthetic import SITE, TEST_RADIUS, VOID_SITE, synthetic_tile_gz

pytestmark = pytest.mark.usefixtures("mock_setup_entry")

# Inputs of the location, observer and source dialogs of the test entry.
LOCATION: Final = {
    CONF_LOCATION: {
        CONF_LATITUDE: ENTRY_DATA[CONF_LATITUDE],
        CONF_LONGITUDE: ENTRY_DATA[CONF_LONGITUDE],
    }
}
OBSERVER: Final = {CONF_OBSERVER_HEIGHT: ENTRY_DATA[CONF_OBSERVER_HEIGHT]}
SOURCES: Final = {key: ENTRY_DATA[key] for key in SOURCE_ENTITY_KEYS}
# Another site of the test tile, without the moon tilt, and its entry data.
OTHER_LOCATION: Final = {CONF_LOCATION: {CONF_LATITUDE: 45.6, CONF_LONGITUDE: 6.6}}
OTHER_OBSERVER: Final = {CONF_OBSERVER_HEIGHT: 10.5}
OTHER_SOURCES: Final = {
    key: value for key, value in SOURCES.items() if key != CONF_MOON_TILT_ENTITY
}
OTHER_DATA: Final = {
    **OTHER_LOCATION[CONF_LOCATION],
    **OTHER_OBSERVER,
    **OTHER_SOURCES,
}
# Appearance form input: every element shown but the moon, left to an icon of
# the dashboard, and the relief in a custom colour.
APPEARANCE: Final = {
    CONF_COLOR_SCHEME: "dark",
    CONF_RELIEF_COLOR: "custom",
    CONF_RELIEF_CUSTOM_COLOR: [40, 80, 120],
    CONF_RELIEF_WIDTH: 3.0,
    CONF_SHOW_SUN: True,
    CONF_SHOW_MOON: False,
    CONF_BODY_SIZE: 7.5,
    CONF_SHOW_COURSE: True,
    CONF_SHOW_HOUR_DOTS: False,
    CONF_COURSE_COLOR: "primary",
    CONF_SHOW_RIDGE_TIMES: True,
    CONF_RIDGE_TIMES_COLOR: "primary",
    CONF_TIME_FORMAT: "12h",
}
# Appearance stored from an appearance form submitted without input, for an
# entry without moon.
DEFAULT_APPEARANCE: Final = {
    CONF_COLOR_SCHEME: "auto",
    CONF_RELIEF_COLOR: "blue_gray",
    CONF_RELIEF_WIDTH: 5,
    CONF_SHOW_SUN: True,
    CONF_BODY_SIZE: 5.0,
    CONF_SHOW_COURSE: True,
    CONF_SHOW_HOUR_DOTS: True,
    CONF_COURSE_COLOR: "secondary",
    CONF_SHOW_RIDGE_TIMES: True,
    CONF_RIDGE_TIMES_COLOR: "secondary",
    CONF_TIME_FORMAT: "24h",
}
OPTIONS: Final = {
    CONF_AZIMUTH_MIN: 300.0,
    CONF_AZIMUTH_MAX: 60.0,
    CONF_ELEVATION_MIN: -10.0,
    CONF_ELEVATION_MAX: 45.0,
    **APPEARANCE,
    CONF_VISIBILITY_MARGIN: 1.5,
}
# Placeholders of the location dialogs.
PLACEHOLDERS: Final = {
    "max_tiles": str(MAX_TILES),
    "radius_km": str(TEST_RADIUS // 1000),
}
INTEGRATION_DIR: Final = Path(__file__).parents[1] / "custom_components" / DOMAIN
# Placeholder of a translated string, such as {radius_km}.
PLACEHOLDER: Final = re.compile(r"\{\w+\}")


def _without(data: dict[str, Any], *keys: str) -> dict[str, Any]:
    """Return a copy of data without keys."""
    return {key: value for key, value in data.items() if key not in keys}


async def _async_init(hass: HomeAssistant) -> str:
    """Start a user flow and return its id."""
    return (
        await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
    )["flow_id"]


async def _async_submit_location(
    hass: HomeAssistant, flow_id: str, location: dict[str, Any]
) -> ConfigFlowResult:
    """Submit the location dialog and let the tile download complete."""
    result = await hass.config_entries.flow.async_configure(flow_id, location)
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    assert result["step_id"] == "download"
    assert result["progress_action"] == "download_tiles"
    await hass.async_block_till_done()
    return await hass.config_entries.flow.async_configure(flow_id)


async def _async_submit_site(
    hass: HomeAssistant,
    flow_id: str,
    location: dict[str, Any] = LOCATION,
    observer: dict[str, Any] = OBSERVER,
    sources: dict[str, Any] = SOURCES,
) -> ConfigFlowResult:
    """Submit the location, observer and source dialogs, the tiles downloaded."""
    result = await _async_submit_location(hass, flow_id, location)
    assert result["step_id"] == "observer"
    result = await hass.config_entries.flow.async_configure(flow_id, observer)
    assert result["step_id"] == "sources"
    return await hass.config_entries.flow.async_configure(flow_id, sources)


async def _async_create(
    hass: HomeAssistant,
    flow_id: str,
    sources: dict[str, Any] = SOURCES,
    appearance: dict[str, Any] | None = None,
) -> ConfigFlowResult:
    """Submit the dialogs of the test site, then the appearance."""
    result = await _async_submit_site(hass, flow_id, sources=sources)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "appearance"
    return await hass.config_entries.flow.async_configure(flow_id, appearance or {})


def _assert_form(
    result: ConfigFlowResult,
    step_id: str,
    values: dict[str, Any],
    errors: dict[str, str],
) -> None:
    """Assert that a result is a dialog pre-filled with values."""
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == step_id
    assert result["errors"] == errors
    schema = result["data_schema"].schema
    assert {key: get_schema_suggested_value(schema, key) for key in values} == values


async def test_user_flow(
    hass: HomeAssistant, mock_tiles: AiohttpClientMocker, mock_setup_entry: AsyncMock
) -> None:
    """Test the creation of an entry, dialog by dialog.

    The location comes first, then the tiles are downloaded and the ground
    altitude shown with the observer height; the sources and the appearance
    follow.
    """
    progress = async_capture_events(hass, EVENT_DATA_ENTRY_FLOW_PROGRESS_UPDATE)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    _assert_form(result, "user", LOCATION, {})
    flow_id = result["flow_id"]
    assert result["description_placeholders"] == PLACEHOLDERS

    result = await _async_submit_location(hass, flow_id, LOCATION)

    _assert_form(result, "observer", {CONF_OBSERVER_HEIGHT: None}, {})
    assert result["description_placeholders"] == {"ground": "500"}
    assert (
        next(
            key for key in result["data_schema"].schema if key == CONF_OBSERVER_HEIGHT
        ).default()
        == DEFAULT_OBSERVER_HEIGHT_M
    )
    assert mock_tiles.call_count == 1
    assert [event.data["progress"] for event in progress] == [1.0]
    assert (
        Path(hass.config.cache_path(DOMAIN), f"{tile_name(TILE_KEY)}.hgt")
        .stat()
        .st_size
        == TILE_BYTES
    )

    result = await hass.config_entries.flow.async_configure(flow_id, OBSERVER)

    _assert_form(result, "sources", dict.fromkeys(SOURCE_ENTITY_KEYS), {})
    assert result["description_placeholders"] == {
        "moon_astro_url": "https://github.com/svalsemey/hassio-moon-astro"
    }

    result = await hass.config_entries.flow.async_configure(flow_id, SOURCES)
    _assert_form(result, "appearance", {}, {})
    result = await hass.config_entries.flow.async_configure(flow_id, APPEARANCE)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Ridgeline"
    assert result["data"] == ENTRY_DATA
    assert result["options"] == APPEARANCE
    assert result["result"].minor_version == 2
    assert len(mock_setup_entry.mock_calls) == 1


@pytest.mark.usefixtures("mock_tiles")
async def test_user_flow_sun_only(hass: HomeAssistant) -> None:
    """Test that the moon sources are optional, and its appearance then hidden."""
    flow_id = await _async_init(hass)
    result = await _async_submit_site(
        hass, flow_id, sources=_without(SOURCES, *MOON_ENTITY_KEYS)
    )
    assert result["step_id"] == "appearance"
    assert not set(MOON_APPEARANCE_KEYS) & set(result["data_schema"].schema)

    result = await hass.config_entries.flow.async_configure(flow_id, {})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == _without(ENTRY_DATA, *MOON_ENTITY_KEYS)
    assert result["options"] == DEFAULT_APPEARANCE


async def test_user_flow_southern_hemisphere(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Test that an entry south of the equator starts with a frame facing north."""
    key = (-46, 6)
    aioclient_mock.get(tile_url(key), content=synthetic_tile_gz(key))
    location = {
        CONF_LOCATION: {CONF_LATITUDE: -SITE.latitude, CONF_LONGITUDE: SITE.longitude}
    }
    flow_id = await _async_init(hass)
    await _async_submit_site(hass, flow_id, location)

    result = await hass.config_entries.flow.async_configure(flow_id, APPEARANCE)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {**ENTRY_DATA, **location[CONF_LOCATION]}
    assert result["options"] == {
        CONF_AZIMUTH_MIN: 240.0,
        CONF_AZIMUTH_MAX: 120.0,
        **APPEARANCE,
    }


@pytest.mark.parametrize(
    ("removed", "errors"),
    [
        pytest.param(
            (CONF_MOON_ELEVATION_ENTITY,),
            {CONF_MOON_ELEVATION_ENTITY: "moon_incomplete"},
            id="moon_elevation",
        ),
        pytest.param(
            (CONF_MOON_AZIMUTH_ENTITY,),
            {CONF_MOON_AZIMUTH_ENTITY: "moon_incomplete"},
            id="moon_azimuth",
        ),
        pytest.param(
            (CONF_MOON_AZIMUTH_ENTITY, CONF_MOON_ELEVATION_ENTITY),
            {CONF_MOON_TILT_ENTITY: "tilt_without_moon"},
            id="tilt_without_moon",
        ),
    ],
)
@pytest.mark.usefixtures("mock_tiles")
async def test_user_flow_inconsistent_moon(
    hass: HomeAssistant, removed: tuple[str, ...], errors: dict[str, str]
) -> None:
    """Test that inconsistent moon sources show the dialog again, then recover."""
    sources = _without(SOURCES, *removed)

    result = await _async_submit_site(
        hass, flow_id := await _async_init(hass), sources=sources
    )

    _assert_form(result, "sources", sources, errors)

    result = await hass.config_entries.flow.async_configure(flow_id, SOURCES)
    assert result["step_id"] == "appearance"
    result = await hass.config_entries.flow.async_configure(flow_id, {})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == ENTRY_DATA


@pytest.mark.usefixtures("mock_tiles")
async def test_user_flow_invalid_appearance(hass: HomeAssistant) -> None:
    """Test that an appearance the renderer refuses is shown again, then stored.

    The selectors let a NaN relief width or size through.
    """
    flow_id = await _async_init(hass)
    invalid = {
        **APPEARANCE,
        CONF_RELIEF_WIDTH: float("nan"),
        CONF_BODY_SIZE: float("nan"),
    }

    result = await _async_create(hass, flow_id, appearance=invalid)

    _assert_form(
        result,
        "appearance",
        {CONF_COLOR_SCHEME: APPEARANCE[CONF_COLOR_SCHEME]},
        {
            CONF_RELIEF_WIDTH: "invalid_relief_width",
            CONF_BODY_SIZE: "invalid_body_size",
        },
    )

    result = await hass.config_entries.flow.async_configure(flow_id, APPEARANCE)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"] == APPEARANCE


async def test_user_flow_download_failed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, tile_payload: bytes
) -> None:
    """Test that a failed download shows the location again with its cause, then recovers."""
    aioclient_mock.get(tile_url(TILE_KEY), status=HTTPStatus.SERVICE_UNAVAILABLE)
    flow_id = await _async_init(hass)

    result = await _async_submit_location(hass, flow_id, LOCATION)

    _assert_form(result, "user", LOCATION, {"base": "download_failed"})
    assert "503" in result["description_placeholders"]["error"]

    aioclient_mock.clear_requests()
    aioclient_mock.get(tile_url(TILE_KEY), content=tile_payload)
    result = await _async_create(hass, flow_id)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == ENTRY_DATA


async def test_user_flow_unreadable_tile(
    hass: HomeAssistant, mock_tiles: AiohttpClientMocker
) -> None:
    """Test that a cached tile of the wrong size shows the location again with the cause."""
    cache = Path(hass.config.cache_path(DOMAIN))
    cache.mkdir(parents=True)
    (cache / f"{tile_name(TILE_KEY)}.hgt").write_bytes(b"\0" * 8)

    result = await _async_submit_location(hass, await _async_init(hass), LOCATION)

    _assert_form(result, "user", LOCATION, {"base": "download_failed"})
    assert result["description_placeholders"]["error"] == (
        f"{tile_name(TILE_KEY)}.hgt is not a 3601 x 3601 tile"
    )
    assert mock_tiles.call_count == 0


async def test_user_flow_without_ground_data(
    hass: HomeAssistant, mock_tiles: AiohttpClientMocker
) -> None:
    """Test that a location without elevation data shows the Home Assistant elevation.

    The observer dialog takes another step id, which submits like the
    other.
    """
    hass.config.elevation = 650
    location = {
        CONF_LOCATION: {
            CONF_LATITUDE: VOID_SITE.latitude,
            CONF_LONGITUDE: VOID_SITE.longitude,
        }
    }
    flow_id = await _async_init(hass)

    result = await _async_submit_location(hass, flow_id, location)

    _assert_form(result, "observer_without_data", {CONF_OBSERVER_HEIGHT: None}, {})
    assert result["description_placeholders"] == {"ground": "650"}

    result = await hass.config_entries.flow.async_configure(flow_id, OBSERVER)
    assert result["step_id"] == "sources"
    result = await hass.config_entries.flow.async_configure(flow_id, SOURCES)
    result = await hass.config_entries.flow.async_configure(flow_id, {})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {**ENTRY_DATA, **location[CONF_LOCATION]}


async def test_user_flow_too_many_tiles(
    hass: HomeAssistant, mock_tiles: AiohttpClientMocker
) -> None:
    """Test that a location close to a pole is refused, then another one accepted."""
    flow_id = await _async_init(hass)
    polar = {CONF_LOCATION: {CONF_LATITUDE: 89.5, CONF_LONGITUDE: 6.5}}

    result = await hass.config_entries.flow.async_configure(flow_id, polar)

    _assert_form(result, "user", polar, {"base": "too_many_tiles"})
    assert result["description_placeholders"] == PLACEHOLDERS
    assert mock_tiles.call_count == 0

    result = await _async_create(hass, flow_id)

    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.usefixtures("mock_tiles")
async def test_user_flow_invalid_observer_height(hass: HomeAssistant) -> None:
    """Test that a NaN observer height, which the selector lets through, is refused."""
    flow_id = await _async_init(hass)
    await _async_submit_location(hass, flow_id, LOCATION)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_OBSERVER_HEIGHT: float("nan")}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "observer"
    assert result["errors"] == {CONF_OBSERVER_HEIGHT: "invalid_observer_height"}

    result = await hass.config_entries.flow.async_configure(flow_id, OBSERVER)
    assert result["step_id"] == "sources"
    result = await hass.config_entries.flow.async_configure(flow_id, SOURCES)
    result = await hass.config_entries.flow.async_configure(flow_id, {})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == ENTRY_DATA


async def test_user_flow_already_configured(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_tiles: AiohttpClientMocker,
) -> None:
    """Test that a second entry at the same location is refused."""
    mock_config_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_configure(
        await _async_init(hass), LOCATION
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert mock_tiles.call_count == 0


async def test_user_flow_concurrent(
    hass: HomeAssistant, mock_tiles: AiohttpClientMocker
) -> None:
    """Test that the slower of two flows at the same location aborts at the end.

    Both reach the appearance dialog; the second one submitted aborts.
    """
    flows = [await _async_init(hass) for _ in range(2)]
    for flow_id in flows:
        result = await hass.config_entries.flow.async_configure(flow_id, LOCATION)
        assert result["type"] is FlowResultType.SHOW_PROGRESS
    await hass.async_block_till_done()
    for flow_id in flows:
        await hass.config_entries.flow.async_configure(flow_id)
        await hass.config_entries.flow.async_configure(flow_id, OBSERVER)
        result = await hass.config_entries.flow.async_configure(flow_id, SOURCES)
        assert result["step_id"] == "appearance"

    first, second = [
        await hass.config_entries.flow.async_configure(flow_id, {}) for flow_id in flows
    ]

    assert first["type"] is FlowResultType.CREATE_ENTRY
    assert second["type"] is FlowResultType.ABORT
    assert second["reason"] == "already_configured"
    assert mock_tiles.call_count == 1
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


@pytest.mark.usefixtures("mock_tiles")
async def test_reconfigure_flow(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_setup_entry: AsyncMock,
) -> None:
    """Test that the dialogs show the entry data, then replace it and reload the entry."""
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reconfigure_flow(hass)
    _assert_form(result, "reconfigure", LOCATION, {})
    flow_id = result["flow_id"]

    result = await _async_submit_location(hass, flow_id, OTHER_LOCATION)
    _assert_form(result, "observer", OBSERVER, {})
    result = await hass.config_entries.flow.async_configure(flow_id, OTHER_OBSERVER)
    _assert_form(result, "sources", SOURCES, {})
    result = await hass.config_entries.flow.async_configure(flow_id, OTHER_SOURCES)
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_config_entry.data == OTHER_DATA
    assert len(mock_setup_entry.mock_calls) == 1


async def test_reconfigure_flow_download_failed(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    tile_payload: bytes,
) -> None:
    """Test that a failed download keeps the entry and shows the location again."""
    mock_config_entry.add_to_hass(hass)
    aioclient_mock.get(tile_url(TILE_KEY), status=HTTPStatus.NOT_IMPLEMENTED)
    flow_id = (await mock_config_entry.start_reconfigure_flow(hass))["flow_id"]

    result = await _async_submit_location(hass, flow_id, OTHER_LOCATION)

    _assert_form(result, "reconfigure", OTHER_LOCATION, {"base": "download_failed"})
    assert mock_config_entry.data == ENTRY_DATA

    aioclient_mock.clear_requests()
    aioclient_mock.get(tile_url(TILE_KEY), content=tile_payload)
    result = await _async_submit_site(
        hass, flow_id, OTHER_LOCATION, OTHER_OBSERVER, OTHER_SOURCES
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_config_entry.data == OTHER_DATA


async def test_reconfigure_flow_already_configured(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_tiles: AiohttpClientMocker,
) -> None:
    """Test that an entry cannot move onto the location of another entry."""
    mock_config_entry.add_to_hass(hass)
    MockConfigEntry(domain=DOMAIN, title="Ridgeline", data=OTHER_DATA).add_to_hass(hass)
    result = await mock_config_entry.start_reconfigure_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], OTHER_LOCATION
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert mock_config_entry.data == ENTRY_DATA
    assert mock_tiles.call_count == 0


async def test_options_flow(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_setup_entry: AsyncMock,
) -> None:
    """Test that the options are stored and reload the entry."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    _assert_form(result, "init", {}, {})

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], OPTIONS
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_config_entry.options == OPTIONS
    assert len(mock_setup_entry.mock_calls) == 2


async def test_options_flow_hidden_fields(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test that the fields hidden by the submitted choices are not stored.

    The browser may submit the fields it last showed: a custom colour no
    longer chosen, and the colours, the hour dots and the time format of
    hidden elements, stay out of the options.
    """
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(mock_config_entry, options=OPTIONS)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **OPTIONS,
            CONF_RELIEF_COLOR: "secondary",
            CONF_SHOW_COURSE: False,
            CONF_COURSE_CUSTOM_COLOR: [1, 2, 3],
            CONF_SHOW_RIDGE_TIMES: False,
            CONF_RIDGE_TIMES_COLOR: "custom",
            CONF_RIDGE_TIMES_CUSTOM_COLOR: [4, 5, 6],
        },
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_config_entry.options == {
        **_without(
            OPTIONS,
            CONF_RELIEF_CUSTOM_COLOR,
            CONF_COURSE_COLOR,
            CONF_SHOW_HOUR_DOTS,
            CONF_RIDGE_TIMES_COLOR,
            CONF_TIME_FORMAT,
        ),
        CONF_RELIEF_COLOR: "secondary",
        CONF_SHOW_COURSE: False,
        CONF_SHOW_RIDGE_TIMES: False,
    }


@pytest.mark.parametrize(
    ("changes", "errors"),
    [
        pytest.param(
            {CONF_ELEVATION_MIN: 45.0},
            {"base": "invalid_frame"},
            id="elevation_range",
        ),
        pytest.param(
            {CONF_AZIMUTH_MIN: 60.5}, {"base": "invalid_frame"}, id="fractional_azimuth"
        ),
        pytest.param(
            {CONF_AZIMUTH_MAX: float("nan")},
            {"base": "invalid_frame"},
            id="nan_azimuth",
        ),
        pytest.param(
            {CONF_RELIEF_WIDTH: float("nan")},
            {CONF_RELIEF_WIDTH: "invalid_relief_width"},
            id="nan_relief_width",
        ),
        pytest.param(
            {CONF_BODY_SIZE: float("nan")},
            {CONF_BODY_SIZE: "invalid_body_size"},
            id="nan_body_size",
        ),
        pytest.param(
            {CONF_AZIMUTH_MIN: 60.5, CONF_RELIEF_WIDTH: float("nan")},
            {"base": "invalid_frame", CONF_RELIEF_WIDTH: "invalid_relief_width"},
            id="both",
        ),
    ],
)
async def test_options_flow_invalid(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    changes: dict[str, float],
    errors: dict[str, str],
) -> None:
    """Test that options the coordinator would refuse show the form again, then recover.

    The selectors check the range of the bounds, of the relief width and of
    the sizes, but neither whole degrees nor NaN.
    """
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    user_input = {**OPTIONS, **changes}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == errors
    assert mock_config_entry.options == {}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], OPTIONS
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_config_entry.options == OPTIONS


async def test_options_flow_without_moon(hass: HomeAssistant) -> None:
    """Test that the appearance of the moon is neither shown nor stored without moon."""
    entry = MockConfigEntry(domain=DOMAIN, title="Ridgeline", data=SUN_ONLY_DATA)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert not set(MOON_APPEARANCE_KEYS) & set(result["data_schema"].schema)
    options = _without(OPTIONS, *MOON_APPEARANCE_KEYS)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], options
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == options


async def test_options_flow_suggests_stored_options(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test that the stored options pre-fill the form."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(mock_config_entry, options=OPTIONS)

    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)

    _assert_form(result, "init", OPTIONS, {})


def _placeholders(node: dict[str, Any], prefix: str = "") -> dict[str, list[str]]:
    """Return the sorted placeholders of every string of a translation tree.

    Strings are keyed by their dotted path.
    """
    return {
        path: placeholders
        for key, value in node.items()
        for path, placeholders in (
            _placeholders(value, f"{prefix}{key}.").items()
            if isinstance(value, dict)
            else ((f"{prefix}{key}", sorted(PLACEHOLDER.findall(value))),)
        )
    }


@pytest.mark.parametrize(
    "path",
    sorted((INTEGRATION_DIR / "translations").glob("*.json")),
    ids=attrgetter("stem"),
)
def test_translation_matches_strings(path: Path) -> None:
    """Test that a translation holds the strings and placeholders of strings.json.

    The English translation is a copy of strings.json.
    """
    strings = (INTEGRATION_DIR / "strings.json").read_text(encoding="utf-8")
    assert path.stem != "en" or path.read_text(encoding="utf-8") == strings
    assert _placeholders(json.loads(path.read_text(encoding="utf-8"))) == (
        _placeholders(json.loads(strings))
    )
