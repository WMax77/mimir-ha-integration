from __future__ import annotations
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN
from . import MimirCoordinator

async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator: MimirCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        MimirStatusSensor(coordinator, entry.entry_id),
        MimirEnergyAdviceSensor(coordinator, entry.entry_id),
        MimirMaintenanceSensor(coordinator, entry.entry_id),
    ])

class _BaseMimirSensor(CoordinatorEntity[MimirCoordinator], SensorEntity):
    def __init__(self, coordinator: MimirCoordinator, entry_id: str, suffix: str, name: str, icon: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}_{suffix}"
        self._attr_name = name
        self._attr_icon = icon

class MimirStatusSensor(_BaseMimirSensor):
    def __init__(self, c: MimirCoordinator, eid: str) -> None:
        super().__init__(c, eid, "status", "MIMIR Server Status", "mdi:brain")

    @property
    def native_value(self):
        cap = (self.coordinator.data or {}).get("capabilities") or {}
        m2m = "M2M aktiv" if self.coordinator.m2m_ws_connected else "M2M getrennt"
        return f"v{cap.get('version', '?')} · {cap.get('host', 'offline')} ({m2m})"

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data or {}
        return {
            "m2m_ws_connected": self.coordinator.m2m_ws_connected,
            "storage_backend": (data.get("capabilities") or {}).get("storage_backend"),
            "open_todos_synced": len(data.get("todos") or []),
            "upcoming_events_synced": len(data.get("calendar") or []),
        }

class MimirEnergyAdviceSensor(_BaseMimirSensor):
    def __init__(self, c: MimirCoordinator, eid: str) -> None:
        super().__init__(c, eid, "energy_advice", "MIMIR Handlungsempfehlung", "mdi:solar-power-variant")

    @property
    def native_value(self):
        recs = ((self.coordinator.data or {}).get("energy") or {}).get("recommendations") or []
        return recs[0]["action"] if recs else "Keine Daten"

    @property
    def extra_state_attributes(self):
        en = (self.coordinator.data or {}).get("energy") or {}
        recs = en.get("recommendations") or []
        return {
            "priority": recs[0]["priority"] if recs else "info",
            "reason": recs[0]["reason"] if recs else "",
            "source": en.get("source", ""),
            **(en.get("metrics") or {}),
        }

class MimirMaintenanceSensor(_BaseMimirSensor):
    def __init__(self, c: MimirCoordinator, eid: str) -> None:
        super().__init__(c, eid, "next_maintenance", "MIMIR Nächste Wartung", "mdi:wrench-clock")

    @property
    def native_value(self):
        tasks = ((self.coordinator.data or {}).get("maintenance") or {}).get("tasks") or []
        if not tasks:
            return "Keine offenen Wartungen"
        t = tasks[0]
        return f"{t.get('asset_name')} ({t.get('days_left', '?')} d)"

    @property
    def extra_state_attributes(self):
        tasks = ((self.coordinator.data or {}).get("maintenance") or {}).get("tasks") or []
        return {"open_tasks_count": len(tasks), "tasks": tasks[:10]}
