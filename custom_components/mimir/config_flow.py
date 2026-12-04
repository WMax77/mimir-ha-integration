from __future__ import annotations
from typing import Any
import aiohttp
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from .const import (
    DOMAIN, CONF_SERVER_URL, CONF_API_TOKEN, CONF_ROLE,
    CONF_PV_ENTITIES, CONF_GRID_ENTITY, CONF_BATTERY_ENTITIES,
    CONF_TODO_ENTITY, CONF_CALENDAR_ENTITY, CONF_SYNC_AREAS,
    DEFAULT_SERVER_URL, DEFAULT_ROLE,
)

def _opt_entity(cur: dict, key: str):
    val = cur.get(key)
    return vol.Optional(key, default=val) if val else vol.Optional(key)

def _build_schema(cur: dict) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_SERVER_URL, default=cur.get(CONF_SERVER_URL, DEFAULT_SERVER_URL)): str,
        vol.Optional(CONF_API_TOKEN, default=cur.get(CONF_API_TOKEN, "")): str,
        vol.Required(CONF_ROLE, default=cur.get(CONF_ROLE, DEFAULT_ROLE)): selector.SelectSelector(
            selector.SelectSelectorConfig(options=["ADMIN", "MEMBER_ADULT", "MEMBER_MINOR", "GUEST"], mode=selector.SelectSelectorMode.DROPDOWN)
        ),
        vol.Optional(CONF_PV_ENTITIES, default=cur.get(CONF_PV_ENTITIES, [])): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="power", multiple=True)
        ),
        _opt_entity(cur, CONF_GRID_ENTITY): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="power", multiple=False)
        ),
        vol.Optional(CONF_BATTERY_ENTITIES, default=cur.get(CONF_BATTERY_ENTITIES, [])): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="battery", multiple=True)
        ),
        _opt_entity(cur, CONF_TODO_ENTITY): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="todo", multiple=False)
        ),
        _opt_entity(cur, CONF_CALENDAR_ENTITY): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="calendar", multiple=False)
        ),
        vol.Required(CONF_SYNC_AREAS, default=cur.get(CONF_SYNC_AREAS, True)): bool,
    })

async def _validate_server(hass, url: str, token: str, role: str) -> dict[str, Any]:
    session = async_get_clientsession(hass)
    headers = {"X-Mimir-Role": role}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    async with session.get(f"{url.rstrip('/')}/api/v2/capabilities", headers=headers, timeout=aiohttp.ClientTimeout(total=8)) as resp:
        resp.raise_for_status()
        return await resp.json()

class MimirConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_SERVER_URL].strip().rstrip("/")
            token = user_input.get(CONF_API_TOKEN, "").strip()
            role = user_input.get(CONF_ROLE, DEFAULT_ROLE)
            try:
                cap = await _validate_server(self.hass, url, token, role)
                await self.async_set_unique_id(url)
                self._abort_if_unique_id_configured()
                user_input[CONF_SERVER_URL] = url
                return self.async_create_entry(title=f"MIMIR ({cap.get('host', url)})", data=user_input)
            except Exception:
                errors["base"] = "cannot_connect"
        return self.async_show_form(step_id="user", data_schema=_build_schema({}), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return MimirOptionsFlow(config_entry)

class MimirOptionsFlow(config_entries.OptionsFlow):
    def __init__(self, config_entry) -> None:
        self._entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            user_input[CONF_SERVER_URL] = user_input[CONF_SERVER_URL].strip().rstrip("/")
            return self.async_create_entry(title="", data=user_input)
        cur = {**self._entry.data, **self._entry.options}
        return self.async_show_form(step_id="init", data_schema=_build_schema(cur))
