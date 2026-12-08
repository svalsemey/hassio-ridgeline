"""Sensor platform of Ridgeline.

 - ridge_rise / ridge_set: first appearance and last disappearance of the
   upper limb of the sun above the relief today (local civil day), unknown on
   a day the sun stays hidden or never sets behind the relief;
 - sun_ridge_elevation / moon_ridge_elevation: apparent elevation of the
   relief toward the current azimuth of the sun or the moon, the height the
   body must clear to be seen.

The moon sensor is only created when the entry has moon sources, and removed
when a reconfiguration takes them away.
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
from homeassistant.const import DEGREE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .coordinator import RidgelineConfigEntry, RidgelineSky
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
    """Describe a Ridgeline sensor; value_fn reads its state from the sky."""

    value_fn: Callable[[RidgelineSky], StateType | datetime]


SENSORS: Final = (
    *(
        RidgelineSensorEntityDescription(
            key=key,
            translation_key=key,
            device_class=SensorDeviceClass.TIMESTAMP,
            value_fn=attrgetter(key),
        )
        for key in ("ridge_rise", "ridge_set")
    ),
    *(
        RidgelineSensorEntityDescription(
            key=key,
            translation_key=key,
            native_unit_of_measurement=DEGREE,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=1,
            value_fn=attrgetter(key),
            requires_moon=requires_moon,
        )
        for key, requires_moon in (
            ("sun_ridge_elevation", False),
            ("moon_ridge_elevation", True),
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
    """Sensor reading one value of the sky."""

    entity_description: RidgelineSensorEntityDescription

    @property
    @override
    def native_value(self) -> StateType | datetime:
        """Return the value of the current sky."""
        return self.entity_description.value_fn(self.coordinator.data)
