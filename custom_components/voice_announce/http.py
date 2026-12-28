"""HTTP endpoints: upload of recordings and delivery of clips to the speakers."""

from __future__ import annotations

from http import HTTPStatus
import logging

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN, MAX_UPLOAD_BYTES, URL_CLIP, URL_UPLOAD
from .targets import TARGET_KEYS, resolve_targets

_LOGGER = logging.getLogger(__name__)


def _announcer(hass: HomeAssistant):
    return hass.data.get(DOMAIN)


class UploadView(HomeAssistantView):
    """POST raw audio (body) -> play as announcement.

    Query parameters (all optional):
      entity_id  comma-separated media players (default: configured speakers)
      volume     0-100
      entity_id, area_id, floor_id, label_id, device_id  kommagetrennt
      chime      1/0
      chime_sound Name des Gongs (z. B. sanft, glocke) oder none
      source     free text for the event (e.g. "card", "shortcut")
    """

    url = URL_UPLOAD
    name = "api:voice_announce:upload"
    requires_auth = True

    async def post(self, request: web.Request) -> web.Response:
        hass: HomeAssistant = request.app["hass"]
        announcer = _announcer(hass)
        if announcer is None:
            return self.json_message("Voice Announce ist nicht eingerichtet", HTTPStatus.SERVICE_UNAVAILABLE)

        content_type = request.headers.get("Content-Type")
        if content_type and content_type.startswith("multipart/"):
            raw = await _read_multipart(request)
        else:
            raw = await _read_body(request)
        if not raw:
            return self.json_message("Keine Audiodaten erhalten", HTTPStatus.BAD_REQUEST)
        if len(raw) > MAX_UPLOAD_BYTES:
            return self.json_message("Aufnahme zu groß", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)

        q = request.query
        try:
            targets = resolve_targets(hass, {k: q.get(k) for k in TARGET_KEYS})
        except HomeAssistantError as err:
            return self.json_message(str(err), HTTPStatus.BAD_REQUEST)
        volume = None
        if q.get("volume", "") != "":
            try:
                volume = max(0, min(100, int(float(q["volume"]))))
            except ValueError:
                return self.json_message("volume muss eine Zahl sein", HTTPStatus.BAD_REQUEST)
        chime = None
        if "chime" in q:
            chime = q["chime"].lower() in ("1", "true", "yes", "ja", "on")

        try:
            expected = None
            try:
                expected = float(q["duration"]) if q.get("duration") else None
            except ValueError:
                pass
            info = await announcer.play_clip(
                raw, content_type, targets, volume, chime, source=q.get("source", "upload"),
                expected_duration=expected, chime_sound=q.get("chime_sound") or None,
            )
        except HomeAssistantError as err:
            return self.json_message(str(err), HTTPStatus.BAD_GATEWAY)
        return self.json({"ok": True, **info})


async def _read_body(request: web.Request) -> bytes:
    """Read the whole raw body in chunks.

    StreamReader.read(n) returns as soon as some data is buffered, so a recording
    arriving in several pieces (slow Wi-Fi, reverse proxy) would be cut off.
    Stops one chunk past MAX_UPLOAD_BYTES so the caller can answer 413.
    """
    data = bytearray()
    async for chunk in request.content.iter_chunked(65536):
        data += chunk
        if len(data) > MAX_UPLOAD_BYTES:
            break
    return bytes(data)


async def _read_multipart(request: web.Request) -> bytes:
    """Take the first file part (iOS Shortcuts sends 'Form' bodies this way)."""
    reader = await request.multipart()
    async for part in reader:
        if part.filename or (part.headers.get("Content-Type", "").startswith("audio/")):
            data = bytearray()
            while chunk := await part.read_chunk():
                data += chunk
                if len(data) > MAX_UPLOAD_BYTES:
                    break
            return bytes(data)
    return b""


class ClipView(HomeAssistantView):
    """Serve a stored clip.

    Requires auth. Speakers get a signed, short-lived URL (authSig) from
    Announcer.clip_url, so they need no header and the link expires.
    """

    url = URL_CLIP + "/{filename}"
    name = "api:voice_announce:clip"
    requires_auth = True

    async def get(self, request: web.Request, filename: str) -> web.Response:
        announcer = _announcer(request.app["hass"])
        token = filename.rsplit(".", 1)[0]
        clip = announcer.clips.get(token) if announcer else None
        if clip is None:
            _LOGGER.warning("Clip %s angefragt von %s, aber nicht (mehr) vorhanden", filename, request.remote)
            return web.Response(status=HTTPStatus.NOT_FOUND)
        _LOGGER.debug("Clip %s an %s ausgeliefert (%s Bytes)", filename, request.remote, len(clip.data))
        return web.Response(
            body=clip.data,
            content_type=clip.mime,
            headers={"Cache-Control": "no-store"},
        )

    async def head(self, request: web.Request, filename: str) -> web.Response:
        # Manche Player fragen erst per HEAD nach Typ und Größe
        announcer = _announcer(request.app["hass"])
        clip = announcer.clips.get(filename.rsplit(".", 1)[0]) if announcer else None
        if clip is None:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        return web.Response(
            headers={
                "Content-Type": clip.mime,
                "Content-Length": str(len(clip.data)),
                "Cache-Control": "no-store",
            }
        )
