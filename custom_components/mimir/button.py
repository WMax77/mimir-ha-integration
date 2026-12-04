from __future__ import annotations
from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN
from . import MimirCoordinator

async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator: MimirCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([MimirSyncButton(coordinator, entry.entry_id)])

class MimirSyncButton(CoordinatorEntity[MimirCoordinator], ButtonEntity):
    _attr_name = "MIMIR Jetzt synchronisieren"
    _attr_icon = "mdi:sync"

    def __init__(self, coordinator: MimirCoordinator, entry_id: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}_sync_now"

    async def async_press(self) -> None:
        self.coordinator.mark_areas_dirty()
        await self.coordinator.async_request_refresh()
