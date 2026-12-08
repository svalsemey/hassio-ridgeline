"""Base entity of the Ridgeline integration."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import override

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTRIBUTION, DOMAIN
from .coordinator import RidgelineConfigEntry, RidgelineCoordinator


@dataclass(frozen=True, kw_only=True)
class RidgelineEntityDescription(EntityDescription):
    """Describe a Ridgeline entity.

    requires_moon marks the entities created only with moon sources.
    """

    requires_moon: bool = False


def _unique_id(entry: RidgelineConfigEntry, key: str) -> str:
    """Return the unique id of the entity of an entry with a description key."""
    return f"{entry.entry_id}_{key}"


@callback
def async_entity_descriptions[DescriptionT: RidgelineEntityDescription](
    hass: HomeAssistant,
    entry: RidgelineConfigEntry,
    platform: Platform,
    descriptions: Sequence[DescriptionT],
) -> list[DescriptionT]:
    """Return the descriptions of the entities an entry provides on a platform.

    Without moon sources the moon entities are left out, and the ones
    registered while the entry had them, before a reconfiguration, are
    removed from the entity registry rather than left unavailable.
    """
    if entry.runtime_data.has_moon:
        return list(descriptions)
    registry = er.async_get(hass)
    for entity_id in filter(
        None,
        (
            registry.async_get_entity_id(
                platform, DOMAIN, _unique_id(entry, description.key)
            )
            for description in descriptions
            if description.requires_moon
        ),
    ):
        registry.async_remove(entity_id)
    return [
        description for description in descriptions if not description.requires_moon
    ]


class RidgelineEntity(CoordinatorEntity[RidgelineCoordinator]):
    """Entity of a Ridgeline entry, attached to the service device of the entry.

    Every value derives from the relief, so the entities stay unavailable
    until it exists.
    """

    _attr_has_entity_name = True
    _attr_attribution = ATTRIBUTION

    def __init__(
        self, coordinator: RidgelineCoordinator, description: EntityDescription
    ) -> None:
        """Initialize the entity from its description."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.entity_description = description
        self._attr_unique_id = _unique_id(entry, description.key)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            entry_type=DeviceEntryType.SERVICE,
            name=entry.title,
        )

    @property
    @override
    def available(self) -> bool:
        """Return whether the coordinator is up and the relief exists."""
        return super().available and self.coordinator.relief is not None
