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
   observer height.

The two altitudes are constants of the configuration, hence diagnostic
entities.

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
from homeassistant.const import DEGREE, EntityCategory, Platform, UnitOfLength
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
