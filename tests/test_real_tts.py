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
