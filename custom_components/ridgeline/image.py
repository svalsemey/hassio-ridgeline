"""Image platform of Ridgeline.

Each image is a standalone SVG document rendered from the relief of the entry
and the current sky:
 - panorama: the relief with the sky overlay drawn over it, the background
   of a picture-elements card;
 - relief: the relief alone (disabled by default);
 - sky: the sky overlay alone on a transparent background, to stack over
   another picture (disabled by default).

The documents are rendered in the event loop on every coordinator update, as
string building from the cached relief markup takes a few milliseconds. The
image timestamp, which is the state and busts the frontend cache, changes only
when the bytes change, so a sky update moving nothing visible records no new
state. The images stay unavailable until the relief is computed.
"""

from dataclasses import dataclass
from typing import Final, override

from homeassistant.components.image import ImageEntity, ImageEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import RidgelineConfigEntry, RidgelineCoordinator
from .entity import RidgelineEntity
from .render import render

# Rendered from the coordinator data, without any request of their own.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class RidgelineImageEntityDescription(ImageEntityDescription):
    """Describe a Ridgeline image by the layers it draws."""

    relief_layer: bool
    sky_layer: bool


IMAGES: Final = (
    RidgelineImageEntityDescription(
        key="panorama", translation_key="panorama", relief_layer=True, sky_layer=True
    ),
    RidgelineImageEntityDescription(
        key="relief",
        translation_key="relief",
        relief_layer=True,
        sky_layer=False,
        entity_registry_enabled_default=False,
    ),
    RidgelineImageEntityDescription(
        key="sky",
        translation_key="sky",
        relief_layer=False,
        sky_layer=True,
        entity_registry_enabled_default=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RidgelineConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Ridgeline images from a config entry."""
    async_add_entities(
        RidgelineImage(entry.runtime_data, description) for description in IMAGES
    )


class RidgelineImage(RidgelineEntity, ImageEntity):
    """SVG picture of the relief, the sky overlay or both."""

    entity_description: RidgelineImageEntityDescription
    _attr_content_type = "image/svg+xml"
    # Bytes of the last rendered document, None until the relief exists.
    _image: bytes | None = None

    def __init__(
        self,
        coordinator: RidgelineCoordinator,
        description: RidgelineImageEntityDescription,
    ) -> None:
        """Initialize the image entity."""
        super().__init__(coordinator, description)
        ImageEntity.__init__(self, coordinator.hass)

    def _render(self) -> bytes | None:
        """Return the document of the current sky, None without a relief."""
        return (
            None
            if (relief := self.coordinator.relief) is None
            else render(
                self.coordinator.frame,
                relief,
                self.coordinator.style,
                relief_layer=self.entity_description.relief_layer,
                scene=self.coordinator.data
                if self.entity_description.sky_layer
                else None,
            ).encode()
        )

    @callback
    def _async_update_image(self) -> None:
        """Render the image and date it when its bytes changed."""
        if (image := self._render()) != self._image:
            self._image, self._attr_image_last_updated = image, dt_util.utcnow()

    @override
    async def async_added_to_hass(self) -> None:
        """Render the first image once the entity is added."""
        await super().async_added_to_hass()
        self._async_update_image()

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Render the image again before writing the state."""
        self._async_update_image()
        super()._handle_coordinator_update()

    @property
    @override
    def available(self) -> bool:
        """Return whether an image has been rendered."""
        return super().available and self._image is not None

    @override
    async def async_image(self) -> bytes | None:
        """Return the last rendered document."""
        return self._image
