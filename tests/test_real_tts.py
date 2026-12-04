import pytest
from pytest_homeassistant_custom_component.common import async_mock_service, MockConfigEntry
from homeassistant.helpers.script import Script
from .test_voice_announce import _setup, DOMAIN


@pytest.mark.parametrize("lang,expected", [(None, "cache=true"), ("de", "language=de"), ("de_DE", "language=de"), ("de-DE", "language=de")])
async def test_say_google_language_variants(hass, lang, expected):
    e = MockConfigEntry(domain="google_translate", data={"language": "en", "tld": "com"})
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    await _setup(hass, chime=False, **({"language": lang} if lang else {}))
    calls = async_mock_service(hass, "media_player", "play_media")
    s = Script(hass, [{"action": "voice_announce.say", "data": {"message": "Test, eins, zwei, drei"}}], "t", DOMAIN)
    await s.async_run(context=None)
    assert expected + "&" in calls[0].data["media_content_id"] or calls[0].data["media_content_id"].endswith(expected)


async def test_voice_falls_back_when_engine_has_no_voices(hass):
    """Google kennt keine Stimmen -> Ansage trotzdem, ohne Stimme."""
    e = MockConfigEntry(domain="google_translate", data={"language": "en", "tld": "com"})
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    await _setup(hass, chime=False, language="de", voice="de_DE-kerstin-low")
    calls = async_mock_service(hass, "media_player", "play_media")
    await hass.services.async_call(DOMAIN, "say", {"message": "Hallo"}, blocking=True)
    assert "language=de" in calls[0].data["media_content_id"]
    assert "voice" not in calls[0].data["media_content_id"]
    assert "preferred_format" in calls[0].data["media_content_id"]


async def test_voice_passed_when_supported(hass):
    from unittest.mock import patch
    await _setup(hass, chime=False, tts_engine="tts.piper", voice="de_DE-kerstin-low")
    calls = async_mock_service(hass, "media_player", "play_media")
    with patch("homeassistant.components.tts.media_source.generate_media_source_id", return_value="media-source://tts/x") as gen:
        await hass.services.async_call(DOMAIN, "say", {"message": "Hallo", "voice": "de_DE-thorsten-medium"}, blocking=True)
    assert gen.call_args.kwargs["options"]["voice"] == "de_DE-thorsten-medium"
    assert gen.call_args.kwargs["options"]["preferred_format"] == "mp3"


async def test_list_voices_google(hass):
    e = MockConfigEntry(domain="google_translate", data={"language": "en", "tld": "com"})
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    await _setup(hass, chime=False)
    engine = hass.states.async_entity_ids("tts")[0]
    resp = await hass.services.async_call(DOMAIN, "list_voices", {"tts_engine": engine}, blocking=True, return_response=True)
    assert resp["engine"] == engine
    assert "de" in resp["languages"]


