"""Binary sensors with the individual signals of the PC."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import override

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PcState
from .coordinator import PcControlConfigEntry, PcControlCoordinator
from .entity import PcControlEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class PcBinarySensorDescription(BinarySensorEntityDescription):
    """Describes a binary sensor of the PC."""

    is_on_fn: Callable[[PcControlCoordinator], bool]


BINARY_SENSORS = (
    PcBinarySensorDescription(
        key="running",
        device_class=BinarySensorDeviceClass.RUNNING,
        is_on_fn=lambda coordinator: (
            coordinator.state not in (PcState.OFF, PcState.STARTING)
        ),
    ),
    PcBinarySensorDescription(
        key="ping",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda coordinator: coordinator.data.ping,
    ),
    PcBinarySensorDescription(
        key="app",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda coordinator: coordinator.data.app_reachable,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PcControlConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    async_add_entities(
        PcBinarySensor(entry.runtime_data, description)
        for description in BINARY_SENSORS
    )


class PcBinarySensor(PcControlEntity, BinarySensorEntity):
    """A signal of the PC."""

    entity_description: PcBinarySensorDescription

    def __init__(
        self, coordinator: PcControlCoordinator, description: PcBinarySensorDescription
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    @override
    def is_on(self) -> bool:
        """Return the state of the signal."""
        return self.entity_description.is_on_fn(self.coordinator)
