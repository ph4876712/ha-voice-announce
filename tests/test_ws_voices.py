from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from .test_voice_announce import _setup


async def test_card_editor_voice_query(hass, hass_ws_client):
    """Gleicher Aufruf wie im Karten-Editor (execute_script mit Antwort)."""
    e = MockConfigEntry(domain="google_translate", data={"language": "en", "tld": "com"})
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    assert await async_setup_component(hass, "websocket_api", {})
    await _setup(hass, chime=False)
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "execute_script", "sequence": [
        {"action": "voice_announce.list_voices", "response_variable": "r"},
        {"stop": "ok", "response_variable": "r"}]})
    msg = await ws.receive_json()
    assert msg["success"], msg
    assert "languages" in msg["result"]["response"]
