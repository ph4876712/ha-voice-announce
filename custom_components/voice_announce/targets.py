"""Lautsprecher-Ziele aus target: (Entitaet, Geraet, Bereich, Etage, Label) aufloesen."""

from __future__ import annotations

from typing import Any

from homeassistant.const import ATTR_ENTITY_ID, ENTITY_MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

TARGET_KEYS = (ATTR_ENTITY_ID, "device_id", "area_id", "floor_id", "label_id")
_DOMAIN = "media_player."


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    return [str(v) for v in value]


def _extract(hass: HomeAssistant, data: dict[str, Any]) -> set[str]:
    try:  # HA >= 2025.8
        from homeassistant.helpers.target import (
            TargetSelection,
            async_extract_referenced_entity_ids,
        )

        sel = async_extract_referenced_entity_ids(hass, TargetSelection(data))
    except ImportError:  # aeltere Versionen
        from homeassistant.core import ServiceCall
        from homeassistant.helpers.service import async_extract_referenced_entity_ids

        sel = async_extract_referenced_entity_ids(hass, ServiceCall(hass, "x", "x", data))
    return set(sel.referenced) | set(sel.indirectly_referenced)


def resolve_targets(hass: HomeAssistant, data: dict[str, Any]) -> list[str] | None:
    """Mediaplayer aus den Zielangaben; None = kein Ziel angegeben (Standard nutzen)."""
    selection = {k: _as_list(data.get(k)) for k in TARGET_KEYS}
    selection = {k: v for k, v in selection.items() if v}
    if not selection:
        return None

    explicit = selection.get(ATTR_ENTITY_ID, [])
    if ENTITY_MATCH_ALL in explicit:
        return sorted(hass.states.async_entity_ids("media_player"))

    # Ausdruecklich genannte Entitaeten bleiben in ihrer Reihenfolge (Tippfehler meldet
    # spaeter der Announcer); ueber Geraet/Bereich/Label gefundene nur, wenn Mediaplayer.
    result = list(dict.fromkeys(explicit))
    indirect = {k: v for k, v in selection.items() if k != ATTR_ENTITY_ID}
    if indirect:
        found = sorted(e for e in _extract(hass, indirect) if e.startswith(_DOMAIN))
        result += [e for e in found if e not in result]
    if not result:
        what = ", ".join(f"{k}={','.join(v)}" for k, v in indirect.items())
        raise HomeAssistantError(f"Keine Lautsprecher gefunden für {what}")
    return result
