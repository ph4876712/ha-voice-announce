"""Core logic: hold clips in memory and play announcements on media players."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import secrets
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.network import NoURLAvailableError, get_url

from . import audio
from .const import (
    CLIP_TTL_SECONDS,
    CONF_CHIME,
    CONF_DEFAULT_TARGETS,
    CONF_LANGUAGE,
    CONF_TTS_ENGINE,
    CONF_VOLUME,
    DEFAULT_CHIME,
    DEFAULT_VOLUME,
    EVENT_FAILED,
    EVENT_SENT,
    LAST_CLIP_TTL_SECONDS,
    URL_CLIP,
)

_LOGGER = logging.getLogger(__name__)

CHIME_RATE = 24000
CHIME_PAUSE = 0.35  # kleine Luft zwischen Gong und Ansage


def _write_file(fd: int, data: bytes) -> None:
    with open(fd, "wb") as fh:
        fh.write(data)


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
        self._chime_token = self.clips.add(
            audio.chime_wav(CHIME_RATE), "audio/wav", "wav", ttl=10 * 365 * 24 * 3600
        )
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
        return result

    def _volume(self, volume: int | None) -> int | None:
        if volume is None:
            volume = self._opts.get(CONF_VOLUME, DEFAULT_VOLUME)
        return None if volume is None else int(volume)

    def _chime(self, chime: bool | None) -> bool:
        return self._opts.get(CONF_CHIME, DEFAULT_CHIME) if chime is None else chime

    def base_url(self) -> str:
        """URL under which the speakers can reach Home Assistant in the LAN."""
        try:
            return get_url(self.hass, allow_external=False, allow_cloud=False, prefer_external=False)
        except NoURLAvailableError:
            return get_url(self.hass, allow_cloud=False)

    def clip_url(self, token: str) -> str:
        clip = self.clips.get(token)
        ext = clip.ext if clip else "wav"
        return f"{self.base_url()}{URL_CLIP}/{token}.{ext}"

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
    ) -> None:
        from homeassistant.components.tts.media_source import generate_media_source_id

        engine = engine or self._opts.get(CONF_TTS_ENGINE)
        if not engine:
            engines = self.hass.states.async_entity_ids("tts")
            if not engines:
                raise HomeAssistantError("Keine TTS-Engine gefunden (z. B. Piper einrichten)")
            engine = engines[0]
        language = (language or self._opts.get(CONF_LANGUAGE) or "").strip() or None
        media_id = None
        last_err: Exception | None = None
        # Engines nutzen unterschiedliche Sprachcodes (Google: "de", Piper: "de_DE").
        # Deshalb mehrere Schreibweisen probieren, zuletzt die Standardsprache der Engine.
        for lang in _language_candidates(language):
            try:
                media_id = generate_media_source_id(
                    self.hass, message, engine=engine, language=lang, cache=True
                )
                break
            except Exception as err:  # noqa: BLE001 - vol.Invalid oder HomeAssistantError
                last_err = err
        if media_id is None:
            raise HomeAssistantError(f"TTS-Engine {engine} lehnt die Ansage ab: {last_err}")
        await self._announce(
            media_id,
            targets,
            volume,
            separate_chime=self._chime(chime),
            event_data={"kind": "tts", "message": message, "source": source},
        )

    async def play_clip(
        self,
        raw: bytes,
        content_type: str | None,
        targets: list[str] | None = None,
        volume: int | None = None,
        chime: bool | None = None,
        source: str = "upload",
    ) -> str:
        """Play an uploaded recording. Returns the token of the stored clip."""
        ext, mime = audio.sniff_extension(raw, content_type)
        use_chime = self._chime(chime)
        separate_chime = False
        # Bevorzugt: Gong + Stimme mit ffmpeg zu EINER MP3 zusammenfuegen (ein Clip fuer Sonos)
        mp3 = await self._to_mp3(raw, with_chime=use_chime)
        if mp3 is not None:
            raw, ext, mime = mp3, "mp3", "audio/mpeg"
        else:
            _LOGGER.warning("Aufnahme (%s, %s Bytes) wird ohne Umwandlung abgespielt", ext, len(raw))
            if use_chime:
                merged = audio.prepend_chime(raw)
                if merged is not None:
                    raw, ext, mime = merged, "wav", "audio/wav"
                else:
                    separate_chime = True
        token = self.clips.add(raw, mime, ext)
        self.clips.remember_last(token)
        await self._announce(
            self.clip_url(token),
            targets,
            volume,
            separate_chime=separate_chime,
            event_data={"kind": "voice", "source": source, "clip": f"{token}.{ext}", "bytes": len(raw)},
        )
        return token

    async def play_media(
        self,
        media_content_id: str,
        targets: list[str] | None = None,
        volume: int | None = None,
        chime: bool | None = None,
        source: str = "service",
    ) -> None:
        await self._announce(
            media_content_id,
            targets,
            volume,
            separate_chime=self._chime(chime),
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
            separate_chime=False,
            event_data={"kind": "replay", "source": source},
        )

    # ---------- audio conversion ----------
    async def _to_mp3(self, raw: bytes, with_chime: bool = False) -> bytes | None:
        """Convert a recording to 44.1 kHz mono MP3 - the format every Sonos plays.

        With with_chime the built-in chime is put in front, so the speakers get one
        single clip. The voice is loudness-normalised. Uses the ffmpeg binary that
        ships with Home Assistant; returns None if ffmpeg is missing or fails.
        """
        is_mp3 = raw[:3] == b"ID3" or (len(raw) > 1 and raw[0] == 0xFF and raw[1] & 0xE0 == 0xE0)
        if is_mp3 and not with_chime:
            return None
        binary = "ffmpeg"
        try:
            from homeassistant.components.ffmpeg import get_ffmpeg_manager

            binary = get_ffmpeg_manager(self.hass).binary
        except Exception:  # noqa: BLE001 - ffmpeg-Integration nicht geladen
            pass
        import tempfile

        # Ueber Temp-Dateien statt Pipe: MP4 aus iOS hat den Index oft am Dateiende
        fd, path = tempfile.mkstemp(prefix="voice_announce_")
        chime_path = None
        cmd = [binary, "-hide_banner", "-loglevel", "error"]
        try:
            await self.hass.async_add_executor_job(_write_file, fd, raw)
            if with_chime:
                cfd, chime_path = tempfile.mkstemp(prefix="voice_announce_chime_", suffix=".wav")
                await self.hass.async_add_executor_job(_write_file, cfd, audio.chime_wav(44100))
                cmd += [
                    "-i", chime_path, "-i", path, "-filter_complex",
                    "[0:a]aformat=sample_rates=44100:channel_layouts=mono[c];"
                    "[1:a]aformat=sample_rates=44100:channel_layouts=mono,"
                    "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100[v];"
                    "[c][v]concat=n=2:v=0:a=1[out]",
                    "-map", "[out]",
                ]
            else:
                cmd += ["-i", path, "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100", "-ac", "1"]
            cmd += ["-ar", "44100", "-b:a", "128k", "-f", "mp3", "pipe:1"]
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            out, err = await asyncio.wait_for(proc.communicate(), timeout=30)
        except (OSError, asyncio.TimeoutError) as exc:
            _LOGGER.warning("ffmpeg nicht nutzbar (%s): %s", binary, exc)
            return None
        finally:
            await self.hass.async_add_executor_job(_remove_file, path)
            if chime_path:
                await self.hass.async_add_executor_job(_remove_file, chime_path)
        if proc.returncode != 0 or not out:
            _LOGGER.warning("ffmpeg-Umwandlung fehlgeschlagen: %s", err.decode(errors="ignore")[:500])
            return None
        _LOGGER.debug("Aufnahme umgewandelt: %s -> %s Bytes MP3 (Gong: %s)", len(raw), len(out), with_chime)
        return out

    async def async_prepare(self) -> None:
        """Convert the built-in chime to MP3 once at startup."""
        mp3 = await self._to_mp3(audio.chime_wav(CHIME_RATE), with_chime=False)
        if mp3 is not None:
            self._chime_token = self.clips.add(mp3, "audio/mpeg", "mp3", ttl=10 * 365 * 24 * 3600)

    # ---------- playback ----------
    async def _announce(
        self,
        media_content_id: str,
        targets: list[str] | None,
        volume: int | None,
        separate_chime: bool,
        event_data: dict[str, Any],
    ) -> None:
        entity_ids = self._targets(targets)
        vol = self._volume(volume)
        data = {**event_data, "entity_id": entity_ids, "volume": vol}
        try:
            async with self._lock:
                if separate_chime:
                    await self._play(entity_ids, self.clip_url(self._chime_token), vol)
                    await asyncio.sleep(audio.chime_duration(CHIME_RATE) + CHIME_PAUSE)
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
