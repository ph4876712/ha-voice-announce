"""Tests for Voice Announce."""
from unittest.mock import patch

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service, async_capture_events
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component

from custom_components.voice_announce import audio
import homeassistant.components.tts.media_source  # noqa: F401  (damit patch() greift)
from custom_components.voice_announce.const import DOMAIN, EVENT_SENT

SPK = ["media_player.kuche", "media_player.buro"]


async def _setup(hass: HomeAssistant, **opts):
    await async_setup_component(hass, "http", {"http": {}})
    hass.config.internal_url = "http://192.168.1.10:8123"
    hass.config.components.add("frontend")  # hass_frontend ist im Test nicht installiert
    hass.config.components.add("panel_custom")
    for e in SPK + ["media_player.wohnzimmer"]:
        hass.states.async_set(e, "idle")
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={"default_targets": SPK, "volume": 30, "chime": True, **opts})
    entry.add_to_hass(hass)
    with patch("custom_components.voice_announce.add_extra_js_url"):
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_config_flow(hass):
    hass.config.components.add("frontend")
    hass.config.components.add("panel_custom")
    with patch("custom_components.voice_announce.async_setup", return_value=True), \
         patch("custom_components.voice_announce.async_setup_entry", return_value=True):
        r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        assert r["type"] == "form"
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"default_targets": SPK, "volume": 40, "chime": False, "sidebar_panel": True})
        assert r["type"] == "create_entry"
        assert r["options"]["presets"]  # Standard-Schnelltasten vorhanden
        assert r["options"]["volume"] == 40


async def test_say_with_chime(hass):
    await _setup(hass, tts_engine="tts.piper", language="de_DE")
    calls = async_mock_service(hass, "media_player", "play_media")
    events = async_capture_events(hass, EVENT_SENT)
    with patch("custom_components.voice_announce.announcer.asyncio.sleep") as sleep, \
         patch("homeassistant.components.tts.media_source.generate_media_source_id", return_value="media-source://tts/tts.piper?message=Hallo") as gen:
        await hass.services.async_call(DOMAIN, "say", {"message": "Hallo", "entity_id": "media_player.kuche", "volume": 55}, blocking=True)
    assert gen.call_args.kwargs["engine"] == "tts.piper"
    assert gen.call_args.kwargs["language"] == "de_DE"
    assert len(calls) == 2  # Gong + Ansage
    assert calls[0].data["media_content_id"].startswith("http://192.168.1.10:8123/api/voice_announce/clip/")
    assert calls[1].data["media_content_id"] == "media-source://tts/tts.piper?message=Hallo"
    assert calls[1].data["announce"] is True
    assert calls[1].data["extra"] == {"volume": 55}
    assert calls[1].data["entity_id"] == ["media_player.kuche"]
    sleep.assert_called_once()
    await hass.async_block_till_done()
    assert events and events[0].data["kind"] == "tts"


async def test_say_without_chime_uses_defaults(hass):
    await _setup(hass, chime=False)
    hass.states.async_set("tts.piper", "unknown")
    calls = async_mock_service(hass, "media_player", "play_media")
    with patch("homeassistant.components.tts.media_source.generate_media_source_id", return_value="media-source://tts/x") as gen:
        await hass.services.async_call(DOMAIN, "say", {"message": "Hi"}, blocking=True)
    assert gen.call_args.kwargs["engine"] == "tts.piper"
    assert len(calls) == 1
    assert calls[0].data["entity_id"] == SPK
    assert calls[0].data["extra"] == {"volume": 30}


async def test_upload_merges_chime_and_serves_clip(hass, hass_client, hass_client_no_auth):
    await _setup(hass)
    calls = async_mock_service(hass, "media_player", "play_media")
    client = await hass_client()
    voice = audio.build_wav(b"\x00\x10" * 24000, 24000)
    resp = await client.post("/api/voice_announce/upload?entity_id=media_player.buro&volume=20&source=test",
                             data=voice, headers={"Content-Type": "audio/wav"})
    assert resp.status == 200, await resp.text()
    assert len(calls) == 1  # Gong eingebettet -> nur ein Clip
    url = calls[0].data["media_content_id"]
    assert calls[0].data["extra"] == {"volume": 20}
    path = url.split(":8123", 1)[1]
    assert "authSig=" in path  # signierte, ablaufende URL fuer die Lautsprecher
    # Signierte URL funktioniert ohne Auth-Header (so ruft Sonos ab)
    anon = await hass_client_no_auth()
    r = await anon.get(path)
    assert r.status == 200
    body = await r.read()
    assert body[:3] == b"ID3" or body[0] == 0xFF  # nach MP3 umgewandelt
    assert _p(url).endswith(".mp3")
    assert len(body) > 25000  # ~2,2 s bei 128 kbit/s
    # ohne Signatur: kein Zugriff
    r = await anon.get(_p(url))
    assert r.status == 401
    r = await client.get("/api/voice_announce/clip/doesnotexist.wav")
    assert r.status == 404

    # replay_last
    await hass.services.async_call(DOMAIN, "replay_last", {"entity_id": "media_player.kuche"}, blocking=True)
    assert _p(calls[-1].data["media_content_id"]) == _p(url)
    assert "authSig=" in calls[-1].data["media_content_id"]  # frisch signiert


def _p(url: str) -> str:
    """Path of a (signed) URL without host and query."""
    from urllib.parse import urlsplit

    return urlsplit(url).path


async def test_upload_requires_auth(hass, hass_client_no_auth):
    await _setup(hass)
    client = await hass_client_no_auth()
    r = await client.post("/api/voice_announce/upload", data=b"x")
    assert r.status == 401


async def test_clip_needs_signature(hass, hass_client_no_auth):
    await _setup(hass)
    ann = hass.data[DOMAIN]
    token = ann.clips.add(b"RIFFxxxxWAVE", "audio/wav", "wav")
    client = await hass_client_no_auth()
    r = await client.get(f"/api/voice_announce/clip/{token}.wav")
    assert r.status == 401  # Token allein reicht nicht
    r = await client.get(ann.clip_path(token))
    assert r.status == 200
    assert r.headers["Content-Type"] == "audio/wav"


async def test_signed_clip_url_expires(hass, hass_client_no_auth):
    from datetime import timedelta
    from unittest.mock import patch as _patch

    await _setup(hass)
    ann = hass.data[DOMAIN]
    token = ann.clips.add(b"RIFFxxxxWAVE", "audio/wav", "wav")
    with _patch("custom_components.voice_announce.announcer.CLIP_URL_VALIDITY", timedelta(seconds=-1)):
        expired = ann.clip_path(token)
    client = await hass_client_no_auth()
    assert (await client.get(expired)).status == 401


async def test_m4a_upload_plays_separate_chime(hass, hass_client):
    await _setup(hass)
    calls = async_mock_service(hass, "media_player", "play_media")
    client = await hass_client()
    with patch("custom_components.voice_announce.announcer.asyncio.sleep"):
        r = await client.post("/api/voice_announce/upload", data=b"\x00\x00\x00\x20ftypM4A " + b"\x00" * 100,
                              headers={"Content-Type": "audio/x-m4a"})
    assert r.status == 200
    assert len(calls) == 2
    assert _p(calls[1].data["media_content_id"]).endswith(".m4a")


async def test_real_m4a_converted_to_mp3(hass, hass_client):
    import subprocess, tempfile, os
    await _setup(hass, chime=True)
    calls = async_mock_service(hass, "media_player", "play_media")
    path = tempfile.mktemp(suffix=".m4a")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5",
                    "-c:a", "aac", path], check=True)
    data = open(path, "rb").read(); os.remove(path)
    client = await hass_client()
    with patch("custom_components.voice_announce.announcer.asyncio.sleep"):
        r = await client.post("/api/voice_announce/upload", data=data, headers={"Content-Type": "audio/mp4"})
    assert r.status == 200, await r.text()
    assert len(calls) == 1  # Gong + Stimme in EINER MP3
    assert _p(calls[0].data["media_content_id"]).endswith(".mp3")


async def test_fragmented_ios_mp4(hass, hass_client):
    """iOS-MediaRecorder liefert fragmentiertes MP4 - muss trotzdem zu einer MP3 werden."""
    import subprocess, tempfile, os
    await _setup(hass, chime=True)
    calls = async_mock_service(hass, "media_player", "play_media")
    path = tempfile.mktemp(suffix=".mp4")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=2.6",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "frag_keyframe+empty_moov+default_base_moof",
                    "-f", "mp4", path], check=True)
    data = open(path, "rb").read(); os.remove(path)
    client = await hass_client()
    r = await client.post("/api/voice_announce/upload?entity_id=media_player.wohnzimmer", data=data,
                          headers={"Content-Type": "audio/mp4"})
    assert r.status == 200, await r.text()
    assert len(calls) == 1
    url = calls[0].data["media_content_id"]
    assert _p(url).endswith(".mp3")
    body = await (await client.get(url.split(":8123", 1)[1])).read()
    # Dauer pruefen: Gong (~1.85 s) + Stimme (~2.6 s)
    p = tempfile.mktemp(suffix=".mp3"); open(p, "wb").write(body)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                               capture_output=True, text=True).stdout.strip()); os.remove(p)
    assert 3.4 < dur < 4.6, dur  # Gong ~1,15 s + Stimme ~2,6 s


async def _upload_generated(hass, hass_client, lavfi: str):
    import subprocess, tempfile, os
    path = tempfile.mktemp(suffix=".mp4")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", lavfi, "-c:a", "aac",
                    "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", path], check=True)
    data = open(path, "rb").read(); os.remove(path)
    client = await hass_client()
    r = await client.post("/api/voice_announce/upload", data=data, headers={"Content-Type": "audio/mp4"})
    assert r.status == 200, await r.text()
    return await r.json(), client


async def test_level_quiet_voice_gets_gain(hass, hass_client):
    await _setup(hass, chime=False)
    async_mock_service(hass, "media_player", "play_media")
    info, client = await _upload_generated(hass, hass_client, "sine=frequency=300:duration=2,volume=0.05")
    assert -55 < info["mean_volume"] < -20, info
    assert 1.5 < info["duration"] < 2.5, info
    assert 10 <= info["gain_db"] <= 30, info
    assert info["url"].startswith("/api/voice_announce/clip/") and _p(info["url"]).endswith(".mp3")
    assert "authSig=" in info["url"] and "clip" not in info
    r = await client.get(info["url"])
    assert r.status == 200


async def test_level_silence_not_amplified(hass, hass_client):
    await _setup(hass, chime=False)
    async_mock_service(hass, "media_player", "play_media")
    info, _ = await _upload_generated(hass, hass_client, "anullsrc=r=48000:cl=mono:d=2")
    assert info["mean_volume"] < -55, info
    assert info["gain_db"] == 0, info


async def test_quiet_voice_with_pauses_is_amplified(hass, hass_client):
    """Wie auf dem iPhone ohne AGC: Spitze ~-31 dB, Mittel < -55 dB durch Pausen -> trotzdem verstaerken."""
    await _setup(hass, chime=False)
    async_mock_service(hass, "media_player", "play_media")
    lavfi = "sine=frequency=300:duration=4,volume='if(lt(mod(t,2),0.4),0.1,0)':eval=frame"
    info, _ = await _upload_generated(hass, hass_client, lavfi)
    assert info["mean_volume"] < -45 and -40 < info["max_volume"] < -20, info
    assert info["gain_db"] >= 20, info


async def test_expected_duration_reported(hass, hass_client):
    await _setup(hass, chime=False)
    async_mock_service(hass, "media_player", "play_media")
    import subprocess, tempfile, os
    path = tempfile.mktemp(suffix=".mp4")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=3",
                    "-c:a", "aac", "-f", "mp4", path], check=True)
    data = open(path, "rb").read(); os.remove(path)
    client = await hass_client()
    r = await client.post("/api/voice_announce/upload?duration=3.0", data=data, headers={"Content-Type": "audio/mp4"})
    info = await r.json()
    assert 2.8 < info["duration"] < 3.2, info


async def test_sidebar_panel_registered_and_removed(hass):
    with patch("custom_components.voice_announce.panel_custom.async_register_panel") as reg, \
         patch("custom_components.voice_announce.async_remove_panel") as rem:
        entry = await _setup(hass, sidebar_panel=True, presets=["Essen ist fertig!", " ", "Komme gleich"])
        assert reg.call_args.kwargs["config"]["card"]["presets"] == ["Essen ist fertig!", "Komme gleich"]
        assert reg.call_args.kwargs["frontend_url_path"] == "durchsage"
        assert reg.call_args.kwargs["webcomponent_name"] == "voice-announce-panel"
        assert reg.call_args.kwargs["sidebar_icon"] == "mdi:bullhorn"
        assert await hass.config_entries.async_unload(entry.entry_id)
        rem.assert_called_once()


async def test_no_panel_without_option(hass):
    with patch("custom_components.voice_announce.panel_custom.async_register_panel") as reg:
        await _setup(hass)
        reg.assert_not_called()



async def test_unknown_speaker_is_reported(hass):
    import pytest
    from homeassistant.exceptions import HomeAssistantError
    await _setup(hass, chime=False, tts_engine="tts.piper")
    async_mock_service(hass, "media_player", "play_media")
    with pytest.raises(HomeAssistantError, match="Unbekannter Lautsprecher: media_player.gibtsnicht"):
        await hass.services.async_call(
            DOMAIN, "play", {"media_content_id": "media-source://x", "entity_id": "media_player.gibtsnicht"}, blocking=True
        )


def test_all_chimes_render():
    for name in audio.CHIMES:
        pcm = audio.chime_pcm(24000, 1, name)
        dur = audio.chime_duration(24000, name)
        assert 0.5 < dur < 3.0, name
        assert len(pcm) == round(dur * 24000) * 2
        assert max(abs(int.from_bytes(pcm[i:i + 2], "little", signed=True)) for i in range(0, len(pcm), 2)) > 20000
    # unbekannter Name faellt auf Standard zurueck
    assert audio.chime_pcm(24000, 1, "gibtsnicht") == audio.chime_pcm(24000, 1, "sanft")


async def _chime_of(hass, calls, idx=0):
    """Clip-Bytes des Gongs aus einem play_media-Aufruf holen."""
    announcer = hass.data[DOMAIN]
    token = calls[idx].data["media_content_id"].rsplit("/", 1)[1].split(".")[0]
    return announcer.clips.get(token).data


async def test_chime_sound_per_call_and_per_kind(hass):
    await _setup(hass, tts_engine="tts.piper", chime_sound_text="glocke", chime_sound_voice="sanft")
    announcer = hass.data[DOMAIN]
    calls = async_mock_service(hass, "media_player", "play_media")
    with patch("custom_components.voice_announce.announcer.asyncio.sleep") as sleep, \
         patch("homeassistant.components.tts.media_source.generate_media_source_id", return_value="media-source://tts/x"):
        await hass.services.async_call(DOMAIN, "say", {"message": "a"}, blocking=True)
        await hass.services.async_call(DOMAIN, "say", {"message": "b", "chime_sound": "aufmerksam"}, blocking=True)
        await hass.services.async_call(DOMAIN, "say", {"message": "c", "chime_sound": "none"}, blocking=True)
    assert len(calls) == 5  # 2 + 2 + 1
    glocke = calls[0].data["media_content_id"]
    warn = calls[2].data["media_content_id"]
    assert glocke != warn
    assert announcer._chime_tokens["glocke"] in _p(glocke) and "authSig=" in glocke
    assert "aufmerksam" in announcer._chime_tokens
    # Pausen entsprechen der Gong-Laenge
    assert sleep.call_args_list[0].args[0] > sleep.call_args_list[1].args[0]
    assert calls[4].data["media_content_id"] == "media-source://tts/x"
    assert announcer._chime(None, None, "voice") == "sanft"
    assert announcer._chime(None, None, "text") == "glocke"
    assert announcer._chime(False, "glocke") is None


async def test_play_chime_service(hass):
    await _setup(hass)
    calls = async_mock_service(hass, "media_player", "play_media")
    await hass.services.async_call(DOMAIN, "play_chime", {"chime_sound": "ding_dong", "entity_id": "media_player.kuche"}, blocking=True)
    assert len(calls) == 1 and calls[0].data["announce"] is True


async def test_options_flow_has_chime_select(hass):
    entry = await _setup(hass)
    r = await hass.config_entries.options.async_init(entry.entry_id)
    keys = [str(k) for k in r["data_schema"].schema]
    assert "chime_sound_voice" in keys and "chime_sound_text" in keys


async def _registry_setup(hass):
    """Zwei Sonos + ein Skript mit Label 'durchsage', Kueche im Bereich 'kueche', Buero an einem Geraet."""
    from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er, label_registry as lr
    from pytest_homeassistant_custom_component.common import MockConfigEntry as MCE

    label = lr.async_get(hass).async_create("Durchsage").label_id
    area = ar.async_get(hass).async_create("Küche").id
    src = MCE(domain="sonos"); src.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(config_entry_id=src.entry_id, identifiers={("sonos", "buero")})
    ent = er.async_get(hass)
    k = ent.async_get_or_create("media_player", "sonos", "k", suggested_object_id="eg_kueche")
    b = ent.async_get_or_create("media_player", "sonos", "b", suggested_object_id="og_buero", device_id=dev.id)
    s = ent.async_get_or_create("script", "script", "s", suggested_object_id="sonos_party")
    ent.async_update_entity(k.entity_id, labels={label}, area_id=area)
    ent.async_update_entity(b.entity_id, labels={label})
    ent.async_update_entity(s.entity_id, labels={label})
    hass.states.async_set("script.sonos_party", "off")
    hass.states.async_set("media_player.eg_kueche", "idle")
    hass.states.async_set("media_player.og_buero", "idle")
    return label, area, dev.id


async def test_target_label_area_device(hass):
    await _setup(hass, chime=False, tts_engine="tts.piper", default_targets=["media_player.wohnzimmer"])
    label, area, dev = await _registry_setup(hass)
    calls = async_mock_service(hass, "media_player", "play_media")
    with patch("homeassistant.components.tts.media_source.generate_media_source_id", return_value="media-source://tts/x"):
        await hass.services.async_call(DOMAIN, "say", {"message": "a"}, target={"label_id": label}, blocking=True)
        await hass.services.async_call(DOMAIN, "say", {"message": "b"}, target={"area_id": area}, blocking=True)
        await hass.services.async_call(DOMAIN, "say", {"message": "c"}, target={"device_id": dev}, blocking=True)
        await hass.services.async_call(DOMAIN, "say", {"message": "d", "entity_id": "media_player.kuche"}, blocking=True)
        await hass.services.async_call(DOMAIN, "say", {"message": "e"}, blocking=True)
        await hass.services.async_call(DOMAIN, "say", {"message": "f"},
                                       target={"entity_id": "media_player.wohnzimmer", "label_id": label}, blocking=True)
    got = [c.data["entity_id"] for c in calls]
    assert got[0] == ["media_player.eg_kueche", "media_player.og_buero"]  # Skript mit Label ignoriert
    assert got[1] == ["media_player.eg_kueche"]
    assert got[2] == ["media_player.og_buero"]
    assert got[3] == ["media_player.kuche"]
    assert got[4] == ["media_player.wohnzimmer"]  # ohne Ziel: Standard
    assert got[5] == ["media_player.wohnzimmer", "media_player.eg_kueche", "media_player.og_buero"]


async def test_target_label_without_speakers_fails(hass):
    import pytest
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.helpers import label_registry as lr

    await _setup(hass, chime=False)
    empty = lr.async_get(hass).async_create("Leer").label_id
    calls = async_mock_service(hass, "media_player", "play_media")
    with pytest.raises(HomeAssistantError, match="Keine Lautsprecher"):
        await hass.services.async_call(DOMAIN, "replay_last", {}, target={"label_id": empty}, blocking=True)
    assert not calls


async def test_upload_with_label(hass, hass_client):
    await _setup(hass, chime=False)
    label, _, _ = await _registry_setup(hass)
    calls = async_mock_service(hass, "media_player", "play_media")
    client = await hass_client()
    wav = audio.build_wav(b"\x00\x10" * 24000, 24000)
    r = await client.post(f"/api/voice_announce/upload?label_id={label}", data=wav, headers={"Content-Type": "audio/wav"})
    assert r.status == 200, await r.text()
    assert calls[-1].data["entity_id"] == ["media_player.eg_kueche", "media_player.og_buero"]


async def test_event_has_no_clip_address(hass, hass_client):
    await _setup(hass)
    async_mock_service(hass, "media_player", "play_media")
    events = []
    hass.bus.async_listen("voice_announce_sent", lambda e: events.append(e))
    client = await hass_client()
    wav = audio.build_wav(b"\x00\x10" * 24000, 24000)
    r = await client.post("/api/voice_announce/upload", data=wav, headers={"Content-Type": "audio/wav"})
    assert r.status == 200
    await hass.async_block_till_done()
    assert events and "url" not in events[0].data and "clip" not in events[0].data


async def test_no_blocking_calls_in_event_loop(hass, hass_client):
    """Temp-Dateien und Gong-Synthese laufen im Executor."""
    from unittest.mock import patch as _patch
    import tempfile

    await _setup(hass)
    ann = hass.data[DOMAIN]
    loop_thread = __import__("threading").get_ident()
    seen = []
    real_mkstemp = tempfile.mkstemp
    real_synth = audio._synth

    def spy_mkstemp(*a, **k):
        seen.append(("mkstemp", __import__("threading").get_ident() == loop_thread))
        return real_mkstemp(*a, **k)

    def spy_synth(*a, **k):
        seen.append(("synth", __import__("threading").get_ident() == loop_thread))
        return real_synth(*a, **k)

    audio.chime_pcm.cache_clear()
    with _patch("tempfile.mkstemp", spy_mkstemp), _patch.object(audio, "_synth", spy_synth):
        async_mock_service(hass, "media_player", "play_media")
        ann._chime_tokens.clear()
        await ann._chime_token("glocke")
        await ann._convert(audio.build_wav(b"\x00\x10" * 2400, 24000), with_chime="drei_ton", normalize=True)
        # Fallback ohne ffmpeg: Gong vor WAV schneiden
        with _patch.object(type(ann), "_convert", return_value=(None, {})):
            await ann.play_clip(audio.build_wav(b"\x00\x10" * 2400, 24000), "audio/wav", chime_sound="hauch")
    assert seen, "nichts beobachtet"
    assert not [s for s in seen if s[1]], f"im Event-Loop: {seen}"


def _sine_mp3(seconds: float = 1.0) -> bytes:
    import subprocess
    return subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
         "-ar", "22050", "-ac", "1", "-f", "mp3", "pipe:1"],
        check=True, capture_output=True,
    ).stdout


def _mp3_duration(data: bytes) -> float:
    import subprocess, tempfile
    with tempfile.NamedTemporaryFile(suffix=".mp3") as f:
        f.write(data)
        f.flush()
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f.name],
            check=True, capture_output=True, text=True,
        ).stdout
    return float(out.strip())


async def test_say_merges_tts_and_chime_into_one_clip(hass):
    """HVA-22: Gong + Pause + Ansage als EIN Clip, keine Luecke beim Abholen."""
    await _setup(hass, tts_engine="tts.piper", chime_sound_text="ding_dong", chime_pause_ms=500)
    announcer = hass.data[DOMAIN]
    calls = async_mock_service(hass, "media_player", "play_media")
    events = async_capture_events(hass, EVENT_SENT)
    with patch("custom_components.voice_announce.announcer.asyncio.sleep") as sleep, \
         patch("homeassistant.components.tts.media_source.generate_media_source_id", return_value="media-source://tts/x"), \
         patch("homeassistant.components.tts.async_get_media_source_audio", return_value=("mp3", _sine_mp3(1.0))):
        await hass.services.async_call(DOMAIN, "say", {"message": "Hallo", "volume": 20}, blocking=True)
    assert len(calls) == 1  # nur noch ein Clip
    url = calls[0].data["media_content_id"]
    assert url.startswith("http://192.168.1.10:8123/api/voice_announce/clip/") and _p(url).endswith(".mp3")
    assert "authSig=" in url  # auch der zusammengefuegte Clip nur ueber signierten Link
    assert calls[0].data["extra"] == {"volume": 20}
    sleep.assert_not_called()
    token = _p(url).rsplit("/", 1)[1].split(".")[0]
    dur = _mp3_duration(announcer.clips.get(token).data)
    expected = audio.chime_duration(24000, "ding_dong") + 0.5 + 1.0
    assert abs(dur - expected) < 0.15, (dur, expected)
    await hass.async_block_till_done()
    assert events[0].data["merged"] is True


async def test_say_falls_back_to_separate_chime_with_configured_pause(hass):
    await _setup(hass, tts_engine="tts.piper", chime_pause_ms=0)
    calls = async_mock_service(hass, "media_player", "play_media")
    with patch("custom_components.voice_announce.announcer.asyncio.sleep") as sleep, \
         patch("homeassistant.components.tts.media_source.generate_media_source_id", return_value="media-source://tts/x"), \
         patch("homeassistant.components.tts.async_get_media_source_audio", side_effect=HomeAssistantError("down")):
        await hass.services.async_call(DOMAIN, "say", {"message": "Hallo"}, blocking=True)
    assert len(calls) == 2
    assert calls[1].data["media_content_id"] == "media-source://tts/x"
    assert abs(sleep.call_args.args[0] - audio.chime_duration(24000, audio.DEFAULT_CHIME_SOUND)) < 0.01


async def test_say_without_chime_is_not_merged(hass):
    await _setup(hass, tts_engine="tts.piper", chime=False)
    calls = async_mock_service(hass, "media_player", "play_media")
    with patch("homeassistant.components.tts.media_source.generate_media_source_id", return_value="media-source://tts/x"), \
         patch("homeassistant.components.tts.async_get_media_source_audio") as fetch:
        await hass.services.async_call(DOMAIN, "say", {"message": "Hallo"}, blocking=True)
    fetch.assert_not_called()
    assert len(calls) == 1 and calls[0].data["media_content_id"] == "media-source://tts/x"


PIPER = {"engine": "tts.piper", "languages": ["de_DE"], "voices": {"de_DE": [
    {"id": "de_DE-kerstin-low", "name": "Kerstin"}, {"id": "de_DE-thorsten-medium", "name": "Thorsten"}]}}


async def _voices_by_engine(hass, engine, language=None):
    if engine == "tts.piper":
        return PIPER
    raise Exception("keine Stimmen")


def _keys(r):
    return [str(k) for k in r["data_schema"].schema]


async def test_voice_step_follows_engine_choice(hass):
    """Engine waehlen -> direkt im naechsten Schritt deren Stimmen, ohne Speichern und neu Oeffnen."""
    from homeassistant.helpers import selector as sel

    entry = await _setup(hass, tts_engine="tts.google_translate_de", language="de")
    with patch("custom_components.voice_announce.announcer.async_list_voices", side_effect=_voices_by_engine):
        r = await hass.config_entries.options.async_init(entry.entry_id)
        assert r["step_id"] == "init" and "voice" not in _keys(r)
        r = await hass.config_entries.options.async_configure(
            r["flow_id"], {**entry.options, "tts_engine": "tts.piper", "language": "de_DE"})
        assert r["type"] == "form" and r["step_id"] == "voice"
        field = [k for k in r["data_schema"].schema if str(k) == "voice"][0]
        assert isinstance(r["data_schema"].schema[field], sel.SelectSelector)
        opts = [o["value"] for o in r["data_schema"].schema[field].config["options"]]
        assert opts == ["de_DE-kerstin-low", "de_DE-thorsten-medium"]
        assert field.description["suggested_value"] is None  # Engine gewechselt: keine Altstimme
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"voice": "de_DE-thorsten-medium"})
    assert r["type"] == "create_entry"
    assert entry.options["tts_engine"] == "tts.piper" and entry.options["voice"] == "de_DE-thorsten-medium"


async def test_engine_without_voices_saves_directly(hass):
    entry = await _setup(hass, tts_engine="tts.piper", voice="de_DE-kerstin-low")
    with patch("custom_components.voice_announce.announcer.async_list_voices", side_effect=_voices_by_engine):
        r = await hass.config_entries.options.async_init(entry.entry_id)
        r = await hass.config_entries.options.async_configure(
            r["flow_id"], {**{k: v for k, v in entry.options.items() if k != "voice"},
                           "tts_engine": "tts.google_translate_de"})
    assert r["type"] == "create_entry"  # kein Stimmen-Schritt bei Google
    assert "voice" not in entry.options


async def test_same_engine_voice_in_same_window(hass):
    """Engine bleibt gleich: Sprecher direkt im Optionsfenster waehlen, OK speichert sofort."""
    from homeassistant.helpers import selector as sel

    entry = await _setup(hass, tts_engine="tts.piper", language="de_DE", voice="de_DE-kerstin-low")
    with patch("custom_components.voice_announce.announcer.async_list_voices", side_effect=_voices_by_engine):
        r = await hass.config_entries.options.async_init(entry.entry_id)
        field = [k for k in r["data_schema"].schema if str(k) == "voice"][0]
        assert isinstance(r["data_schema"].schema[field], sel.SelectSelector)
        assert field.description["suggested_value"] == "de_DE-kerstin-low"
        r = await hass.config_entries.options.async_configure(
            r["flow_id"], {**entry.options, "voice": "de_DE-thorsten-medium"})
        assert r["type"] == "create_entry"  # kein zweiter Schritt
        assert entry.options["voice"] == "de_DE-thorsten-medium"
        # Leeren im selben Fenster -> Standardstimme
        r = await hass.config_entries.options.async_init(entry.entry_id)
        r = await hass.config_entries.options.async_configure(
            r["flow_id"], {k: v for k, v in entry.options.items() if k != "voice"})
    assert r["type"] == "create_entry" and "voice" not in entry.options


async def test_engine_change_ignores_old_window_voice_and_shows_name(hass):
    hass.states.async_set("tts.piper", "unknown", {"friendly_name": "Piper"})
    entry = await _setup(hass, tts_engine="tts.google_translate_de", language="de")
    with patch("custom_components.voice_announce.announcer.async_list_voices", side_effect=_voices_by_engine):
        r = await hass.config_entries.options.async_init(entry.entry_id)
        r = await hass.config_entries.options.async_configure(
            r["flow_id"], {**entry.options, "tts_engine": "tts.piper", "language": "de_DE"})
    assert r["step_id"] == "voice"
    assert r["description_placeholders"]["engine"] == "Piper"


async def test_upload_in_several_pieces_is_read_completely(hass, hass_client):
    """Body kommt in mehreren Stuecken (langsames WLAN, Proxy): alles muss ankommen."""
    import asyncio as _asyncio
    from unittest.mock import AsyncMock, patch as _patch

    await _setup(hass)
    wav = audio.build_wav(b"\x00\x10" * 24000 * 3, 24000)  # ~144 kB
    pieces = [wav[i:i + 10000] for i in range(0, len(wav), 10000)]

    async def slow_body():
        for p in pieces:
            yield p
            await _asyncio.sleep(0.01)  # Stuecke einzeln ankommen lassen

    play = AsyncMock(return_value={"ok": True})
    with _patch.object(type(hass.data[DOMAIN]), "play_clip", play):
        client = await hass_client()
        r = await client.post("/api/voice_announce/upload", data=slow_body(),
                              headers={"Content-Type": "audio/wav"})
    assert r.status == 200, await r.text()
    assert len(pieces) > 5
    assert play.call_args.args[0] == wav  # vollstaendig, nicht nur das erste Stueck


async def test_upload_too_large_is_rejected(hass, hass_client):
    import asyncio as _asyncio
    from unittest.mock import patch as _patch

    await _setup(hass)

    async def body():
        for _ in range(5):
            yield b"\x00" * 4000
            await _asyncio.sleep(0)

    with _patch("custom_components.voice_announce.http.MAX_UPLOAD_BYTES", 10000):
        client = await hass_client()
        r = await client.post("/api/voice_announce/upload", data=body(),
                              headers={"Content-Type": "audio/wav"})
    assert r.status == 413
