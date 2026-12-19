"""Constants for Voice Announce."""

DOMAIN = "voice_announce"
VERSION = "1.1.0b3"

CONF_DEFAULT_TARGETS = "default_targets"
CONF_VOLUME = "volume"
CONF_CHIME = "chime"
CONF_CHIME_SOUND = "chime_sound"          # pro Aufruf
CONF_CHIME_VOICE = "chime_sound_voice"   # Standard fuer Sprachnachrichten
CONF_CHIME_TEXT = "chime_sound_text"     # Standard fuer Text-Ansagen/Medien
CONF_CHIME_PAUSE = "chime_pause_ms"      # Pause zwischen Gong und Ansage
CONF_TTS_ENGINE = "tts_engine"
CONF_LANGUAGE = "language"
CONF_VOICE = "voice"
CONF_SIDEBAR = "sidebar_panel"
CONF_PRESETS = "presets"
DEFAULT_PRESETS = ["Essen ist fertig!", "Komme gleich", "Bitte mal kommen"]

PANEL_URL_PATH = "durchsage"
PANEL_COMPONENT = "voice-announce-panel"

DEFAULT_VOLUME = 35
DEFAULT_CHIME = True
DEFAULT_CHIME_PAUSE_MS = 150

ATTR_MESSAGE = "message"
ATTR_MEDIA_CONTENT_ID = "media_content_id"

EVENT_SENT = "voice_announce_sent"
EVENT_FAILED = "voice_announce_failed"

SERVICE_SAY = "say"
SERVICE_PLAY = "play"
SERVICE_REPLAY_LAST = "replay_last"
SERVICE_LIST_VOICES = "list_voices"

# Lebensdauer einer hochgeladenen Aufnahme (Sonos holt sie sofort ab)
CLIP_TTL_SECONDS = 15 * 60
# Die letzte Aufnahme bleibt fuer replay_last laenger liegen
LAST_CLIP_TTL_SECONDS = 24 * 60 * 60
MAX_UPLOAD_BYTES = 20 * 1024 * 1024

URL_BASE = "/api/voice_announce"
URL_UPLOAD = f"{URL_BASE}/upload"
URL_CLIP = f"{URL_BASE}/clip"
URL_FRONTEND = "/voice_announce_frontend"
CARD_FILENAME = "voice-announce-card.js"
