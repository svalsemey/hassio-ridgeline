"""Diagnostics support for Ridgeline.

The config entry diagnostics hold the entry configuration, the status of
each source entity, the statistics of the relief, the refresh state of the
coordinator and the current sky.

Location-revealing values are rounded rather than redacted, so a report stays
useful without identifying a home: the latitude and longitude to 0.1 degree
(about 11 km of latitude), the observer altitude to 100 m, and the angles of
the sky to 0.1 degree, as the position of the sun at a known time would
otherwise locate the observer. The source statuses hold no value, and tile
names, which give the location to the degree, are left out.
"""

from dataclasses import fields
from typing import Any, Final

from homeassistant.const import (
    CONF_LATITUDE,
    CONF_LONGITUDE,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant

from .coordinator import RidgelineConfigEntry, RidgelineSky, number_state
from .models import Relief

# Decimal places kept for the location in the entry data.
_LOCATION_DECIMALS: Final = {CONF_LATITUDE: 1, CONF_LONGITUDE: 1}
# Fields of the sky left out: the course is summarized, the zone is in the
# sections added by Home Assistant, and the markers, derived from the
# positions, the frame and the options, would give the positions precisely.
_SKY_OMITTED: Final = frozenset(
    {"course", "moon_course", "zone", "sun_marker", "moon_marker"}
)


def _rounded(value: object) -> object:
    """Round an angle, or each angle of a position, to 0.1 degree."""
    match value:
        case float():
            return round(value, 1)
        case tuple():
            return tuple(map(_rounded, value))
    return value


def _source_status(hass: HomeAssistant, entity_id: str) -> str:
    """Describe the state of a source entity without its value."""
    if (state := hass.states.get(entity_id)) is None:
        return "missing"
    if number_state(hass, entity_id) is not None:
        return "numeric"
    return (
        state.state
        if state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
        else "not_numeric"
    )


def _relief_diagnostics(relief: Relief) -> dict[str, Any]:
    """Describe the computation of a relief and the size of its drawing.

    site_data tells whether the elevation data covers the site, the
    elevation of Home Assistant being the ground otherwise.
    """
    return {
        "site_data": relief.site_ground is not None,
        "tiles": relief.tiles,
        "voids": relief.voids,
        "silhouettes": relief.silhouettes,
        "details": relief.details,
        "duration_ms": round(relief.duration * 1000),
        "body_bytes": len(relief.body.encode()),
        "ground_bytes": len(relief.ground.encode()),
        "observer_altitude": round(relief.observer_altitude, -2),
    }


def _sky_diagnostics(sky: RidgelineSky) -> dict[str, Any]:
    """Describe the sky with rounded angles and the ridge crossings of each body."""
    return {
        **{
            field.name: _rounded(getattr(sky, field.name))
            for field in fields(sky)
            if field.name not in _SKY_OMITTED
        },
        **{
            f"{body}_crossings": None if course is None else len(course.crossings)
            for body, course in (("sun", sky.course), ("moon", sky.moon_course))
        },
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: RidgelineConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data
    return {
        "entry": {
            "data": {
                key: value
                if (ndigits := _LOCATION_DECIMALS.get(key)) is None
                else round(value, ndigits)
                for key, value in entry.data.items()
            },
            "options": dict(entry.options),
        },
        "sources": {
            key: _source_status(hass, entity_id)
            for key, entity_id in coordinator.sources.items()
        },
        "relief": None
        if coordinator.relief is None
        else _relief_diagnostics(coordinator.relief),
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "last_exception": None
            if coordinator.last_exception is None
            else repr(coordinator.last_exception),
        },
        "sky": _sky_diagnostics(coordinator.data),
    }
