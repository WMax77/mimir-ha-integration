# MIMIR Orchestrator for Home Assistant

Native Home Assistant integration connecting Home Assistant to a **MIMIR Core Server** (dedicated server or local Docker add-on) without cloud dependencies.

## Features

- **Native Entity Mapping:** Configure PV power, grid power, battery SOC, To-do lists, and calendars using standard Home Assistant entity selectors.
- **Bidirectional M2M Tunnel (`local_push`):** Outbound WebSocket tunnel from Home Assistant to MIMIR Core — zero open inbound ports and no Home Assistant Cloud required.
- **Assist Conversation Agent:** Registers `conversation.mimir_orchestrator` for voice and text commands backed by MIMIR's long-term memory and live telemetry.
- **Native Sensors & Controls:** Provides status, energy recommendation, and maintenance sensors plus an instant sync button.

## Installation via HACS

1. Open **HACS** in Home Assistant.
2. Open the three-dots menu in the top right and select **Custom repositories**.
3. Add this repository URL with category **Integration**.
4. Search for **MIMIR Orchestrator**, click **Download**, and restart Home Assistant.
5. Go to **Settings → Devices & Services → Add Integration** and select **MIMIR Orchestrator**.
