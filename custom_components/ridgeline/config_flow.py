"""Config and options flows of Ridgeline.

Flows provided by this module:
 - user: one dialog per stage. The observer location comes first (the Home
   Assistant location by default); the elevation tiles around it are then
   downloaded behind a progress dialog, which ends by reading the altitude
   of the ground at the location. The next dialog shows that altitude and
   asks for the height of the observer above the ground, the following one
   for the source entities of the sun and the moon. The appearance of the
   pictures is chosen last, and the entry is created with it as its options,
   along with a frame facing north for a location in the Southern
   Hemisphere.
 - reconfigure: the same location, download, observer and source dialogs,
   pre-filled with the entry data; the entry is updated and reloaded once
   the sources are submitted.
 - options: frame of the panorama, the same appearance fields and the
   visibility margin; the entry reloads when they change.

Where the elevation data has no value at the location, the observer dialog
takes another description, giving the elevation of Home Assistant that the
relief stands on instead. The moon sources are optional but go together: an
azimuth needs an elevation, and the moon tilt needs both. The colour fields
of an element only show while it is drawn, the hour dots switch while the
sun course is, and a custom colour only while it is chosen: Home Assistant
leaves the hidden fields out of the submitted data, so the stored options
never hold a stale colour. The size of the sun and the moon stays shown
while they are not drawn, as the masking sensors refer to it; the moon
switch only shows for an entry with moon sources.
"""

import asyncio
from collections.abc import Mapping
from enum import StrEnum
from typing import Any, Final, override

import probatio

from homeassistant import data_entry_flow
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE, DEGREE, UnitOfLength
from homeassistant.core import callback
from homeassistant.helpers.field_visibility import FieldCondition
from homeassistant.helpers.selector import (
    BooleanSelector,
    ColorRGBSelector,
    EntitySelector,
    EntitySelectorConfig,
    EntityWithDeviceFilterSelectorConfig,
    LocationSelector,
    LocationSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
)

from .const import (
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
    DEFAULT_AZIMUTH_MAX,
    DEFAULT_AZIMUTH_MIN,
    DEFAULT_BODY_SIZE,
    DEFAULT_COLOR_SCHEME,
    DEFAULT_COURSE_COLOR,
    DEFAULT_CUSTOM_COLOR,
    DEFAULT_ELEVATION_MAX,
    DEFAULT_ELEVATION_MIN,
    DEFAULT_OBSERVER_HEIGHT_M,
    DEFAULT_RELIEF_COLOR,
    DEFAULT_RELIEF_WIDTH,
    DEFAULT_RIDGE_TIMES_COLOR,
    DEFAULT_SHOW_COURSE,
    DEFAULT_SHOW_HOUR_DOTS,
    DEFAULT_SHOW_MOON,
    DEFAULT_SHOW_RIDGE_TIMES,
    DEFAULT_SHOW_SUN,
    DEFAULT_TIME_FORMAT,
    DEFAULT_VISIBILITY_MARGIN,
    DOMAIN,
    MAX_BODY_SIZE,
    MAX_RELIEF_WIDTH,
    MAX_TILES,
    MIN_BODY_SIZE,
    MIN_RELIEF_WIDTH,
    MOON_APPEARANCE_KEYS,
    MOON_ENTITY_KEYS,
    RADIUS_M,
    SOURCE_ENTITY_KEYS,
    SOUTHERN_FRAME,
    SUN_ENTITY_KEYS,
    ColorChoice,
    ColorScheme,
    TimeFormat,
)
from .coordinator import RidgelineConfigEntry
from .downloader import RidgelineDownloadError, async_ensure_tiles, error_cause
from .models import Frame, Site
from .render import out_of_range
from .terrain import TerrainError, TileKey, site_ground, tile_keys

# Title of the entries, which names their device and prefixes their entity ids.
_TITLE: Final = "Ridgeline"
# Integration publishing the azimuth, the elevation and the tilt of the moon,
# linked from the description of the source dialog.
_MOON_ASTRO_URL: Final = "https://github.com/svalsemey/hassio-moon-astro"

# Azimuth and elevation sources may be sensors or numbers set by automations.
_ANGLE_SOURCE: Final = EntitySelector(
    EntitySelectorConfig(
        filter=EntityWithDeviceFilterSelectorConfig(
            domain=["input_number", "number", "sensor"]
        )
    )
)


def _angle(minimum: float, maximum: float, step: float = 1) -> NumberSelector:
    """Return a degree selector between two bounds, whole degrees by default."""
    return NumberSelector(
        NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=step,
            unit_of_measurement=DEGREE,
            mode=NumberSelectorMode.BOX,
        )
    )


def _choice(options: type[StrEnum], translation_key: str) -> SelectSelector:
    """Return a selector of the translated members of an enumeration."""
    return SelectSelector(
        SelectSelectorConfig(options=list(options), translation_key=translation_key)
    )


def _on(switch: str) -> FieldCondition:
    """Return the condition showing a field while a switch is on."""
    return {"field": switch, "value": True}


def _color_fields(
    key: str, custom: str, default: ColorChoice, switch: str | None = None
) -> dict[probatio.Marker, Any]:
    """Return the fields of the colour of an element and of its custom colour.

    The colour shows while the switch drawing the element, if any, is on; the
    custom colour while CUSTOM is chosen, and never while the colour itself
    is hidden.
    """
    return {
        data_entry_flow.Required(
            key, default=default, visible=None if switch is None else _on(switch)
        ): _choice(ColorChoice, "color"),
        data_entry_flow.Required(
            custom,
            default=list(DEFAULT_CUSTOM_COLOR),
            visible={"field": key, "value": ColorChoice.CUSTOM},
        ): ColorRGBSelector(),
    }


LOCATION_SCHEMA: Final = probatio.Schema(
    {
        probatio.Required(CONF_LOCATION): LocationSelector(
            LocationSelectorConfig(radius=False)
        )
    }
)
OBSERVER_SCHEMA: Final = probatio.Schema(
    {
        probatio.Required(
            CONF_OBSERVER_HEIGHT, default=DEFAULT_OBSERVER_HEIGHT_M
        ): NumberSelector(
            NumberSelectorConfig(
                min=0,
                max=500,
                step=0.5,
                unit_of_measurement=UnitOfLength.METERS,
                mode=NumberSelectorMode.BOX,
            )
        )
    }
)
SOURCES_SCHEMA: Final = probatio.Schema(
    {
        **{probatio.Required(key): _ANGLE_SOURCE for key in SUN_ENTITY_KEYS},
        **{probatio.Optional(key): _ANGLE_SOURCE for key in MOON_ENTITY_KEYS},
    }
)
APPEARANCE_SCHEMA: Final = probatio.Schema(
    {
        probatio.Required(CONF_COLOR_SCHEME, default=DEFAULT_COLOR_SCHEME): _choice(
            ColorScheme, CONF_COLOR_SCHEME
        ),
        **_color_fields(
            CONF_RELIEF_COLOR, CONF_RELIEF_CUSTOM_COLOR, DEFAULT_RELIEF_COLOR
        ),
        probatio.Required(CONF_RELIEF_WIDTH, default=DEFAULT_RELIEF_WIDTH): (
            NumberSelector(
                NumberSelectorConfig(
                    min=MIN_RELIEF_WIDTH,
                    max=MAX_RELIEF_WIDTH,
                    step=1,
                    mode=NumberSelectorMode.SLIDER,
                )
            )
        ),
        probatio.Required(CONF_SHOW_SUN, default=DEFAULT_SHOW_SUN): BooleanSelector(),
        probatio.Required(CONF_SHOW_MOON, default=DEFAULT_SHOW_MOON): BooleanSelector(),
        probatio.Required(CONF_BODY_SIZE, default=DEFAULT_BODY_SIZE): _angle(
            MIN_BODY_SIZE, MAX_BODY_SIZE, 0.5
        ),
        probatio.Required(CONF_SHOW_COURSE, default=DEFAULT_SHOW_COURSE): (
            BooleanSelector()
        ),
        data_entry_flow.Required(
            CONF_SHOW_HOUR_DOTS,
            default=DEFAULT_SHOW_HOUR_DOTS,
            visible=_on(CONF_SHOW_COURSE),
        ): BooleanSelector(),
        **_color_fields(
            CONF_COURSE_COLOR,
            CONF_COURSE_CUSTOM_COLOR,
            DEFAULT_COURSE_COLOR,
            CONF_SHOW_COURSE,
        ),
        probatio.Required(CONF_SHOW_RIDGE_TIMES, default=DEFAULT_SHOW_RIDGE_TIMES): (
            BooleanSelector()
        ),
        **_color_fields(
            CONF_RIDGE_TIMES_COLOR,
            CONF_RIDGE_TIMES_CUSTOM_COLOR,
            DEFAULT_RIDGE_TIMES_COLOR,
            CONF_SHOW_RIDGE_TIMES,
        ),
        data_entry_flow.Required(
            CONF_TIME_FORMAT,
            default=DEFAULT_TIME_FORMAT,
            visible=_on(CONF_SHOW_RIDGE_TIMES),
        ): _choice(TimeFormat, CONF_TIME_FORMAT),
    }
)
OPTIONS_SCHEMA: Final = probatio.Schema(
    {
        probatio.Required(CONF_AZIMUTH_MIN, default=DEFAULT_AZIMUTH_MIN): _angle(
            0, 359
        ),
        probatio.Required(CONF_AZIMUTH_MAX, default=DEFAULT_AZIMUTH_MAX): _angle(
            0, 359
        ),
        probatio.Required(CONF_ELEVATION_MIN, default=DEFAULT_ELEVATION_MIN): _angle(
            -30, 89
        ),
        probatio.Required(CONF_ELEVATION_MAX, default=DEFAULT_ELEVATION_MAX): _angle(
            -29, 90
        ),
        **APPEARANCE_SCHEMA.schema,
        probatio.Required(
            CONF_VISIBILITY_MARGIN, default=DEFAULT_VISIBILITY_MARGIN
        ): _angle(0, 10, 0.1),
    }
)


def _location(data: Mapping[str, Any]) -> dict[str, float]:
    """Return the latitude and longitude of entry data or of a location field."""
    return {key: data[key] for key in (CONF_LATITUDE, CONF_LONGITUDE)}


def _drawn_schema(schema: probatio.Schema, data: Mapping[str, Any]) -> probatio.Schema:
    """Return a schema of appearance fields without those of an unknown moon.

    The moon is known when the entry data has its azimuth source.
    """
    return (
        schema
        if CONF_MOON_AZIMUTH_ENTITY in data
        else probatio.Schema(
            {
                key: value
                for key, value in schema.schema.items()
                if key not in MOON_APPEARANCE_KEYS
            }
        )
    )


def _appearance_errors(user_input: Mapping[str, Any]) -> dict[str, str]:
    """Return the errors of the numbers of a submitted appearance out of range.

    The selectors check the range of the numbers, but not NaN, which the API
    lets through; the other fields cannot make an invalid style.
    """
    return {key: f"invalid_{key}" for key in out_of_range(user_input)}


def _source_errors(data: Mapping[str, Any]) -> dict[str, str]:
    """Return the errors of an inconsistent choice of moon sources.

    The moon needs both its azimuth and its elevation, and the tilt only
    orients a moon that is drawn.
    """
    match CONF_MOON_AZIMUTH_ENTITY in data, CONF_MOON_ELEVATION_ENTITY in data:
        case True, False:
            return {CONF_MOON_ELEVATION_ENTITY: "moon_incomplete"}
        case False, True:
            return {CONF_MOON_AZIMUTH_ENTITY: "moon_incomplete"}
        case False, False if CONF_MOON_TILT_ENTITY in data:
            return {CONF_MOON_TILT_ENTITY: "tilt_without_moon"}
    return {}


class RidgelineConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the configuration and the reconfiguration of Ridgeline."""

    VERSION = 1
    MINOR_VERSION = 2

    def __init__(self) -> None:
        """Initialize the flow state."""
        # Entry data gathered by the dialogs submitted so far, starting from
        # the data of the entry being reconfigured.
        self._data: dict[str, Any] = {}
        # Tiles around the location, and the task downloading them then
        # reading the ground altitude, None where the data has no value.
        self._tiles: list[TileKey] = []
        self._download_task: asyncio.Task[float | None] | None = None
        self._ground: float | None = None
        # Placeholders of the location dialog; the download adds its error.
        self._placeholders: dict[str, str] = {
            "max_tiles": str(MAX_TILES),
            "radius_km": str(RADIUS_M // 1000),
        }

    def _site(self, observer_height: float = 0.0) -> Site:
        """Return the site of the location, the observer on the ground by default.

        The tiles and the ground altitude depend on the location alone. Raises
        ValueError for coordinates or a height out of range.
        """
        return Site(**_location(self._data), observer_height=observer_height)

    def _abort_if_location_configured(self) -> None:
        """Abort the flow when another entry is at the submitted location.

        The entry being reconfigured is not another entry.
        """
        self._async_abort_entries_match(_location(self._data))

    def _show_location_form(self, errors: dict[str, str]) -> ConfigFlowResult:
        """Show the location dialog of the flow, pre-filled with the location."""
        return self.async_show_form(
            step_id="reconfigure" if self.source == SOURCE_RECONFIGURE else "user",
            data_schema=self.add_suggested_values_to_schema(
                LOCATION_SCHEMA, {CONF_LOCATION: _location(self._data)}
            ),
            errors=errors,
            description_placeholders=self._placeholders,
        )

    async def _async_handle_location(
        self, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Validate a submitted location, then download its tiles.

        Another entry at the same location aborts the flow. A location needing
        too many tiles (polar regions) shows the dialog again; the selector
        already checks the range of the coordinates.
        """
        errors: dict[str, str] = {}
        if user_input is not None:
            self._data |= _location(user_input[CONF_LOCATION])
            self._abort_if_location_configured()
            try:
                self._tiles = tile_keys(self._site(), RADIUS_M)
            except TerrainError:
                errors["base"] = "too_many_tiles"
            else:
                return await self.async_step_download()
        return self._show_location_form(errors)

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect the location, pre-filled with the Home Assistant location."""
        if user_input is None:
            self._data = {
                CONF_LATITUDE: self.hass.config.latitude,
                CONF_LONGITUDE: self.hass.config.longitude,
            }
        return await self._async_handle_location(user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the location of the entry, pre-filled with its data."""
        if user_input is None:
            self._data = dict(self._get_reconfigure_entry().data)
        return await self._async_handle_location(user_input)

    async def _async_read_ground(self) -> float | None:
        """Download the tiles of the location, then read the ground altitude there."""
        tiles = await async_ensure_tiles(
            self.hass, self._tiles, self.async_update_progress
        )
        return await self.hass.async_add_executor_job(site_ground, self._site(), tiles)

    async def async_step_download(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Download the tiles of the location behind a progress dialog.

        The dialog shows the share of the downloads done; the flow manager
        calls this step again once the task completes. The tiles are cached,
        so the entry setup finds them. A tile that cannot be downloaded or
        read shows the location dialog again with the cause.
        """
        if self._download_task is None:
            # A deferred start guarantees that the progress dialog is shown at
            # least once, even when every tile is already cached.
            self._download_task = self.hass.async_create_task(
                self._async_read_ground(), eager_start=False
            )
        if not self._download_task.done():
            return self.async_show_progress(
                step_id="download",
                progress_action="download_tiles",
                progress_task=self._download_task,
            )
        try:
            self._ground = await self._download_task
        except (RidgelineDownloadError, TerrainError, OSError) as err:
            self._placeholders["error"] = error_cause(err)
            next_step_id = "download_failed"
        else:
            next_step_id = "observer"
        finally:
            self._download_task = None
        return self.async_show_progress_done(next_step_id=next_step_id)

    async def async_step_download_failed(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the location dialog again with the download error."""
        return self._show_location_form({"base": "download_failed"})

    async def async_step_observer(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the ground altitude at the location and collect the observer height.

        Without elevation data at the location, the dialog takes the step id
        observer_without_data, whose description gives the elevation of Home
        Assistant instead. An observer height the site refuses (NaN through
        the API) shows the dialog again.
        """
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                self._site(user_input[CONF_OBSERVER_HEIGHT])
            except ValueError:
                errors[CONF_OBSERVER_HEIGHT] = "invalid_observer_height"
            else:
                self._data |= user_input
                return await self.async_step_sources()
        step_id, ground = (
            ("observer_without_data", self.hass.config.elevation)
            if self._ground is None
            else ("observer", round(self._ground))
        )
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                OBSERVER_SCHEMA, user_input or self._data
            ),
            errors=errors,
            description_placeholders={"ground": str(ground)},
        )

    # The observer dialog without elevation data submits to the same step.
    async_step_observer_without_data = async_step_observer

    async def async_step_sources(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect the source entities of the sun and the moon.

        Inconsistent moon sources show the dialog again with the submitted
        entities. A new entry goes on with its appearance; a reconfigured one
        is updated and reloaded, its location checked again, as another flow
        may have created an entry there meanwhile.
        """
        errors: dict[str, str] = {}
        if user_input is not None:
            if not (errors := _source_errors(user_input)):
                self._data = {
                    key: value
                    for key, value in self._data.items()
                    if key not in SOURCE_ENTITY_KEYS
                } | user_input
                if self.source != SOURCE_RECONFIGURE:
                    return await self.async_step_appearance()
                self._abort_if_location_configured()
                return self.async_update_reload_and_abort(
                    self._get_reconfigure_entry(), data=self._data
                )
        return self.async_show_form(
            step_id="sources",
            data_schema=self.add_suggested_values_to_schema(
                SOURCES_SCHEMA, user_input or self._data
            ),
            errors=errors,
            description_placeholders={"moon_astro_url": _MOON_ASTRO_URL},
        )

    async def async_step_appearance(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect the appearance of the pictures, then create the entry with it.

        The location is checked again, before and after the dialog: another
        flow may have created an entry there meanwhile. An appearance the
        renderer refuses shows the dialog again with the submitted values.
        South of the equator, the options also take a frame facing north,
        where the sun passes at noon outside the tropics.
        """
        self._abort_if_location_configured()
        errors = {} if user_input is None else _appearance_errors(user_input)
        if user_input is not None and not errors:
            return self.async_create_entry(
                title=_TITLE,
                data=self._data,
                options=(SOUTHERN_FRAME if self._data[CONF_LATITUDE] < 0 else {})
                | user_input,
            )
        return self.async_show_form(
            step_id="appearance",
            data_schema=self.add_suggested_values_to_schema(
                _drawn_schema(APPEARANCE_SCHEMA, self._data), user_input or {}
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    @override
    def async_get_options_flow(
        config_entry: RidgelineConfigEntry,
    ) -> RidgelineOptionsFlow:
        """Return the options flow handler."""
        return RidgelineOptionsFlow()


class RidgelineOptionsFlow(OptionsFlowWithReload):
    """Handle the drawing options of Ridgeline."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show and store the options.

        The stored options pre-fill the form, the defaults apply to the
        others. The bounds must make a frame the coordinator accepts, and the
        appearance a style the renderer accepts, which the selectors alone do
        not guarantee: they check neither the whole degrees nor NaN.
        """
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _appearance_errors(user_input)
            try:
                Frame.from_options(user_input)
            except ValueError:
                errors["base"] = "invalid_frame"
            if not errors:
                return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                _drawn_schema(OPTIONS_SCHEMA, self.config_entry.data),
                user_input or self.config_entry.options,
            ),
            errors=errors,
        )
