from __future__ import annotations
import asyncio
from datetime import timedelta
import logging
import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from .const import (
    DOMAIN, CONF_SERVER_URL, CONF_API_TOKEN, CONF_ROLE,
    CONF_PV_ENTITIES, CONF_GRID_ENTITY, CONF_BATTERY_ENTITIES,
    CONF_TODO_ENTITY, CONF_CALENDAR_ENTITY, CONF_SYNC_AREAS,
    DEFAULT_ROLE, PLATFORMS,
)

_LOGGER = logging.getLogger(__name__)
ALLOWED_LOCAL_DOMAINS = {
    "light", "switch", "climate", "cover", "fan", "media_player",
    "scene", "script", "automation", "todo", "input_boolean",
    "input_number", "input_select", "water_heater", "vacuum",
}

class MimirCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self._areas_dirty = True
        self.m2m_ws_connected = False
        super().__init__(hass, _LOGGER, name="MIMIR Orchestrator", update_interval=timedelta(seconds=30))

    @property
    def cfg(self) -> dict:
        return {**self.entry.data, **self.entry.options}

    @property
    def server_url(self) -> str:
        return self.cfg[CONF_SERVER_URL].rstrip("/")

    @property
    def ws_url(self) -> str:
        base = self.server_url.replace("https://", "wss://").replace("http://", "ws://")
        return f"{base}/api/v2/ha/m2m-ws?role={self.cfg.get(CONF_ROLE, DEFAULT_ROLE)}"

    def headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json", "X-Mimir-Role": self.cfg.get(CONF_ROLE, DEFAULT_ROLE)}
        tok = self.cfg.get(CONF_API_TOKEN, "").strip()
        if tok:
            h["Authorization"] = f"Bearer {tok}"
        return h

    def mark_areas_dirty(self) -> None:
        self._areas_dirty = True

    async def execute_m2m_envelope(self, env: dict) -> dict:
        cmd_id = env.get("cmd_id", "")
        domain = str(env.get("domain", "")).strip().lower()
        service = str(env.get("service", "")).strip().lower()
        svc_data = dict(env.get("data") or {})
        if domain not in ALLOWED_LOCAL_DOMAINS:
            return {"type": "m2m_ack", "cmd_id": cmd_id, "ok": False, "error": f"Domain '{domain}' gesperrt"}
        try:
            await self.hass.services.async_call(domain, service, svc_data, blocking=True)
            return {"type": "m2m_ack", "cmd_id": cmd_id, "ok": True, "domain": domain, "service": service}
        except Exception as err:
            return {"type": "m2m_ack", "cmd_id": cmd_id, "ok": False, "error": str(err)}

    async def async_m2m_ws_loop(self) -> None:
        session = async_get_clientsession(self.hass)
        backoff = 5
        while not self.hass.is_stopping:
            try:
                async with session.ws_connect(self.ws_url, headers=self.headers(), heartbeat=20) as ws:
                    self.m2m_ws_connected = True
                    backoff = 5
                    async for msg in ws:
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            data = msg.json()
                            if data.get("type") == "m2m_command":
                                ack = await self.execute_m2m_envelope(data)
                                await ws.send_json(ack)
                        elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                            break
            except asyncio.CancelledError:
                self.m2m_ws_connected = False
                raise
            except Exception as err:
                _LOGGER.debug("MIMIR M2M-Tunnel Reconnect in %ss (%s)", backoff, err)
            finally:
                self.m2m_ws_connected = False
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)

    def _read_watts(self, entity_id: str) -> float | None:
        st = self.hass.states.get(entity_id)
        if not st or st.state in ("unknown", "unavailable", ""):
            return None
        try:
            val = float(st.state)
            return val * 1000.0 if st.attributes.get("unit_of_measurement") == "kW" else val
        except ValueError:
            return None

    def _read_pct(self, entity_id: str) -> float | None:
        st = self.hass.states.get(entity_id)
        if not st or st.state in ("unknown", "unavailable", ""):
            return None
        try:
            return float(st.state)
        except ValueError:
            return None

    def _collect_area_map(self) -> dict[str, str]:
        areas = {a.id: a.name for a in ar.async_get(self.hass).async_list_areas()}
        dev_area = {d.id: d.area_id for d in dr.async_get(self.hass).devices.values() if d.area_id}
        area_map: dict[str, str] = {}
        for e in er.async_get(self.hass).entities.values():
            aid = e.area_id or (dev_area.get(e.device_id) if e.device_id else None)
            if aid and aid in areas:
                area_map[e.entity_id] = areas[aid]
        return area_map

    async def _collect_todos(self) -> list[dict]:
        todo_id = self.cfg.get(CONF_TODO_ENTITY)
        if not todo_id:
            return []
        try:
            res = await self.hass.services.async_call("todo", "get_items", {"status": ["needs_action"]}, target={"entity_id": todo_id}, blocking=True, return_response=True)
            return (res or {}).get(todo_id, {}).get("items", [])
        except Exception:
            return []

    async def _collect_calendar(self) -> list[dict]:
        cal_id = self.cfg.get(CONF_CALENDAR_ENTITY)
        if not cal_id:
            return []
        try:
            now = dt_util.now()
            res = await self.hass.services.async_call("calendar", "get_events", {"start_date_time": now.isoformat(), "end_date_time": (now + timedelta(days=7)).isoformat()}, target={"entity_id": cal_id}, blocking=True, return_response=True)
            return (res or {}).get(cal_id, {}).get("events", [])
        except Exception:
            return []

    async def _async_update_data(self) -> dict:
        session = async_get_clientsession(self.hass)
        pv_ids = self.cfg.get(CONF_PV_ENTITIES) or []
        grid_id = self.cfg.get(CONF_GRID_ENTITY) or ""
        bat_ids = self.cfg.get(CONF_BATTERY_ENTITIES) or []

        pv_vals = [v for eid in pv_ids if (v := self._read_watts(eid)) is not None]
        bat_vals = [v for eid in bat_ids if (v := self._read_pct(eid)) is not None]
        grid_val = self._read_watts(grid_id) if grid_id else None

        push_payload = {
            "ha_version": HA_VERSION,
            "pv_power_w": round(sum(pv_vals), 1) if pv_vals else None,
            "grid_power_w": round(grid_val, 1) if grid_val is not None else None,
            "battery_soc_pct": round(sum(bat_vals) / len(bat_vals), 1) if bat_vals else None,
            "pv_entities": pv_ids,
            "grid_entity": grid_id,
            "battery_entities": bat_ids,
            "todo_items": await self._collect_todos(),
            "calendar_events": await self._collect_calendar(),
        }
        if self._areas_dirty and self.cfg.get(CONF_SYNC_AREAS, True):
            push_payload["area_map"] = self._collect_area_map()
            self._areas_dirty = False

        try:
            async with session.post(f"{self.server_url}/api/v2/ha/push-state", json=push_payload, headers=self.headers(), timeout=aiohttp.ClientTimeout(total=8)) as r_push:
                r_push.raise_for_status()
                push_res = await r_push.json()
                for env in push_res.get("pending_commands") or []:
                    await self.execute_m2m_envelope(env)
            async with session.get(f"{self.server_url}/api/v2/capabilities", headers=self.headers(), timeout=aiohttp.ClientTimeout(total=8)) as r_cap:
                cap = await r_cap.json()
            async with session.get(f"{self.server_url}/api/v2/energy/summary", headers=self.headers(), timeout=aiohttp.ClientTimeout(total=8)) as r_en:
                energy = await r_en.json() if r_en.status == 200 else {}
            async with session.get(f"{self.server_url}/api/v2/maintenance/tasks", headers=self.headers(), timeout=aiohttp.ClientTimeout(total=8)) as r_mt:
                maint = await r_mt.json() if r_mt.status == 200 else {}
            return {
                "capabilities": cap, "energy": energy, "maintenance": maint,
                "todos": push_payload["todo_items"], "calendar": push_payload["calendar_events"],
                "m2m_ws_connected": self.m2m_ws_connected,
            }
        except Exception as err:
            raise UpdateFailed(f"Mimir-Server nicht erreichbar: {err}") from err

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = MimirCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    entry.async_create_background_task(hass, coordinator.async_m2m_ws_loop(), f"mimir_m2m_ws_{entry.entry_id}")

    @callback
    def _on_reg_update(_event) -> None:
        coordinator.mark_areas_dirty()

    entry.async_on_unload(hass.bus.async_listen("area_registry_updated", _on_reg_update))
    entry.async_on_unload(hass.bus.async_listen("entity_registry_updated", _on_reg_update))
    entry.async_on_unload(entry.add_update_listener(lambda h, e: h.config_entries.async_reload(e.entry_id)))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
