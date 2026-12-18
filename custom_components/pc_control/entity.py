"""Base entity for PC Control."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_INSTANCE_ID, DOMAIN
from .coordinator import PcControlCoordinator


class PcControlEntity(CoordinatorEntity[PcControlCoordinator]):
    """An entity that belongs to a PC."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: PcControlCoordinator, key: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        instance_id = entry.data[CONF_INSTANCE_ID]
        self._attr_translation_key = key
        self._attr_unique_id = f"{instance_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, instance_id)}, name=entry.title, model="Windows PC"
        )
