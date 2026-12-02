import pytest
from homeassistant.setup import async_setup_component
from .test_voice_announce import _setup

CASES = [
    {"message": "Test"},
    {"message": "Test", "volume": None},
    {"message": "Test", "entity_id": []},
    {"message": "Test", "chime": None},
    {"message": "Test", "language": ""},
    {"message": "Test", "tts_engine": ""},
    {"message": "Test", "volume": 0},
]

@pytest.mark.parametrize("data", CASES)
async def test_validate(hass, hass_ws_client, data):
    assert await async_setup_component(hass, "websocket_api", {})
    await _setup(hass, chime=False)
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "validate_config", "actions": [{"action": "voice_announce.say", "data": data}]})
    print("CASE", data, (await ws.receive_json())["result"])
