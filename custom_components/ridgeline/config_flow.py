"""Config and options flows of Ridgeline.

Flows provided by this module:
 - user: pick the observer location (the Home Assistant location by default),
   the height of the observer above the ground and the source entities, then
   download the elevation tiles around the site behind a progress dialog; the
   entry is created once every tile is available.
 - reconfigure: change the same fields; the tiles of the new site are
   downloaded the same way before the entry is updated and reloaded.
 - options: frame of the panorama, custom line colour, colour scheme, time
   format and visibility margin; the entry reloads when they change.

The moon sources are optional but go together: an azimuth needs an elevation,
and the moon tilt needs both.
"""

import asyncio
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path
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
    CONF_COLOR_SCHEME,
    CONF_CUSTOM_LINE_COLOR,
    CONF_ELEVATION_MAX,
    CONF_ELEVATION_MIN,
    CONF_LINE_COLOR,
    CONF_LOCATION,
    CONF_MOON_AZIMUTH_ENTITY,
    CONF_MOON_ELEVATION_ENTITY,
    CONF_MOON_TILT_ENTITY,
    CONF_OBSERVER_HEIGHT,
    CONF_TIME_FORMAT,
    CONF_VISIBILITY_MARGIN,
    DEFAULT_AZIMUTH_MAX,
    DEFAULT_AZIMUTH_MIN,
    DEFAULT_COLOR_SCHEME,
    DEFAULT_ELEVATION_MAX,
    DEFAULT_ELEVATION_MIN,
    DEFAULT_OBSERVER_HEIGHT_M,
    DEFAULT_TIME_FORMAT,
    DEFAULT_VISIBILITY_MARGIN,
    DOMAIN,
    MAX_TILES,
    MOON_ENTITY_KEYS,
    RADIUS_M,
    SUN_ENTITY_KEYS,
    ColorScheme,
    TimeFormat,
)
from .coordinator import RidgelineConfigEntry
from .downloader import RidgelineDownloadError, async_ensure_tiles
from .models import Frame, Site
from .terrain import TerrainError, TileKey, tile_keys

# Title of the entries, which names their device and prefixes their entity ids.
_TITLE: Final = "Ridgeline"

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


SITE_SCHEMA: Final = probatio.Schema(
    {
        probatio.Required(CONF_LOCATION): LocationSelector(
            LocationSelectorConfig(radius=False)
        ),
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
        ),
        **{probatio.Required(key): _ANGLE_SOURCE for key in SUN_ENTITY_KEYS},
        **{probatio.Optional(key): _ANGLE_SOURCE for key in MOON_ENTITY_KEYS},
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
        # The colour field only shows with the custom colour switched on: a
        # hidden field is left out of the submitted options, which brings the
        # palette back.
        probatio.Required(CONF_CUSTOM_LINE_COLOR, default=False): BooleanSelector(),
        data_entry_flow.Optional(
            CONF_LINE_COLOR, visible={"field": CONF_CUSTOM_LINE_COLOR, "value": True}
        ): ColorRGBSelector(),
        probatio.Required(CONF_COLOR_SCHEME, default=DEFAULT_COLOR_SCHEME): _choice(
            ColorScheme, CONF_COLOR_SCHEME
        ),
        probatio.Required(CONF_TIME_FORMAT, default=DEFAULT_TIME_FORMAT): _choice(
            TimeFormat, CONF_TIME_FORMAT
        ),
        probatio.Required(
            CONF_VISIBILITY_MARGIN, default=DEFAULT_VISIBILITY_MARGIN
        ): _angle(0, 10, 0.1),
    }
)


def _without(data: Mapping[str, Any], key: str) -> dict[str, Any]:
    """Return a copy of data without a key."""
    return {name: value for name, value in data.items() if name != key}


def _entry_data(user_input: Mapping[str, Any]) -> dict[str, Any]:
    """Return the entry data of a submitted site form."""
    return {
        **_without(user_input, CONF_LOCATION),
        CONF_LATITUDE: user_input[CONF_LOCATION][CONF_LATITUDE],
        CONF_LONGITUDE: user_input[CONF_LOCATION][CONF_LONGITUDE],
    }


def _form_values(data: Mapping[str, Any]) -> dict[str, Any]:
    """Return the site form values of entry data."""
    return {
        **data,
        CONF_LOCATION: {
            CONF_LATITUDE: data[CONF_LATITUDE],
            CONF_LONGITUDE: data[CONF_LONGITUDE],
        },
    }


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

    def __init__(self) -> None:
        """Initialize the flow state."""
        # Entry data of the submitted site and the tiles it needs.
        self._data: dict[str, Any] = {}
        self._tiles: list[TileKey] = []
        self._download_task: asyncio.Task[dict[TileKey, Path]] | None = None
        # Placeholders of the descriptions and errors; the download adds its
        # error.
        self._placeholders: dict[str, str] = {
            "max_tiles": str(MAX_TILES),
            "radius_km": str(RADIUS_M // 1000),
        }

    def _show_site_form(
        self, values: Mapping[str, Any], errors: dict[str, str]
    ) -> ConfigFlowResult:
        """Show the site form of the current flow pre-filled with values."""
        return self.async_show_form(
            step_id="reconfigure" if self.source == SOURCE_RECONFIGURE else "user",
            data_schema=self.add_suggested_values_to_schema(SITE_SCHEMA, values),
            errors=errors,
            description_placeholders=self._placeholders,
        )

    def _abort_if_location_configured(self) -> None:
        """Abort the flow when another entry is at the location of the submitted site.

        The entry being reconfigured is not another entry.
        """
        self._async_abort_entries_match(
            {key: self._data[key] for key in (CONF_LATITUDE, CONF_LONGITUDE)}
        )

    async def _async_handle_site(
        self, user_input: dict[str, Any] | None, values: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Validate a submitted site, then download its tiles.

        Another entry at the same location aborts the flow. Inconsistent moon
        sources, an observer height the site refuses (NaN through the API),
        or a site needing too many tiles (polar regions), show the form again
        with the submitted values.
        """
        errors: dict[str, str] = {}
        if user_input is not None:
            self._data = _entry_data(user_input)
            self._abort_if_location_configured()
            if not (errors := _source_errors(self._data)):
                try:
                    self._tiles = tile_keys(
                        Site(
                            latitude=self._data[CONF_LATITUDE],
                            longitude=self._data[CONF_LONGITUDE],
                            observer_height=self._data[CONF_OBSERVER_HEIGHT],
                        ),
                        RADIUS_M,
                    )
                except ValueError:
                    errors = {"base": "invalid_site"}
                except TerrainError:
                    errors = {"base": "too_many_tiles"}
                else:
                    return await self.async_step_download()
            values = user_input
        return self._show_site_form(values, errors)

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect the site, pre-filled with the Home Assistant location."""
        return await self._async_handle_site(
            user_input,
            _form_values(
                {
                    CONF_LATITUDE: self.hass.config.latitude,
                    CONF_LONGITUDE: self.hass.config.longitude,
                }
            ),
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the site of the entry, pre-filled with its data."""
        return await self._async_handle_site(
            user_input, _form_values(self._get_reconfigure_entry().data)
        )

    async def async_step_download(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Download the tiles of the site behind a progress dialog.

        The dialog shows the share of the downloads done; the flow manager
        calls this step again once the task completes. The tiles are cached,
        so the entry setup finds them.
        """
        if self._download_task is None:
            # A deferred start guarantees that the progress dialog is shown at
            # least once, even when every tile is already cached.
            self._download_task = self.hass.async_create_task(
                async_ensure_tiles(self.hass, self._tiles, self.async_update_progress),
                eager_start=False,
            )
        if not self._download_task.done():
            return self.async_show_progress(
                step_id="download",
                progress_action="download_tiles",
                progress_task=self._download_task,
            )
        try:
            await self._download_task
        except RidgelineDownloadError as err:
            self._placeholders["error"] = err.error
            next_step_id = "download_failed"
        else:
            next_step_id = "finish"
        finally:
            self._download_task = None
        return self.async_show_progress_done(next_step_id=next_step_id)

    async def async_step_download_failed(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the site form again with the download error."""
        return self._show_site_form(
            _form_values(self._data), {"base": "download_failed"}
        )

    async def async_step_finish(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create the entry, or update and reload the reconfigured one.

        The location is checked again: another flow may have created an entry
        there during the download.
        """
        self._abort_if_location_configured()
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_reload_and_abort(
                self._get_reconfigure_entry(), data=self._data
            )
        return self.async_create_entry(title=_TITLE, data=self._data)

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
        others. The bounds must make a frame the coordinator accepts, which
        the selectors alone do not guarantee: they check neither the whole
        degrees nor NaN. The custom colour switch only drives the form: it
        shows on while a line colour is stored, and is not stored itself.
        """
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                Frame.from_options(user_input)
            except ValueError:
                errors["base"] = "invalid_frame"
            else:
                return self.async_create_entry(
                    data=_without(user_input, CONF_CUSTOM_LINE_COLOR)
                )
        options = user_input or self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA,
                {CONF_CUSTOM_LINE_COLOR: CONF_LINE_COLOR in options, **options},
            ),
            errors=errors,
        )
