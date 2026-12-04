from __future__ import annotations
import aiohttp
from homeassistant.components import conversation
from homeassistant.const import MATCH_ALL
from homeassistant.helpers import intent
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from .const import DOMAIN
from . import MimirCoordinator

async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator: MimirCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([MimirConversationEntity(coordinator, entry.entry_id)])

class MimirConversationEntity(conversation.ConversationEntity, conversation.AbstractConversationAgent):
    _attr_name = "MIMIR Orchestrator"

    def __init__(self, coordinator: MimirCoordinator, entry_id: str) -> None:
        self._coordinator = coordinator
        self._attr_unique_id = f"{entry_id}_conversation"

    @property
    def supported_languages(self) -> list[str] | str:
        return MATCH_ALL

    async def async_process(self, user_input: conversation.ConversationInput) -> conversation.ConversationResult:
        session = async_get_clientsession(self.hass)
        payload = {
            "text": user_input.text,
            "conversation_id": user_input.conversation_id,
            "language": user_input.language or "de",
        }
        try:
            async with session.post(f"{self._coordinator.server_url}/api/v2/ha/conversation", json=payload, headers=self._coordinator.headers(), timeout=aiohttp.ClientTimeout(total=30)) as resp:
                resp.raise_for_status()
                data = await resp.json()
                answer = data.get("response_text", "Keine Antwort vom Mimir-Server.")
                for act in data.get("actions") or []:
                    if act.get("domain") and act.get("service"):
                        await self.hass.services.async_call(act["domain"], act["service"], act.get("data") or {}, blocking=False)
        except Exception as err:
            answer = f"MIMIR nicht erreichbar: {err}"

        response = intent.IntentResponse(language=user_input.language or "de")
        response.async_set_speech(answer)
        return conversation.ConversationResult(response=response, conversation_id=user_input.conversation_id)
