"""Core logic: hold clips in memory and play announcements on media players."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import timedelta
import logging
import re
import secrets
import time
from typing import Any

from homeassistant.components.http.auth import async_sign_path
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.network import NoURLAvailableError, get_url

from . import audio
from .const import (
    CLIP_TTL_SECONDS,
    CONF_CHIME,
    CONF_CHIME_PAUSE,
    CONF_CHIME_TEXT,
    CONF_CHIME_VOICE,
    CONF_DEFAULT_TARGETS,
    CONF_LANGUAGE,
    CONF_TTS_ENGINE,
    CONF_VOICE,
    CONF_VOLUME,
    DEFAULT_CHIME,
    DEFAULT_CHIME_PAUSE_MS,
    DEFAULT_VOLUME,
    EVENT_FAILED,
    EVENT_SENT,
    LAST_CLIP_TTL_SECONDS,
    URL_CLIP,
)

_LOGGER = logging.getLogger(__name__)

CHIME_RATE = 24000
CLIP_URL_VALIDITY = timedelta(minutes=5)  # signierte Clip-URLs laufen ab
TTS_FETCH_TIMEOUT = 20  # Sekunden, bis die TTS-Engine die Ansage geliefert haben muss
SILENT_PEAK_DB = -50.0  # Spitzenpegel darunter = praktisch keine Stimme
MAX_GAIN_DB = 30.0


def _write_temp(data: bytes, prefix: str, suffix: str = "") -> str:
    """Write data to a new temp file (runs in the executor) and return its path."""
    import os
    import tempfile

    fd, path = tempfile.mkstemp(prefix=prefix, suffix=suffix)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    return path


def _chime_temp(name: str) -> str:
    """Synthesize a chime and write it to a temp WAV (executor only)."""
    return _write_temp(audio.chime_wav(44100, name), "voice_announce_chime_", ".wav")


def _remove_file(path: str) -> None:
    try:
        import os

        os.remove(path)
    except OSError:
        pass


def _language_candidates(language: str | None) -> list[str | None]:
    """'de_DE' -> ['de_DE', 'de-DE', 'de-de', 'de', None]; None -> [None]."""
    if not language:
        return [None]
    base = language.replace("-", "_").split("_")[0].lower()
    candidates = [language, language.replace("_", "-"), language.replace("_", "-").lower(), base]
    if "_" not in language and "-" not in language:
        candidates.append(f"{base}_{base.upper()}")  # 'de' -> 'de_DE' fuer Piper
    seen: list[str | None] = []
    for c in candidates:
        if c not in seen:
            seen.append(c)
    seen.append(None)
    return seen


@dataclass
class Clip:
    data: bytes
    mime: str
    ext: str
    expires: float


class ClipStore:
    """Short-lived in-memory storage. Sonos fetches clips via an unguessable URL."""

    def __init__(self) -> None:
        self._clips: dict[str, Clip] = {}
        self.last_token: str | None = None

    def add(self, data: bytes, mime: str, ext: str, ttl: float = CLIP_TTL_SECONDS) -> str:
        self.cleanup()
        token = secrets.token_urlsafe(24)
        self._clips[token] = Clip(data, mime, ext, time.monotonic() + ttl)
        return token

    def get(self, token: str) -> Clip | None:
        clip = self._clips.get(token)
        if clip is None or clip.expires < time.monotonic():
            return None
        return clip

    def remember_last(self, token: str) -> None:
        clip = self._clips.get(token)
        if clip:
            clip.expires = max(clip.expires, time.monotonic() + LAST_CLIP_TTL_SECONDS)
            self.last_token = token

    def cleanup(self) -> None:
        now = time.monotonic()
        for token in [t for t, c in self._clips.items() if c.expires < now]:
            del self._clips[token]
        if self.last_token and self.last_token not in self._clips:
            self.last_token = None


class Announcer:
    """Plays text, recorded voice or media as Sonos announcements."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.clips = ClipStore()
        self._chime_tokens: dict[str, str] = {}
        self._lock = asyncio.Lock()

    # ---------- settings ----------
    @property
    def _opts(self) -> dict[str, Any]:
        return dict(self.entry.options)

    def _targets(self, targets: list[str] | None) -> list[str]:
        result = list(targets or self._opts.get(CONF_DEFAULT_TARGETS) or [])
        if not result:
            raise HomeAssistantError(
                "Keine Lautsprecher angegeben und keine Standard-Lautsprecher konfiguriert"
            )
        unknown = [e for e in result if self.hass.states.get(e) is None]
        if unknown:
            # HA ignoriert unbekannte Entitaeten stillschweigend -> lieber klar melden
            raise HomeAssistantError(f"Unbekannter Lautsprecher: {', '.join(unknown)}")
        return result

    def _volume(self, volume: int | None) -> int | None:
        if volume is None:
            volume = self._opts.get(CONF_VOLUME, DEFAULT_VOLUME)
        return None if volume is None else int(volume)

    def _pause(self) -> float:
        """Pause zwischen Gong und Ansage in Sekunden (Einstellung in ms)."""
        try:
            ms = float(self._opts.get(CONF_CHIME_PAUSE, DEFAULT_CHIME_PAUSE_MS))
        except (TypeError, ValueError):
            ms = DEFAULT_CHIME_PAUSE_MS
        return max(0.0, min(ms, 5000.0)) / 1000

    def _chime(self, chime: bool | None, sound: str | None = None, kind: str = "text") -> str | None:
        """Name des Gongs oder None (kein Gong)."""
        if sound == "none":
            return None
        if not (self._opts.get(CONF_CHIME, DEFAULT_CHIME) if chime is None else chime):
            return None
        if not sound:
            key = CONF_CHIME_VOICE if kind == "voice" else CONF_CHIME_TEXT
            sound = self._opts.get(key) or audio.DEFAULT_CHIME_SOUND
        if sound == "none":
            return None
        if sound not in audio.CHIMES:
            _LOGGER.warning("Unbekannter Gong '%s' - nehme '%s'", sound, audio.DEFAULT_CHIME_SOUND)
            sound = audio.DEFAULT_CHIME_SOUND
        return sound

    async def _chime_token(self, name: str) -> str:
        """Gong einmalig als MP3 (Fallback WAV) bereitstellen."""
        token = self._chime_tokens.get(name)
        if token and self.clips.get(token):
            return token
        wav = await self.hass.async_add_executor_job(audio.chime_wav, CHIME_RATE, name)
        mp3, _ = await self._convert(wav)
        if mp3 is not None:
            token = self.clips.add(mp3, "audio/mpeg", "mp3", ttl=10 * 365 * 24 * 3600)
        else:
            token = self.clips.add(wav, "audio/wav", "wav", ttl=10 * 365 * 24 * 3600)
        self._chime_tokens[name] = token
        return token

    async def preview_chime(self, name: str, targets: list[str] | None = None, volume: int | None = None) -> None:
        """Nur den Gong abspielen (zum Probehoeren)."""
        sound = self._chime(True, name)
        if sound is None:
            raise HomeAssistantError("Kein Gong gewaehlt")
        token = await self._chime_token(sound)
        await self._announce(self.clip_url(token), targets, volume, None,
                             {"kind": "chime", "source": "preview", "chime_sound": sound})

    def base_url(self) -> str:
        """URL under which the speakers can reach Home Assistant in the LAN."""
        try:
            return get_url(self.hass, allow_external=False, allow_cloud=False, prefer_external=False)
        except NoURLAvailableError:
            return get_url(self.hass, allow_cloud=False)

    def clip_path(self, token: str) -> str:
        """Signed, short-lived path to a clip (works without auth header, expires)."""
        clip = self.clips.get(token)
        ext = clip.ext if clip else "wav"
        return async_sign_path(
            self.hass,
            f"{URL_CLIP}/{token}.{ext}",
            CLIP_URL_VALIDITY,
            use_content_user=True,
        )

    def clip_url(self, token: str) -> str:
        """Absolute signed URL for the speakers - sign anew for every playback."""
        return f"{self.base_url()}{self.clip_path(token)}"

    # ---------- public API ----------
    async def say(
        self,
        message: str,
        targets: list[str] | None = None,
        volume: int | None = None,
        chime: bool | None = None,
        engine: str | None = None,
        language: str | None = None,
        source: str = "service",
        voice: str | None = None,
        chime_sound: str | None = None,
    ) -> None:
        from homeassistant.components.tts.media_source import generate_media_source_id

        engine = engine or self._opts.get(CONF_TTS_ENGINE)
        if not engine:
            engines = self.hass.states.async_entity_ids("tts")
            if not engines:
                raise HomeAssistantError("Keine TTS-Engine gefunden (z. B. Piper einrichten)")
            engine = engines[0]
        language = (language or self._opts.get(CONF_LANGUAGE) or "").strip() or None
        voice = (voice or self._opts.get(CONF_VOICE) or "").strip() or None
        media_id = None
        last_err: Exception | None = None
        used_voice = voice
        # Engines nutzen unterschiedliche Sprachcodes (Google: "de", Piper: "de_DE").
        # Deshalb mehrere Schreibweisen probieren, zuletzt die Standardsprache der Engine.
        # Eine Stimme wird nur mitgegeben, wenn gesetzt; kennt die Engine keine Stimmen
        # (z. B. Google), wird ohne Stimme angesagt statt abzubrechen.
        # Immer MP3 anfordern: Engines wie Piper liefern sonst WAV, das Sonos als
        # Durchsage nicht abspielt (Google liefert ohnehin MP3).
        mp3 = {"preferred_format": "mp3", "preferred_sample_rate": 44100, "preferred_sample_channels": 1}
        option_sets = ([{**mp3, "voice": voice}] if voice else []) + [mp3, None]
        for options in option_sets:
            for lang in _language_candidates(language):
                try:
                    media_id = generate_media_source_id(
                        self.hass, message, engine=engine, language=lang, options=options, cache=True
                    )
                    break
                except Exception as err:  # noqa: BLE001 - vol.Invalid oder HomeAssistantError
                    last_err = err
            if media_id is not None:
                if voice and (options is None or "voice" not in options):
                    used_voice = None
                    _LOGGER.warning("TTS-Engine %s unterstuetzt die Stimme '%s' nicht - Standardstimme", engine, voice)
                break
        if media_id is None:
            raise HomeAssistantError(f"TTS-Engine {engine} lehnt die Ansage ab: {last_err}")
        use_chime = self._chime(chime, chime_sound, "text")
        event_data = {"kind": "tts", "message": message, "source": source, "voice": used_voice}
        if use_chime:
            # Bevorzugt: Ansage vorab erzeugen und mit dem Gong zu EINER MP3 verbinden.
            # So gibt es keine Luecke, waehrend Sonos die Ansage erst abholt.
            merged = await self._merge_tts_with_chime(media_id, use_chime)
            if merged is not None:
                await self._announce(
                    self.clip_url(merged), targets, volume, None, {**event_data, "merged": True}
                )
                return
        await self._announce(
            media_id,
            targets,
            volume,
            separate_chime=use_chime,
            event_data=event_data,
        )

    async def _merge_tts_with_chime(self, media_id: str, chime: str) -> str | None:
        """TTS-Audio holen und mit Gong + Pause zu einem Clip verbinden. None = Fallback."""
        from homeassistant.components.tts import async_get_media_source_audio

        try:
            _, data = await asyncio.wait_for(
                async_get_media_source_audio(self.hass, media_id), timeout=TTS_FETCH_TIMEOUT
            )
        except Exception as err:  # noqa: BLE001 - Engine-Fehler, Timeout, Stream fehlt
            _LOGGER.warning("TTS-Ansage konnte nicht vorab erzeugt werden (%s) - Gong separat", err)
            return None
        if not data:
            return None
        mp3, _ = await self._convert(data, with_chime=chime, pause=self._pause())
        if mp3 is None:
            return None
        return self.clips.add(mp3, "audio/mpeg", "mp3")

    async def play_clip(
        self,
        raw: bytes,
        content_type: str | None,
        targets: list[str] | None = None,
        volume: int | None = None,
        chime: bool | None = None,
        source: str = "upload",
        expected_duration: float | None = None,
        chime_sound: str | None = None,
    ) -> dict[str, Any]:
        """Play an uploaded recording. Returns info about the stored clip."""
        ext, mime = audio.sniff_extension(raw, content_type)
        in_bytes, in_ext = len(raw), ext
        use_chime = self._chime(chime, chime_sound, "voice")
        separate_chime: str | None = None
        # Bevorzugt: Gong + Stimme mit ffmpeg zu EINER MP3 zusammenfuegen (ein Clip fuer Sonos)
        mp3, stats = await self._convert(raw, with_chime=use_chime, normalize=True, pause=self._pause())
        if mp3 is not None:
            raw, ext, mime = mp3, "mp3", "audio/mpeg"
        else:
            _LOGGER.warning("Aufnahme (%s, %s Bytes) wird ohne Umwandlung abgespielt", ext, len(raw))
            if use_chime:
                merged = await self.hass.async_add_executor_job(
                    audio.prepend_chime, raw, use_chime
                )
                if merged is not None:
                    raw, ext, mime = merged, "wav", "audio/wav"
                else:
                    separate_chime = use_chime
        token = self.clips.add(raw, mime, ext)
        self.clips.remember_last(token)
        info: dict[str, Any] = {
            "url": self.clip_path(token),
            "input": {"format": in_ext, "bytes": in_bytes},
            "output": {"format": ext, "bytes": len(raw)},
            **stats,
        }
        dur = stats.get("duration")
        if expected_duration and dur is not None and dur < expected_duration * 0.6:
            _LOGGER.warning(
                "Aufnahme abgeschnitten: Geraet meldet %.1f s, ffmpeg liest nur %.1f s (Format %s)",
                expected_duration, dur, in_ext,
            )
        if stats.get("max_volume") is not None and stats["max_volume"] < SILENT_PEAK_DB:
            _LOGGER.warning(
                "Aufnahme ist praktisch still (Spitze %s dB) - Mikrofon liefert kein Signal",
                stats["max_volume"],
            )
        await self._announce(
            self.clip_url(token),
            targets,
            volume,
            separate_chime=separate_chime,
            # Keine Clip-Adresse ins Event: wer Events liest, soll die Aufnahme nicht abrufen koennen
            event_data={"kind": "voice", "source": source, **{k: v for k, v in info.items() if k != "url"}},
        )
        return info

    async def play_media(
        self,
        media_content_id: str,
        targets: list[str] | None = None,
        volume: int | None = None,
        chime: bool | None = None,
        source: str = "service",
        chime_sound: str | None = None,
    ) -> None:
        await self._announce(
            media_content_id,
            targets,
            volume,
            separate_chime=self._chime(chime, chime_sound, "text"),
            event_data={"kind": "media", "media_content_id": media_content_id, "source": source},
        )

    async def replay_last(
        self, targets: list[str] | None = None, volume: int | None = None, source: str = "service"
    ) -> None:
        self.clips.cleanup()
        token = self.clips.last_token
        if not token:
            raise HomeAssistantError("Es gibt keine gespeicherte letzte Sprachnachricht")
        await self._announce(
            self.clip_url(token),
            targets,
            volume,
            separate_chime=None,
            event_data={"kind": "replay", "source": source},
        )

    # ---------- audio conversion ----------
    def _ffmpeg(self) -> str:
        try:
            from homeassistant.components.ffmpeg import get_ffmpeg_manager

            return get_ffmpeg_manager(self.hass).binary
        except Exception:  # noqa: BLE001 - ffmpeg-Integration nicht geladen
            return "ffmpeg"

    async def _run(self, *args: str) -> tuple[int, bytes, bytes]:
        proc = await asyncio.create_subprocess_exec(
            self._ffmpeg(), "-hide_banner", "-nostdin", *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(proc.communicate(), timeout=30)
        return proc.returncode or 0, out, err

    async def _measure(self, path: str) -> dict[str, Any]:
        """Mittleren und maximalen Pegel sowie Dauer der Aufnahme messen (ffmpeg volumedetect)."""
        _, _, err = await self._run("-i", path, "-af", "volumedetect", "-f", "null", "-")
        text = err.decode(errors="ignore")

        def num(pattern: str) -> float | None:
            m = re.search(pattern, text)
            return float(m.group(1)) if m else None

        dur = None
        times = re.findall(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", text)
        if times:
            h, mi, se = times[-1]
            dur = round(int(h) * 3600 + int(mi) * 60 + float(se), 2)
        return {
            "mean_volume": num(r"mean_volume:\s*(-?[\d.]+|-inf) dB") if "mean_volume: -inf" not in text else -99.0,
            "max_volume": num(r"max_volume:\s*(-?[\d.]+) dB") if "max_volume: -inf" not in text else -99.0,
            "duration": dur,
        }

    async def _convert(
        self, raw: bytes, with_chime: str | None = None, normalize: bool = False, pause: float = 0.0
    ) -> tuple[bytes | None, dict[str, Any]]:
        """Convert a recording to 44.1 kHz mono MP3 - the format every Sonos plays.

        - with_chime: put the built-in chime in front, so Sonos gets ONE clip
        - pause: seconds of silence between chime and voice
        - normalize: measure the level and raise the peak to about -1 dB, gain
          capped at +30 dB and never applied to a (nearly) silent recording, so
          background noise is not pumped up
        Returns (None, stats) if ffmpeg is missing or fails.
        """
        stats: dict[str, Any] = {}
        # Ueber Temp-Dateien statt Pipe: MP4 aus iOS hat den Index oft am Dateiende.
        # Anlegen, Schreiben und Loeschen laufen im Executor, nie im Event-Loop.
        path: str | None = None
        chime_path: str | None = None
        try:
            path = await self.hass.async_add_executor_job(_write_temp, raw, "voice_announce_")
            gain = 0.0
            if normalize:
                stats = await self._measure(path)
                max_v = stats.get("max_volume")
                if max_v is not None and max_v >= SILENT_PEAK_DB:
                    gain = max(0.0, min(MAX_GAIN_DB, -1.0 - max_v))
                stats["gain_db"] = round(gain, 1)
            voice = f"aresample=44100,aformat=sample_rates=44100:channel_layouts=mono,volume={gain}dB"
            cmd = ["-loglevel", "error", "-fflags", "+genpts"]
            if with_chime:
                chime_path = await self.hass.async_add_executor_job(
                    _chime_temp, with_chime
                )
                pad = f",apad=pad_dur={pause:.3f}" if pause > 0 else ""
                cmd += [
                    "-i", chime_path, "-i", path, "-filter_complex",
                    f"[0:a]aformat=sample_rates=44100:channel_layouts=mono{pad}[c];"
                    f"[1:a]{voice}[v];[c][v]concat=n=2:v=0:a=1[out]",
                    "-map", "[out]",
                ]
            else:
                cmd += ["-i", path, "-af", voice]
            cmd += ["-ar", "44100", "-ac", "1", "-b:a", "128k", "-f", "mp3", "pipe:1"]
            code, out, err = await self._run(*cmd)
        except (OSError, asyncio.TimeoutError) as exc:
            _LOGGER.warning("ffmpeg nicht nutzbar (%s): %s", self._ffmpeg(), exc)
            return None, stats
        finally:
            if path:
                await self.hass.async_add_executor_job(_remove_file, path)
            if chime_path:
                await self.hass.async_add_executor_job(_remove_file, chime_path)
        if code != 0 or not out:
            _LOGGER.warning("ffmpeg-Umwandlung fehlgeschlagen: %s", err.decode(errors="ignore")[:500])
            return None, stats
        _LOGGER.debug("Aufnahme umgewandelt: %s -> %s Bytes MP3, %s", len(raw), len(out), stats)
        return out, stats

    async def async_prepare(self) -> None:
        """Convert the configured chimes to MP3 once at startup."""
        for key in (CONF_CHIME_VOICE, CONF_CHIME_TEXT):
            name = self._opts.get(key) or audio.DEFAULT_CHIME_SOUND
            if name in audio.CHIMES:
                await self._chime_token(name)

    # ---------- playback ----------
    async def _announce(
        self,
        media_content_id: str,
        targets: list[str] | None,
        volume: int | None,
        separate_chime: str | None,
        event_data: dict[str, Any],
    ) -> None:
        entity_ids = self._targets(targets)
        vol = self._volume(volume)
        data = {**event_data, "entity_id": entity_ids, "volume": vol}
        chime_url = self.clip_url(await self._chime_token(separate_chime)) if separate_chime else None
        try:
            async with self._lock:
                if chime_url:
                    await self._play(entity_ids, chime_url, vol)
                    await asyncio.sleep(audio.chime_duration(CHIME_RATE, separate_chime) + self._pause())
                await self._play(entity_ids, media_content_id, vol)
        except Exception as err:
            _LOGGER.warning("Ansage fehlgeschlagen: %s", err)
            self.hass.bus.async_fire(EVENT_FAILED, {**data, "error": str(err)})
            raise HomeAssistantError(f"Ansage fehlgeschlagen: {err}") from err
        self.hass.bus.async_fire(EVENT_SENT, data)

    async def _play(self, entity_ids: list[str], media_content_id: str, volume: int | None) -> None:
        _LOGGER.debug("play_media announce %s -> %s (Lautstaerke %s)", media_content_id, entity_ids, volume)
        service_data: dict[str, Any] = {
            "entity_id": entity_ids,
            "media_content_id": media_content_id,
            "media_content_type": "music",
            "announce": True,
        }
        if volume is not None:
            service_data["extra"] = {"volume": volume}
        await self.hass.services.async_call(
            "media_player", "play_media", service_data, blocking=True
        )


async def async_list_voices(hass, engine: str | None, language: str | None) -> dict[str, Any]:
    """Return the voices a TTS engine offers (for the voice option)."""
    from homeassistant.components.tts.helper import get_engine_instance

    if not engine:
        engines = hass.states.async_entity_ids("tts")
        engine = engines[0] if engines else None
    if not engine:
        raise HomeAssistantError("Keine TTS-Engine gefunden")
    entity = get_engine_instance(hass, engine)
    if entity is None:
        raise HomeAssistantError(f"TTS-Engine {engine} nicht gefunden")
    langs = list(entity.supported_languages or [])
    result: dict[str, Any] = {"engine": engine, "languages": langs, "voices": {}}
    wanted = [language] if language else [l for l in langs if l.lower().startswith("de")] or langs[:1]
    for lang in wanted:
        for cand in _language_candidates(lang):
            if cand is None:
                continue
            try:
                voices = entity.async_get_supported_voices(cand)
            except Exception:  # noqa: BLE001
                voices = None
            if voices:
                result["voices"][cand] = [{"id": v.voice_id, "name": v.name} for v in voices]
                break
    return result
