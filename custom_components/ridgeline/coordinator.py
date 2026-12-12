"""Coordinator placing the sun and the moon against the relief of a site.

The relief of an entry is computed once from the elevation tiles and kept in
a Store, keyed by a hash of the site, the frame and RELIEF_VERSION, so a
restart or a reload with the same settings reuses it. The coordinator does
not poll: a change of a source entity, and every full hour, schedule a
refresh through a debouncer, which runs it RENDER_COOLDOWN_S later with every
change made meanwhile. The course of the sun, and the ridge crossings of the
moon with moon sources, are computed in the executor by the first refresh of
each local day: the hourly refresh brings them right after midnight, even
where daylight saving time starts at midnight and that local time does not
exist. A source entity renamed in the registry is
followed: the entry data takes the new entity id and the entry reloads.

Two repair issues report what the user can fix:
- source_missing, when a configured source entity has no state and either no
  registry entry or a disabled one, once Home Assistant runs;
- relief_failed, when the relief cannot be computed from the tiles.
"""

import asyncio
from collections.abc import Coroutine
from dataclasses import asdict, dataclass
from datetime import date, datetime, tzinfo
import hashlib
import json
import logging
import math
from pathlib import Path
from typing import Any, Final, override

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import (
    async_track_entity_registry_updated_event,
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    CONF_MOON_AZIMUTH_ENTITY,
    CONF_MOON_ELEVATION_ENTITY,
    CONF_MOON_TILT_ENTITY,
    CONF_OBSERVER_HEIGHT,
    CONF_SUN_AZIMUTH_ENTITY,
    CONF_SUN_ELEVATION_ENTITY,
    CONF_VISIBILITY_MARGIN,
    DEFAULT_VISIBILITY_MARGIN,
    DOMAIN,
    RADIUS_M,
    RELIEF_VERSION,
    RENDER_COOLDOWN_S,
    SOURCE_ENTITY_KEYS,
    STORAGE_VERSION,
)
from .downloader import RidgelineDownloadError, async_ensure_tiles, error_cause
from .ephemeris import (
    MOON_SEMI_DIAMETER_DEG,
    SUN_SEMI_DIAMETER_DEG,
    DayCourse,
    RidgeCrossings,
    clears,
    day_course,
    moon_crossings,
)
from .models import Frame, Position, Relief, Site
from .relief import compute_relief
from .render import Marker, Scene, Style, marker, phase_image_tilt
from .terrain import TerrainError, TileKey, tile_keys

_LOGGER = logging.getLogger(__name__)

# Decimal places of the ridge elevations: the profile is rounded to 0.01
# degree, so more decimals would only record interpolation noise.
_RIDGE_DECIMALS: Final = 2
# Longest wait for missing tiles during a setup, below the slow setup warning
# of Home Assistant: the downloads go on in the background and the setup is
# retried, rather than holding up the start of Home Assistant.
_SETUP_DOWNLOAD_S: Final = 5.0
# Translation keys, and prefixes of the ids, of the repair issues.
_SOURCE_MISSING: Final = "source_missing"
_RELIEF_FAILED: Final = "relief_failed"


def _moment(course: RidgeCrossings | None, rising: bool) -> datetime | None:
    """Return the moment of the ridge rise or set of a course, None without one."""
    return (
        None
        if course is None
        or (crossing := course.ridge_rise if rising else course.ridge_set) is None
        else crossing.moment
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class RidgelineSky(Scene):
    """Scene of the sky against the relief, angles in degrees.

    sun and moon are None while a source is missing or not numeric; course
    is the sun course of the local day and moon_course the ridge crossings
    of the moon that day, None without moon sources; both and the ridge
    values are None until the relief exists. A body is visible when its
    upper limb clears the ridge by the visibility margin. sun_marker and
    moon_marker place the bodies on the pictures, at the size of the style,
    for icons laid over them; the tilt of the moon marker needs the sun.
    """

    moon_course: RidgeCrossings | None
    sun_ridge_elevation: float | None
    moon_ridge_elevation: float | None
    sun_visible: bool | None
    moon_visible: bool | None
    sun_marker: Marker
    moon_marker: Marker

    @property
    def ridge_rise(self) -> datetime | None:
        """Return the first appearance of the sun above the relief today."""
        return _moment(self.course, rising=True)

    @property
    def ridge_set(self) -> datetime | None:
        """Return the last disappearance of the sun behind the relief today."""
        return _moment(self.course, rising=False)

    @property
    def moon_ridge_rise(self) -> datetime | None:
        """Return the first appearance of the moon above the relief today."""
        return _moment(self.moon_course, rising=True)

    @property
    def moon_ridge_set(self) -> datetime | None:
        """Return the last disappearance of the moon behind the relief today."""
        return _moment(self.moon_course, rising=False)


type RidgelineConfigEntry = ConfigEntry[RidgelineCoordinator]


def relief_store(hass: HomeAssistant, entry: ConfigEntry) -> Store[dict[str, Any]]:
    """Return the store holding the relief of an entry."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")


def entry_tiles(entry: ConfigEntry) -> list[TileKey]:
    """Return the keys of the tiles around the site of an entry.

    Raises TerrainError beyond MAX_TILES.
    """
    return tile_keys(
        Site(
            latitude=entry.data[CONF_LATITUDE],
            longitude=entry.data[CONF_LONGITUDE],
            observer_height=entry.data[CONF_OBSERVER_HEIGHT],
        ),
        RADIUS_M,
    )


def number_state(hass: HomeAssistant, entity_id: str) -> float | None:
    """Return the finite numeric state of an entity, None otherwise."""
    if (state := hass.states.get(entity_id)) is None:
        return None
    try:
        return value if math.isfinite(value := float(state.state)) else None
    except ValueError:
        return None


def _position(
    values: dict[str, float | None], azimuth: str, elevation: str
) -> Position | None:
    """Return the position read from a pair of sources, None when one is unknown."""
    return (
        None
        if (value := values.get(azimuth)) is None
        or (height := values.get(elevation)) is None
        else (value, height)
    )


def _against_relief(
    relief: Relief | None, position: Position | None, lift: float
) -> tuple[float | None, bool | None]:
    """Return the ridge elevation toward a body and whether its upper limb clears it.

    lift is the height of the limb above the centre, less the visibility
    margin. The limb is compared with the exact ridge; only the reported
    elevation is rounded.
    """
    if relief is None or position is None:
        return None, None
    return (
        round(relief.horizon(position[0]), _RIDGE_DECIMALS),
        clears(relief.horizon, position, lift),
    )


class RidgelineCoordinator(DataUpdateCoordinator[RidgelineSky]):
    """Coordinator of the sky of one entry, refreshed by its source entities."""

    config_entry: RidgelineConfigEntry

    def __init__(self, hass: HomeAssistant, entry: RidgelineConfigEntry) -> None:
        """Initialize the coordinator from the entry data and options."""
        # The refresh runs at the end of the cooldown rather than at the first
        # change: sources write the azimuth and the elevation one after the
        # other, and an immediate refresh would pair the new azimuth with the
        # previous elevation.
        self._debouncer: Debouncer[Coroutine[Any, Any, None]] = Debouncer(
            hass, _LOGGER, cooldown=RENDER_COOLDOWN_S, immediate=False
        )
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=None,
            request_refresh_debouncer=self._debouncer,
            # A source change leaving the sky unchanged, such as a new
            # attribute, does not redraw the images.
            always_update=False,
        )
        data, options = entry.data, entry.options
        self.site = Site(
            latitude=data[CONF_LATITUDE],
            longitude=data[CONF_LONGITUDE],
            observer_height=data[CONF_OBSERVER_HEIGHT],
            # Home Assistant keeps its elevation as an int: the relief key
            # hashes it as a float, like every other altitude.
            fallback_ground=float(hass.config.elevation),
        )
        self.frame = Frame.from_options(options)
        self.style = Style.from_options(options)
        self.margin: float = options.get(
            CONF_VISIBILITY_MARGIN, DEFAULT_VISIBILITY_MARGIN
        )
        self.relief: Relief | None = None
        self.sources: dict[str, str] = {
            key: entity_id for key in SOURCE_ENTITY_KEYS if (entity_id := data.get(key))
        }
        self.has_moon = {
            CONF_MOON_AZIMUTH_ENTITY,
            CONF_MOON_ELEVATION_ENTITY,
        } <= self.sources.keys()
        self._store = relief_store(hass, entry)
        self._relief_key = hashlib.sha256(
            json.dumps([RELIEF_VERSION, asdict(self.site), asdict(self.frame)]).encode()
        ).hexdigest()
        self._tiles: dict[TileKey, Path] = {}
        self._course: DayCourse | None = None
        self._moon_course: RidgeCrossings | None = None

    @override
    async def _async_setup(self) -> None:
        """Refresh on source changes, every full hour and once started.

        Also follow the renames of the source entities in the registry.
        """
        for unsubscribe in (
            async_track_state_change_event(
                self.hass, self.sources.values(), self._async_schedule_refresh
            ),
            async_track_time_change(
                self.hass, self._async_schedule_refresh, minute=0, second=0
            ),
            async_track_entity_registry_updated_event(
                self.hass, self.sources.values(), self._async_follow_rename
            ),
        ):
            self.config_entry.async_on_unload(unsubscribe)
        # Sources missing during the startup are only reported once every
        # integration had the chance to create its entities.
        if not self.hass.is_running:
            self.config_entry.async_on_unload(
                async_at_started(self.hass, self._async_schedule_refresh)
            )

    @callback
    def _async_schedule_refresh(
        self, _: Event[EventStateChangedData] | datetime | HomeAssistant
    ) -> None:
        """Schedule a debounced refresh."""
        self._debouncer.async_schedule_call()

    @callback
    def _async_follow_rename(
        self, event: Event[er.EventEntityRegistryUpdatedData]
    ) -> None:
        """Replace a renamed source entity in the entry data, then reload the entry.

        The relief key leaves the sources out, so the reload reuses the
        stored relief.
        """
        data = event.data
        if data["action"] != "update" or "entity_id" not in data["changes"]:
            return
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            data={
                key: data["entity_id"] if value == data["old_entity_id"] else value
                for key, value in self.config_entry.data.items()
            },
        )
        self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)

    @override
    async def _async_update_data(self) -> RidgelineSky:
        """Read the source entities and place the sun and the moon against the relief."""
        values = {
            key: number_state(self.hass, entity_id)
            for key, entity_id in self.sources.items()
        }
        self._async_update_source_issue()
        zone = dt_util.get_default_time_zone()
        # The courses are cached for the local day; they exist only with a
        # relief.
        if (relief := self.relief) is not None and (
            today := dt_util.now(zone).date()
        ) != (self._course and self._course.day):
            courses = await self.hass.async_add_executor_job(
                self._day_courses, relief, today, zone
            )
            self._course, self._moon_course = courses
            _LOGGER.debug(
                "Courses of %s computed for %s: %s ridge crossings of the sun, %s of"
                " the moon",
                self.config_entry.title,
                today,
                *(course and len(course.crossings) for course in courses),
            )
        sun = _position(values, CONF_SUN_AZIMUTH_ENTITY, CONF_SUN_ELEVATION_ENTITY)
        moon = _position(values, CONF_MOON_AZIMUTH_ENTITY, CONF_MOON_ELEVATION_ENTITY)
        (sun_ridge, sun_visible), (moon_ridge, moon_visible) = (
            _against_relief(relief, position, semi_diameter - self.margin)
            for position, semi_diameter in (
                (sun, SUN_SEMI_DIAMETER_DEG),
                (moon, MOON_SEMI_DIAMETER_DEG),
            )
        )
        tilt = values.get(CONF_MOON_TILT_ENTITY)
        sun_marker, moon_marker = (
            Marker()
            if relief is None or position is None
            else marker(self.frame, relief, position, self.style.body_size, image_tilt)
            for position, image_tilt in (
                (sun, None),
                (
                    moon,
                    None
                    if sun is None or moon is None
                    else phase_image_tilt(sun, moon, tilt, self.site.latitude),
                ),
            )
        )
        return RidgelineSky(
            sun=sun,
            moon=moon,
            moon_tilt=tilt,
            course=self._course,
            moon_course=self._moon_course,
            zone=zone,
            sun_ridge_elevation=sun_ridge,
            moon_ridge_elevation=moon_ridge,
            sun_visible=sun_visible,
            moon_visible=moon_visible,
            sun_marker=sun_marker,
            moon_marker=moon_marker,
        )

    def _day_courses(
        self, relief: Relief, day: date, zone: tzinfo
    ) -> tuple[DayCourse, RidgeCrossings | None]:
        """Return the sun course and, with moon sources, the moon crossings of a day.

        Runs in the executor.
        """
        arguments = (
            self.site.latitude,
            self.site.longitude,
            relief.observer_altitude,
            day,
            zone,
            relief.horizon,
        )
        return day_course(*arguments), (
            moon_crossings(*arguments) if self.has_moon else None
        )

    def _issue_id(self, key: str) -> str:
        """Return the id of a repair issue of the entry."""
        return f"{key}_{self.config_entry.entry_id}"

    @callback
    def _async_create_issue(
        self, key: str, severity: ir.IssueSeverity, **placeholders: str
    ) -> None:
        """Create a repair issue of the entry, its title placeholder included."""
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._issue_id(key),
            config_entry_id=self.config_entry.entry_id,
            is_fixable=False,
            severity=severity,
            translation_key=key,
            translation_placeholders={"title": self.config_entry.title, **placeholders},
        )

    @callback
    def _async_update_source_issue(self) -> None:
        """Create or delete the issue listing the missing or disabled source entities.

        A source without a state but with an enabled registry entry is not
        loaded yet, which is not reported.
        """
        registry = er.async_get(self.hass)
        if not (
            missing := [
                entity_id
                for entity_id in self.sources.values()
                if self.hass.states.get(entity_id) is None
                and ((entry := registry.async_get(entity_id)) is None or entry.disabled)
            ]
        ):
            ir.async_delete_issue(self.hass, DOMAIN, self._issue_id(_SOURCE_MISSING))
        elif self.hass.is_running:
            self._async_create_issue(
                _SOURCE_MISSING, ir.IssueSeverity.WARNING, entities=", ".join(missing)
            )

    @callback
    def _async_set_relief(self, relief: Relief) -> None:
        """Make a relief current, clearing the issue of a failed computation."""
        self.relief = relief
        ir.async_delete_issue(self.hass, DOMAIN, self._issue_id(_RELIEF_FAILED))

    async def async_load_relief(self) -> bool:
        """Load the stored relief, telling whether it matches the current settings."""
        stored = await self._store.async_load() or {}
        if stored.get("key") == self._relief_key:
            self._async_set_relief(Relief.from_dict(stored["relief"]))
        _LOGGER.debug(
            "Relief of %s %s",
            self.config_entry.title,
            "loaded from the store" if self.relief is not None else "to compute",
        )
        return self.relief is not None

    async def async_ensure_tiles(self) -> None:
        """Make sure the elevation tiles around the site are in the cache.

        Raises ConfigEntryNotReady when a tile cannot be obtained, or when the
        downloads last longer than _SETUP_DOWNLOAD_S: they go on in the
        background, so the setup retry finds the tiles in the cache.
        """
        try:
            async with asyncio.timeout(_SETUP_DOWNLOAD_S):
                self._tiles = await async_ensure_tiles(
                    self.hass, entry_tiles(self.config_entry)
                )
        except TimeoutError as err:
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN, translation_key="tiles_downloading"
            ) from err
        except (RidgelineDownloadError, TerrainError) as err:
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN,
                translation_key="tiles_unavailable",
                translation_placeholders={"error": error_cause(err)},
            ) from err

    async def async_compute_relief(self) -> None:
        """Compute the relief in the executor, store it and refresh the sky.

        Runs as a background task of the entry. On failure the entities stay
        unavailable and the relief_failed issue tells why.
        """
        try:
            relief = await self.hass.async_add_executor_job(
                compute_relief, self.site, self.frame, self._tiles, RADIUS_M
            )
        except (TerrainError, OSError, ValueError) as err:
            _LOGGER.error(
                "The relief of %s cannot be computed: %s", self.config_entry.title, err
            )
            self._async_create_issue(
                _RELIEF_FAILED, ir.IssueSeverity.ERROR, error=str(err)
            )
            return
        _LOGGER.debug(
            "Relief of %s computed in %s s: %s silhouettes, %s detail lines",
            self.config_entry.title,
            relief.duration,
            relief.silhouettes,
            relief.details,
        )
        self._async_set_relief(relief)
        await self._store.async_save(
            {"key": self._relief_key, "relief": relief.as_dict()}
        )
        await self.async_refresh()
