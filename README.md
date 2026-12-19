<img src="custom_components/voice_announce/brand/icon.png" alt="Voice Announce" width="96" align="right">

# Voice Announce for Home Assistant

🇩🇪 [Deutsche Version](README.de.md)

Push-to-talk and text announcements on Sonos (and other media players), from the dashboard, a shortcut, your watch, or an automation.

- **Push-to-talk card:** pick a room, hold the button, speak, let go.
- **Quick buttons:** announce your own texts like "Dinner is ready!" with one tap.
- **Sidebar entry:** optional, so you don't need your own dashboard.
- **Visual card editor:** every option is a click away.
- **Text announcements:** from the card or with the action `voice_announce.say` (TTS, e.g. Piper).
- **Audio announcements:** with `voice_announce.play` (MP3, media source or URL).
- **Replay:** `voice_announce.replay_last` plays the last voice message again.
- **Chime** before every announcement, nine sounds to choose from. Set separately for voice messages and text announcements, and per announcement in automations.
- **Fixed announcement volume.** Music keeps playing quieter and returns to its previous volume afterwards (Sonos announce mode).
- **Events** `voice_announce_sent` and `voice_announce_failed` for automations.
- No cloud. Recordings are converted to MP3 with Home Assistant's own ffmpeg, and quiet recordings are boosted. They are kept only briefly in HA's memory, and the speakers fetch them through signed links that expire after 5 minutes.

> The UI texts of the card and the default quick buttons are in German. You can replace the quick-button texts with your own in the card editor or the integration options.

## Quick start

1. **Install:** open in HACS, download, then restart Home Assistant.

   [![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ph4876712&repository=ha-voice-announce&category=integration)

2. **Set up:** Settings → Devices & services → *Add integration* → **Voice Announce**. Choose speakers, volume, chime and TTS engine, and keep **"Show sidebar entry"** ticked.

3. **Use it:** tap **Durchsage** in the sidebar, pick a room, then hold the button and speak, tap a quick button, or type a text.

To put the card on your own dashboard instead: edit dashboard → *Add card* → **Voice Announce**. All options can be set there with a click.

> Push-to-talk needs Home Assistant opened over **HTTPS** (e.g. Nabu Casa, Tailscale, reverse proxy). Otherwise the browser won't allow the microphone. Text announcements and quick buttons work without it.

## Beta versions

New features first appear as beta versions (e.g. `1.1.0b1`). HACS only suggests them as updates if you turn on **"Include pre-releases"** in the ⋮ menu of Voice Announce. Everyone else stays on the latest stable version. To install a specific version, or to go back, use **"Install another version"** in the same menu.

## Installation

**HACS:** menu ⋮ → Custom repositories → `https://github.com/ph4876712/ha-voice-announce`, type *Integration* → install "Voice Announce" → restart HA.

**Manual:** copy the folder `custom_components/voice_announce` to `/config/custom_components/` and restart HA.

Then add it under Settings → Devices & services → *Add integration* → **Voice Announce**. There you set:

- default speakers
- announcement volume
- chime on/off and the chime sound for voice messages and for text announcements
- sidebar entry and quick-button texts
- TTS engine, language and voice

### Requirements

| Item | Why |
|---|---|
| **Internal URL** under Settings → System → Network, e.g. `http://192.168.1.x:8123` | The Sonos speakers fetch the recording from HA. |
| HA container in **host network** mode | Sonos and HA must reach each other directly. |
| Dashboard over **HTTPS** (e.g. Tailscale Serve) | Browsers and the HA app only allow the microphone over HTTPS. |
| TCP port **1443** from HA to the Sonos speakers open | Sonos announcements with volume use this port. |
| Sonos **S2** | Only S2 plays the announcement over running music. S1 devices pause the music instead. |

## Dashboard card

```yaml
type: custom:voice-announce-card
title: Announcement
entities:            # optional; if omitted: media players labeled "sonos", else all Sonos speakers, else all media players
  - media_player.living_room
  - entity: media_player.hallway_upstairs
    name: Hallway
show_text: true      # text field for TTS
show_volume: true    # volume slider in the card (remembered per device)
preselect: none      # none (default) | all | media_player.x | [list]
remember_selection: false  # remember the last room selection per device
volume: 40           # start value of the slider (or fixed volume without slider)
chime: true          # optional
chime_voice: sanft   # optional: chime for push-to-talk
chime_text: glocke   # optional: chime for the text field
chime_presets: ding_dong  # optional: chime for the quick buttons
voice: en_US-lessac-medium  # optional: voice for text announcements
max_seconds: 120
presets:             # quick buttons
  - Dinner is ready!
  - Coming in a minute
recorder: auto       # auto | mediarecorder | webaudio
processing: false    # device echo/noise suppression (default: off, gain control stays on)
debug: false         # true = show level and playback buttons after sending (troubleshooting)
```

The integration loads the card automatically. You don't need to add a resource.

## Actions in automations

```yaml
action: voice_announce.say
target:
  entity_id: [media_player.kitchen, media_player.office]
data:
  message: "The washing machine is done."
  volume: 35          # optional
  chime: true         # optional
  chime_sound: aufmerksam  # optional, otherwise the default from the options
```

### Choosing speakers

Pick speakers with `target:` like in any Home Assistant action: entity, device, area, floor or label, also several at once. Only media players count, so a script with the same label is ignored. Without a target, the default speakers from the options are used.

```yaml
# all speakers with the label "Garden announcements"
action: voice_announce.say
target:
  label_id: garden_announcements
data:
  message: "The sprinklers are on."
```

```yaml
# all speakers on the ground floor and in the kitchen
action: voice_announce.say
target:
  floor_id: ground_floor
  area_id: kitchen
data:
  message: "Dinner is ready!"
```

If a label or area contains no speaker, the action fails with a clear message instead of silently falling back to the default speakers. Older automations with `entity_id` under `data:` keep working.

With a specific voice (e.g. Piper):

```yaml
action: voice_announce.say
data:
  message: "The pizza is in the oven."
  voice: en_GB-alba-medium
```

`voice_announce.list_voices` shows which voices an engine knows. Run it in Developer tools; the response appears below. If an engine has no voices (e.g. Google Translate), the announcement uses its default voice.

```yaml
action: voice_announce.play
data:
  media_content_id: media-source://media_source/local/doorbell.mp3
target:
  entity_id: media_player.living_room
```

```yaml
action: voice_announce.replay_last
target:
  area_id: lounge
```

Events, e.g. for a push notification on failure:

```yaml
triggers:
  - trigger: event
    event_type: voice_announce_failed
actions:
  - action: notify.mobile_app_iphone
    data:
      message: "Announcement failed: {{ trigger.event.data.error }}"
```

The event contains `kind` (`voice`, `tts`, `media` or `replay`), `entity_id`, `volume`, `source`, and for TTS also `message`.

## Chime sounds

The sound names are German identifiers; use them exactly as listed.

| Name | Sound |
|---|---|
| `sanft` | two soft tones (default) |
| `sanft_weich` | like sanft, faded in |
| `ding_dong` | classic doorbell |
| `drei_ton` | rising three-note chime |
| `glocke` | single bell with a long decay |
| `hauch` | quiet, warm chord |
| `schimmer` | bright, shimmering tone |
| `aufwind` | short rising tone |
| `aufmerksam` | two short, bright tones for alerts |
| `none` | no chime |

To preview a sound, run **`voice_announce.play_chime`** with `chime_sound` and a speaker.

Chime and announcement reach the speaker as **one clip**, text announcements included: Voice Announce has the announcement generated first and puts the chime in front. That avoids a gap while the speaker fetches the announcement. Set the gap in the options under **“Pause between chime and announcement”** (default 150 ms). If generating in advance fails, chime and announcement are played one after the other as before.

In the integration options you set one default for **voice messages** and one for **text announcements**. An announcement in an automation can override it with `chime_sound`:

```yaml
action: voice_announce.say
data:
  message: "The washing machine is done"
  chime_sound: aufmerksam
```

Quick buttons can have their own chime in YAML:

```yaml
presets:
  - Dinner is ready!
  - { text: "Please come here", chime_sound: aufmerksam }
```

## Upload API (for shortcuts and hardware)

`POST /api/voice_announce/upload` with a long-lived token as `Authorization: Bearer …`. The audio file goes in the body as WAV, MP3 or M4A, either raw or as a form file.

Optional query parameters:

- `entity_id`: comma-separated
- `area_id`, `floor_id`, `label_id`, `device_id`: like `entity_id`, comma-separated
- `volume`: 0–100
- `chime`: 1 or 0
- `chime_sound`: name of the chime, e.g. `sanft` or `glocke`
- `source`: free text for the event

## iPhone and Apple Watch

**Text from the watch by dictation:** shortcut with "Dictate Text" → "Get Contents of URL"

- URL: `https://<your-ha-address>/api/services/voice_announce/say`
- Method: POST
- Header: `Authorization: Bearer <TOKEN>`
- JSON body: `message` = *Dictated Text*, `entity_id` = `media_player.living_room`

Turn on "Show on Apple Watch" to offer the shortcut on the watch.

**Your own voice from the iPhone:** shortcut with "Record Audio" → "Get Contents of URL"

- URL: `https://<your-ha-address>/api/voice_announce/upload?entity_id=media_player.living_room`
- Method: POST
- Body: *File* = recording

You can put the shortcut on the Action button.

## Piper (local text-to-speech)

For Home Assistant in a Docker container, run Piper as its own container:

```yaml
services:
  piper:
    image: rhasspy/wyoming-piper
    command: --voice en_US-lessac-medium
    volumes:
      - ./data:/data
    ports:
      - "10200:10200"
    restart: unless-stopped
```

Then add the **Wyoming Protocol** integration in HA with the host and port 10200, and choose Piper as the TTS engine in Voice Announce (language e.g. `en_US`).

## Garmin (e.g. Venu 4)

Connect IQ apps can't access the microphone, so free speech isn't possible, but fixed announcements are. Create scripts and trigger them with the Connect IQ app "Home Assistant":

```yaml
script:
  announce_dinner:
    alias: "Announcement – dinner is ready"
    sequence:
      - action: voice_announce.say
        data:
          message: "Dinner is ready!"
  announce_repeat:
    alias: "Announcement – repeat last"
    sequence:
      - action: voice_announce.replay_last
```

## Development

```bash
pip install pytest-homeassistant-custom-component mutagen ha-ffmpeg
pytest
```

License: MIT
