"""Binary sensor platform of Ridgeline.

 - sun_visible: on while the upper limb of the sun clears the relief;
 - moon_visible: the same for the moon, created only when the entry has moon
   sources, and removed when a reconfiguration takes them away.

Both are unknown while their sources are unavailable or not numeric.
"""

from collections.abc import Callable
from dataclasses import dataclass
from operator import attrgetter
from typing import Final, override

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import RidgelineConfigEntry, RidgelineSky
from .entity import (
    RidgelineEntity,
    RidgelineEntityDescription,
    async_entity_descriptions,
)

# Computed from the coordinator data, without any request of their own.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class RidgelineBinarySensorEntityDescription(
    RidgelineEntityDescription, BinarySensorEntityDescription
):
    """Describe a Ridgeline binary sensor; is_on_fn reads its state from the sky."""

    is_on_fn: Callable[[RidgelineSky], bool | None]


BINARY_SENSORS: Final = tuple(
    RidgelineBinarySensorEntityDescription(
        key=key,
        translation_key=key,
        is_on_fn=attrgetter(key),
        requires_moon=requires_moon,
    )
    for key, requires_moon in (("sun_visible", False), ("moon_visible", True))
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RidgelineConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Ridgeline binary sensors from a config entry."""
    async_add_entities(
        RidgelineBinarySensor(entry.runtime_data, description)
        for description in async_entity_descriptions(
            hass, entry, Platform.BINARY_SENSOR, BINARY_SENSORS
        )
    )


class RidgelineBinarySensor(RidgelineEntity, BinarySensorEntity):
    """Binary sensor telling whether a body clears the relief."""

    entity_description: RidgelineBinarySensorEntityDescription

    @property
    @override
    def is_on(self) -> bool | None:
        """Return the visibility in the current sky."""
        return self.entity_description.is_on_fn(self.coordinator.data)
