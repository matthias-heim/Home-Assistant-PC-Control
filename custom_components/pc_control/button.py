"""Buttons that start and stop the PC."""

from typing import override

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PcAction
from .coordinator import PcControlConfigEntry, PcControlCoordinator
from .entity import PcControlEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PcControlConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the buttons."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            PcStartButton(coordinator),
            *(PcActionButton(coordinator, action) for action in PcAction),
        ]
    )


class PcStartButton(PcControlEntity, ButtonEntity):
    """Button that switches the PC on."""

    def __init__(self, coordinator: PcControlCoordinator) -> None:
        """Initialize the button."""
        super().__init__(coordinator, "start")

    @override
    async def async_press(self) -> None:
        """Start the PC."""
        await self.coordinator.async_start()


class PcActionButton(PcControlEntity, ButtonEntity):
    """Button that runs an action on the PC."""

    def __init__(self, coordinator: PcControlCoordinator, action: PcAction) -> None:
        """Initialize the button."""
        super().__init__(coordinator, action.value)
        self._action = action

    @property
    @override
    def available(self) -> bool:
        """Return True if the app is reachable and allows the action."""
        info = self.coordinator.data.info
        return (
            super().available
            and info is not None
            and self._action in info.allowed_actions
        )

    @override
    async def async_press(self) -> None:
        """Run the action."""
        await self.coordinator.async_send_action(self._action)
