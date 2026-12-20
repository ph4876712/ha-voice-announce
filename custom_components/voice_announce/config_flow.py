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


def _voice_schema(voices: list[dict[str, str]], current_voice: str | None) -> vol.Schema:
    """Second step: only the voice, with the voices of the engine just chosen."""
    ids = {v["id"] for v in voices}
    suggested = current_voice if current_voice in ids else None
    return vol.Schema(
        {
            vol.Optional(CONF_VOICE, description={"suggested_value": suggested}): _voice_selector(
                voices
            )
        }
    )


class _VoiceStepMixin:
    """Nach der Engine-Auswahl direkt die passenden Stimmen anbieten (eigener Schritt).

    HA-Formulare laden sich nicht neu, wenn sich ein Feld aendert. Deshalb kommt die
    Stimme in einen zweiten Schritt, der die Stimmen der gerade gewaehlten Engine zeigt.
    """

    _data: dict[str, Any]
    _old_voice: str | None = None

    async def _continue_with_voice(self, data: dict[str, Any], step_id: str):
        data = dict(data)
        data.pop(CONF_VOICE, None)
        self._data = data
        voices = await _voices_for(self.hass, data)
        if not voices:  # z. B. Google: keine Stimmen -> fertig
            return self._finish(data)
        return self.async_show_form(
            step_id=step_id,
            data_schema=_voice_schema(voices, self._old_voice),
            description_placeholders={"engine": _engine_name(self.hass, data.get(CONF_TTS_ENGINE))},
        )

    def _with_voice(self, user_input: dict[str, Any]) -> dict[str, Any]:
        data = dict(self._data)
        if user_input.get(CONF_VOICE):
            data[CONF_VOICE] = user_input[CONF_VOICE]
        return data


class VoiceAnnounceConfigFlow(_VoiceStepMixin, ConfigFlow, domain=DOMAIN):
    """Handle the initial setup."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return await self._continue_with_voice(user_input, "voice")
        return self.async_show_form(step_id="user", data_schema=_schema({}, show_voice=False))

    async def async_step_voice(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self._finish(self._with_voice(user_input or {}))

    def _finish(self, data: dict[str, Any]) -> ConfigFlowResult:
        return self.async_create_entry(title="Voice Announce", data={}, options=data)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return VoiceAnnounceOptionsFlow()


class VoiceAnnounceOptionsFlow(_VoiceStepMixin, OptionsFlow):
    """Change defaults later."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        current = dict(self.config_entry.options)
        if user_input is not None:
            same_engine = user_input.get(CONF_TTS_ENGINE) == current.get(
                CONF_TTS_ENGINE
            ) and user_input.get(CONF_LANGUAGE) == current.get(CONF_LANGUAGE)
            if same_engine:
                # Stimme kam direkt aus diesem Fenster (oder Engine hat keine) -> speichern
                data = dict(user_input)
                if not data.get(CONF_VOICE):
                    data.pop(CONF_VOICE, None)
                return self._finish(data)
            # Engine/Sprache gewechselt: Stimmenliste im Fenster gehoerte zur alten Engine
            self._old_voice = None
            return await self._continue_with_voice(user_input, "voice")
        # Stimmen der aktuellen Engine direkt im Fenster (kein Feld, wenn sie keine hat)
        voices = await _voices_for(self.hass, current)
        return self.async_show_form(
            step_id="init", data_schema=_schema(current, voices, show_voice=bool(voices))
        )

    async def async_step_voice(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self._finish(self._with_voice(user_input or {}))

    def _finish(self, data: dict[str, Any]) -> ConfigFlowResult:
        return self.async_create_entry(title="", data=data)


def _engine_name(hass, engine: str | None) -> str:
    """Readable engine name (friendly name) instead of the entity id."""
    if not engine:
        return ""
    state = hass.states.get(engine)
    return (state.name if state else None) or engine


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
