"""Config flow for Voice Announce."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_CHIME,
    CONF_DEFAULT_TARGETS,
    CONF_LANGUAGE,
    CONF_PRESETS,
    CONF_SIDEBAR,
    CONF_TTS_ENGINE,
    CONF_VOICE,
    CONF_VOLUME,
    DEFAULT_CHIME,
    DEFAULT_PRESETS,
    DEFAULT_VOLUME,
    DOMAIN,
)


def _schema(current: dict[str, Any]) -> vol.Schema:
    """Build the form schema, pre-filled with current values."""
    return vol.Schema(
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
            ): selector.TextSelector(),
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
        return self.async_show_form(step_id="user", data_schema=_schema({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return VoiceAnnounceOptionsFlow()


class VoiceAnnounceOptionsFlow(OptionsFlow):
    """Change defaults later."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init", data_schema=_schema(dict(self.config_entry.options))
        )
