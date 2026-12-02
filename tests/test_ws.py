from pytest_homeassistant_custom_component.common import async_mock_service, MockConfigEntry
from homeassistant.setup import async_setup_component
from .test_voice_announce import _setup


async def test_devtools_execute_script(hass, hass_ws_client):
    e = MockConfigEntry(domain="google_translate", data={"language": "en", "tld": "com"})
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    assert await async_setup_component(hass, "websocket_api", {})
    await _setup(hass, chime=False, language="de")
    calls = async_mock_service(hass, "media_player", "play_media")
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "execute_script", "sequence": [
        {"action": "voice_announce.say", "data": {"message": "Test, eins, zwei, drei"}, "target": {}}]})
    msg = await ws.receive_json()
    print("WS:", msg)
    await ws.send_json({"id": 2, "type": "validate_config", "actions": [
        {"action": "voice_announce.say", "data": {"message": "Test, eins, zwei, drei"}}]})
    print("VAL:", await ws.receive_json())
