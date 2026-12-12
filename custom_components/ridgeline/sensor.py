"""Sensor platform of Ridgeline.

 - ridge_rise / ridge_set: first appearance and last disappearance of the
   upper limb of the sun above the relief today (local civil day), unknown on
   a day the sun stays hidden or never sets behind the relief;
 - moon_ridge_rise / moon_ridge_set: the same for the moon, whose position
   the integration computes for the whole day; a day may hold its set before
   its rise, or only one of them, as the moon rises about 50 minutes later
   every day;
 - sun_ridge_elevation / moon_ridge_elevation: apparent elevation of the
   relief toward the current azimuth of the sun or the moon, the height the
   body must clear to be seen;
 - ground_altitude: altitude of the ground at the site, interpolated in the
   elevation data, before the observer height; unknown where the data has
   no value at the site, the elevation of Home Assistant standing in for it
   in the relief;
 - observer_altitude: altitude of the eyes the relief is seen from, the
   ground (or the elevation of Home Assistant standing in for it) plus the
   observer height;
 - sun_x_position / sun_y_position / moon_x_position / moon_y_position:
   centre of the body on the pictures, in percent of their width from the
   left and of their height from the top, where the pictures draw it or
   would draw it; unknown while it is outside them;
 - sun_masking / moon_masking: share of the height of the body, at its size
   on the pictures, below the skyline toward it, in percent, 0 when it is
   clear and 100 when it is hidden;
 - moon_tilt: rotation turning a phase image of the moon, lit on the right
   while it waxes and on the left while it wanes, into the moon of the
   pictures, clockwise in degrees from -180 to 180.

The two altitudes are constants of the configuration, hence diagnostic
entities. The position, masking and tilt sensors place icons laid over the
pictures by a dashboard: they are disabled by default.

The moon sensors are only created when the entry has moon sources, and
removed when a reconfiguration takes them away.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from operator import attrgetter
from typing import Final, override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    DEGREE,
    PERCENTAGE,
    EntityCategory,
    Platform,
    UnitOfLength,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .coordinator import RidgelineConfigEntry, RidgelineCoordinator
from .entity import (
    RidgelineEntity,
    RidgelineEntityDescription,
    async_entity_descriptions,
)

# Computed from the coordinator data, without any request of their own.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class RidgelineSensorEntityDescription(
    RidgelineEntityDescription, SensorEntityDescription
):
    """Describe a Ridgeline sensor.

    value_fn reads its state from the coordinator: the sky in its data, or
    the relief, which exists whenever the entity is available.
    """

    value_fn: Callable[[RidgelineCoordinator], StateType | datetime]


SENSORS: Final = (
    *(
        RidgelineSensorEntityDescription(
            key=key,
            translation_key=key,
            device_class=SensorDeviceClass.TIMESTAMP,
            value_fn=attrgetter(f"data.{key}"),
            requires_moon=requires_moon,
        )
        for key, requires_moon in (
            ("ridge_rise", False),
            ("ridge_set", False),
            ("moon_ridge_rise", True),
            ("moon_ridge_set", True),
        )
    ),
    *(
        RidgelineSensorEntityDescription(
            key=key,
            translation_key=key,
            native_unit_of_measurement=DEGREE,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=1,
            value_fn=attrgetter(f"data.{key}"),
            requires_moon=requires_moon,
        )
        for key, requires_moon in (
            ("sun_ridge_elevation", False),
            ("moon_ridge_elevation", True),
        )
    ),
    # Without a state class: the values only change with the configuration,
    # so long-term statistics would hold constants.
    *(
        RidgelineSensorEntityDescription(
            key=key,
            translation_key=key,
            device_class=SensorDeviceClass.DISTANCE,
            native_unit_of_measurement=UnitOfLength.METERS,
            suggested_display_precision=0,
            entity_category=EntityCategory.DIAGNOSTIC,
            value_fn=attrgetter(f"relief.{field}"),
        )
        for key, field in (
            ("ground_altitude", "site_ground"),
            ("observer_altitude", "observer_altitude"),
        )
    ),
    # Disabled by default, as only dashboards laying their own icons over the
    # pictures need them; without a state class, as places on a picture make
    # no meaningful long-term statistics.
    *(
        RidgelineSensorEntityDescription(
            key=f"{body}_{name}",
            translation_key=f"{body}_{name}",
            native_unit_of_measurement=unit,
            suggested_display_precision=precision,
            entity_registry_enabled_default=False,
            value_fn=attrgetter(f"data.{body}_marker.{field}"),
            requires_moon=body == "moon",
        )
        for body in ("sun", "moon")
        for name, field, unit, precision in (
            ("x_position", "x", PERCENTAGE, 1),
            ("y_position", "y", PERCENTAGE, 1),
            ("masking", "masking", PERCENTAGE, 0),
            ("tilt", "tilt", DEGREE, 0),
        )
        if body == "moon" or field != "tilt"
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RidgelineConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Ridgeline sensors from a config entry."""
    async_add_entities(
        RidgelineSensor(entry.runtime_data, description)
        for description in async_entity_descriptions(
            hass, entry, Platform.SENSOR, SENSORS
        )
    )


class RidgelineSensor(RidgelineEntity, SensorEntity):
    """Sensor reading one value of the sky or of the relief."""

    entity_description: RidgelineSensorEntityDescription

    @property
    @override
    def native_value(self) -> StateType | datetime:
        """Return the value read from the coordinator."""
        return self.entity_description.value_fn(self.coordinator)
