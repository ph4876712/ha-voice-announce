"""Config flow for Voice Announce."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .audio import CHIMES, DEFAULT_CHIME_SOUND
from .const import (
    CONF_CHIME,
    CONF_CHIME_PAUSE,
    CONF_CHIME_TEXT,
    CONF_CHIME_VOICE,
    CONF_DEFAULT_TARGETS,
    CONF_LANGUAGE,
    CONF_PRESETS,
    CONF_SIDEBAR,
    CONF_TTS_ENGINE,
    CONF_VOICE,
    CONF_VOLUME,
    DEFAULT_CHIME,
    DEFAULT_CHIME_PAUSE_MS,
    DEFAULT_PRESETS,
    DEFAULT_VOLUME,
    DOMAIN,
)


def _voice_selector(voices: list[dict[str, str]] | None):
    """Dropdown with the engine's voices (own input still possible), else free text."""
    if not voices:
        return selector.TextSelector()
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[selector.SelectOptionDict(value=v["id"], label=v["name"]) for v in voices],
            custom_value=True,
            mode=selector.SelectSelectorMode.DROPDOWN,
            sort=False,
        )
    )


def _chime_selector():
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[selector.SelectOptionDict(value=k, label=v["label"]) for k, v in CHIMES.items()]
            + [selector.SelectOptionDict(value="none", label="Kein Gong")],
            mode=selector.SelectSelectorMode.DROPDOWN,
            sort=False,
        )
    )


def _schema(
    current: dict[str, Any],
    voices: list[dict[str, str]] | None = None,
    show_voice: bool = True,
) -> vol.Schema:
    """Build the form schema, pre-filled with current values."""
    fields = _fields(current, voices)
    if not show_voice:
        fields = {k: v for k, v in fields.items() if str(k) != CONF_VOICE}
    return vol.Schema(fields)


def _fields(current: dict[str, Any], voices: list[dict[str, str]] | None) -> dict:
    return (
        {
            vol.Optional(
                CONF_DEFAULT_TARGETS,
                description={"suggested_value": current.get(CONF_DEFAULT_TARGETS, [])},
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="media_player", multiple=True)
            ),
            vol.Required(
                CONF_VOLUME, default=current.get(CONF_VOLUME, DEFAULT_VOLUME)
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=100, step=1, unit_of_measurement="%",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_CHIME, default=current.get(CONF_CHIME, DEFAULT_CHIME)
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_CHIME_VOICE, default=current.get(CONF_CHIME_VOICE, DEFAULT_CHIME_SOUND)
            ): _chime_selector(),
            vol.Required(
                CONF_CHIME_TEXT, default=current.get(CONF_CHIME_TEXT, DEFAULT_CHIME_SOUND)
            ): _chime_selector(),
            vol.Required(
                CONF_CHIME_PAUSE, default=current.get(CONF_CHIME_PAUSE, DEFAULT_CHIME_PAUSE_MS)
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=2000, step=50, unit_of_measurement="ms",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_SIDEBAR, default=current.get(CONF_SIDEBAR, True)
            ): selector.BooleanSelector(),
            vol.Optional(
                CONF_PRESETS, default=current.get(CONF_PRESETS, DEFAULT_PRESETS)
            ): selector.TextSelector(selector.TextSelectorConfig(multiple=True)),
            vol.Optional(
                CONF_TTS_ENGINE,
                description={"suggested_value": current.get(CONF_TTS_ENGINE)},
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain="tts")),
            vol.Optional(
                CONF_LANGUAGE,
                description={"suggested_value": current.get(CONF_LANGUAGE)},
            ): selector.TextSelector(),
            vol.Optional(
                CONF_VOICE,
                description={"suggested_value": current.get(CONF_VOICE)},
            ): _voice_selector(voices),
        }
    )


class VoiceAnnounceConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the initial setup."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(title="Voice Announce", data={}, options=user_input)
        # Stimme erst in den Optionen: vorher ist die Engine noch nicht gewaehlt
        return self.async_show_form(step_id="user", data_schema=_schema({}, show_voice=False))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return VoiceAnnounceOptionsFlow()


class VoiceAnnounceOptionsFlow(OptionsFlow):
    """Change defaults later."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        current = dict(self.config_entry.options)
        if user_input is not None:
            data = dict(user_input)
            # Stimmen gehoeren zur Engine: nach einem Wechsel die alte Stimme verwerfen
            if data.get(CONF_TTS_ENGINE) != current.get(CONF_TTS_ENGINE):
                data.pop(CONF_VOICE, None)
            return self.async_create_entry(title="", data=data)
        voices = await _voices_for(self.hass, current)
        # Stimmenfeld nur bei Engines mit Stimmen (z. B. Piper); bei Google gar nicht.
        # Ist es ausgeblendet, faellt eine alte Stimme beim Speichern automatisch weg.
        show_voice = bool(voices)
        return self.async_show_form(
            step_id="init", data_schema=_schema(current, voices, show_voice=show_voice)
        )


async def _voices_for(hass, current: dict[str, Any]) -> list[dict[str, str]] | None:
    """Voices of the configured engine in the configured language (None if unknown)."""
    from .announcer import async_list_voices

    try:
        info = await async_list_voices(hass, current.get(CONF_TTS_ENGINE), current.get(CONF_LANGUAGE))
    except Exception:  # noqa: BLE001 - Engine fehlt oder kennt keine Stimmen
        return None
    voices: list[dict[str, str]] = []
    for lst in info.get("voices", {}).values():
        voices.extend(lst)
    return voices or None
