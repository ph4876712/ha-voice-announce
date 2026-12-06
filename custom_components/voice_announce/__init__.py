"""Voice Announce: push-to-talk and text-to-speech announcements for Sonos & co."""

from __future__ import annotations

from pathlib import Path

import voluptuous as vol

from homeassistant.components import panel_custom
from homeassistant.components.frontend import add_extra_js_url, async_remove_panel
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .announcer import Announcer, async_list_voices
from .const import (
    ATTR_MEDIA_CONTENT_ID,
    ATTR_MESSAGE,
    CARD_FILENAME,
    CONF_CHIME,
    CONF_CHIME_SOUND,
    CONF_LANGUAGE,
    CONF_PRESETS,
    CONF_SIDEBAR,
    CONF_TTS_ENGINE,
    CONF_VOICE,
    CONF_VOLUME,
    DOMAIN,
    PANEL_COMPONENT,
    PANEL_URL_PATH,
    SERVICE_LIST_VOICES,
    SERVICE_PLAY,
    SERVICE_REPLAY_LAST,
    SERVICE_SAY,
    URL_FRONTEND,
    VERSION,
)
from .audio import CHIMES
from .http import ClipView, UploadView

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_BASE = {
    vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
    vol.Optional(CONF_VOLUME): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
    vol.Optional(CONF_CHIME): cv.boolean,
    vol.Optional(CONF_CHIME_SOUND): vol.In([*CHIMES, "none"]),
}
SAY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_MESSAGE): cv.string,
        vol.Optional(CONF_TTS_ENGINE): cv.entity_id,
        vol.Optional(CONF_LANGUAGE): cv.string,
        vol.Optional(CONF_VOICE): cv.string,
        **_BASE,
    }
)
PLAY_SCHEMA = vol.Schema({vol.Required(ATTR_MEDIA_CONTENT_ID): cv.string, **_BASE})
CHIME_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CHIME_SOUND): vol.In(list(CHIMES)),
        vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional(CONF_VOLUME): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
    }
)
REPLAY_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional(CONF_VOLUME): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register HTTP views, the dashboard card and the actions once."""
    hass.http.register_view(UploadView())
    hass.http.register_view(ClipView())

    card_path = Path(__file__).parent / "frontend" / CARD_FILENAME
    await hass.http.async_register_static_paths(
        [StaticPathConfig(f"{URL_FRONTEND}/{CARD_FILENAME}", str(card_path), False)]
    )
    add_extra_js_url(hass, f"{URL_FRONTEND}/{CARD_FILENAME}?v={VERSION}")

    def _get() -> Announcer:
        announcer = hass.data.get(DOMAIN)
        if announcer is None:
            raise HomeAssistantError("Voice Announce ist nicht eingerichtet")
        return announcer

    async def handle_say(call: ServiceCall) -> None:
        d = call.data
        await _get().say(
            d[ATTR_MESSAGE],
            d.get(ATTR_ENTITY_ID),
            d.get(CONF_VOLUME),
            d.get(CONF_CHIME),
            d.get(CONF_TTS_ENGINE),
            d.get(CONF_LANGUAGE),
            voice=d.get(CONF_VOICE),
            chime_sound=d.get(CONF_CHIME_SOUND),
        )

    async def handle_play(call: ServiceCall) -> None:
        d = call.data
        await _get().play_media(
            d[ATTR_MEDIA_CONTENT_ID], d.get(ATTR_ENTITY_ID), d.get(CONF_VOLUME), d.get(CONF_CHIME),
            chime_sound=d.get(CONF_CHIME_SOUND),
        )

    async def handle_replay(call: ServiceCall) -> None:
        d = call.data
        await _get().replay_last(d.get(ATTR_ENTITY_ID), d.get(CONF_VOLUME))

    hass.services.async_register(DOMAIN, SERVICE_SAY, handle_say, SAY_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_PLAY, handle_play, PLAY_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_REPLAY_LAST, handle_replay, REPLAY_SCHEMA)

    async def handle_chime(call: ServiceCall) -> None:
        d = call.data
        await _get().preview_chime(d[CONF_CHIME_SOUND], d.get(ATTR_ENTITY_ID), d.get(CONF_VOLUME))

    hass.services.async_register(DOMAIN, "play_chime", handle_chime, CHIME_SCHEMA)

    async def handle_list_voices(call: ServiceCall) -> ServiceResponse:
        announcer = hass.data.get(DOMAIN)
        opts = dict(announcer.entry.options) if announcer else {}
        return await async_list_voices(
            hass,
            call.data.get(CONF_TTS_ENGINE) or opts.get(CONF_TTS_ENGINE),
            call.data.get(CONF_LANGUAGE) or opts.get(CONF_LANGUAGE),
        )

    hass.services.async_register(
        DOMAIN,
        SERVICE_LIST_VOICES,
        handle_list_voices,
        vol.Schema({vol.Optional(CONF_TTS_ENGINE): cv.entity_id, vol.Optional(CONF_LANGUAGE): cv.string}),
        supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    announcer = Announcer(hass, entry)
    await announcer.async_prepare()
    hass.data[DOMAIN] = announcer
    if entry.options.get(CONF_SIDEBAR, False):
        # Eigener Seitenleisten-Eintrag mit der Karte - veraendert keine bestehenden Dashboards
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_URL_PATH,
            webcomponent_name=PANEL_COMPONENT,
            sidebar_title="Durchsage",
            sidebar_icon="mdi:bullhorn",
            module_url=f"{URL_FRONTEND}/{CARD_FILENAME}?v={VERSION}",
            config={
                "card": {
                    "title": "Durchsage",
                    "preselect": "none",
                    "presets": [p for p in entry.options.get(CONF_PRESETS, []) if p and p.strip()],
                }
            },
            require_admin=False,
        )
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    async_remove_panel(hass, PANEL_URL_PATH, warn_if_unknown=False)
    hass.data.pop(DOMAIN, None)
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    # Optionen werden live aus entry.options gelesen; neu laden reicht als Sicherheit
    await hass.config_entries.async_reload(entry.entry_id)
