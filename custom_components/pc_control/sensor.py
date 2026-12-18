"""Sensor with the overall state of the PC."""

from typing import Any, override

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_OUTLET, CONF_POWER_SENSOR, PcState
from .coordinator import PcControlConfigEntry, PcControlCoordinator
from .entity import PcControlEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PcControlConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensor."""
    async_add_entities([PcStatusSensor(entry.runtime_data)])


class PcStatusSensor(PcControlEntity, SensorEntity):
    """The state of the PC, combined from all signals."""

    _attr_device_class = SensorDeviceClass.ENUM

    def __init__(self, coordinator: PcControlCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, "status")
        self._attr_options = [state.value for state in PcState]

    @property
    @override
    def native_value(self) -> str:
        """Return the state of the PC."""
        return self.coordinator.state.value

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the smart socket entities, so the dashboard card finds them."""
        return {
            CONF_OUTLET: self.coordinator.outlet,
            CONF_POWER_SENSOR: self.coordinator.power_sensor,
        }
