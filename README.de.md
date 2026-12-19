<img src="custom_components/voice_announce/brand/icon.png" alt="Voice Announce" width="96" align="right">

# Voice Announce für Home Assistant

🇬🇧 [English version](README.md)

Push-to-talk und Text-Ansagen auf Sonos (und andere Mediaplayer), nutzbar im Dashboard, per Kurzbefehl, von der Uhr und in Automationen.

- **Push-to-talk-Karte:** Raum wählen, Taste halten, sprechen, loslassen.
- **Schnelltasten:** frei hinterlegbare Texte wie „Essen ist fertig!“ mit einem Tipp ansagen.
- **Seitenleisten-Eintrag „Durchsage“:** optional, ohne eigenes Dashboard.
- **Visueller Karten-Editor:** alle Optionen per Klick.
- **Text ansagen:** per Karte oder mit der Aktion `voice_announce.say` (TTS, z. B. Piper).
- **Audio ansagen:** mit `voice_announce.play` (MP3, Media-Source oder URL).
- **Wiederholen:** `voice_announce.replay_last` spielt die letzte Sprachnachricht noch einmal ab.
- **Gong** vor jeder Ansage, neun Klänge zur Auswahl. Für Sprachnachrichten und Text-Ansagen getrennt einstellbar, in Automationen auch pro Ansage.
- **Feste Ansage-Lautstärke.** Musik läuft leiser weiter und ist danach wieder so laut wie vorher (Sonos-Announce-Modus).
- **Ereignisse** `voice_announce_sent` und `voice_announce_failed` für Automationen.
- Keine Cloud. Aufnahmen wandelt das ffmpeg von HA in MP3 um, leise Aufnahmen werden angehoben. Sie liegen nur kurz im Arbeitsspeicher von HA. Die Lautsprecher holen sie über signierte Links ab, die nach 5 Minuten ablaufen.

## Schnellstart

1. **Installieren:** In HACS öffnen und herunterladen, danach Home Assistant neu starten.

   [![In HACS öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ph4876712&repository=ha-voice-announce&category=integration)

2. **Einrichten:** Einstellungen → Geräte & Dienste → *Integration hinzufügen* → **Voice Announce**. Lautsprecher, Lautstärke, Gong und TTS-Engine wählen und das Häkchen **„Seitenleisten-Eintrag ‚Durchsage‘ anzeigen“** gesetzt lassen.

3. **Loslegen:** In der Seitenleiste auf **Durchsage** tippen, Raum wählen, Taste halten und sprechen, eine Schnelltaste antippen oder Text eingeben.

Wer die Karte lieber in ein eigenes Dashboard setzt: Dashboard bearbeiten → *Karte hinzufügen* → **Voice Announce**. Alle Optionen lassen sich dort per Klick einstellen.

> Für Push-to-talk muss Home Assistant über **HTTPS** geöffnet sein (z. B. Nabu Casa, Tailscale, Reverse Proxy). Sonst gibt der Browser das Mikrofon nicht frei. Text-Ansagen und Schnelltasten funktionieren auch ohne.

## Beta-Versionen

Neue Funktionen erscheinen zuerst als Beta (z. B. `1.1.0b1`). HACS schlägt sie nur als Update vor, wenn im Menü ⋮ von Voice Announce **„Vorabversionen einschließen“** eingeschaltet ist. Alle anderen bleiben auf der neuesten stabilen Version. Eine bestimmte Version installieren oder zurückgehen geht im selben Menü über **„Andere Version installieren“**.

## Installation

**HACS:** Menü ⋮ → Benutzerdefinierte Repositories → `https://github.com/ph4876712/ha-voice-announce`, Typ *Integration* → „Voice Announce“ installieren → HA neu starten.

**Manuell:** Den Ordner `custom_components/voice_announce` nach `/config/custom_components/` kopieren und HA neu starten.

Danach unter Einstellungen → Geräte & Dienste → *Integration hinzufügen* → **Voice Announce** einrichten. Dort legst du fest:

- Standard-Lautsprecher
- Ansage-Lautstärke
- ob ein Gong kommt
- TTS-Engine und Sprache

### Voraussetzungen

| Punkt | Warum |
|---|---|
| **Interne URL** unter Einstellungen → System → Netzwerk, z. B. `http://192.168.178.x:8123` | Die Sonos-Lautsprecher holen die Aufnahme bei HA ab. |
| HA-Container im **Host-Netzwerk** | Sonos und HA müssen sich direkt erreichen. |
| Dashboard über **HTTPS** (z. B. Tailscale Serve) | Browser und die HA-App geben das Mikrofon nur über HTTPS frei. |
| TCP-Port **1443** von HA zu den Sonos-Lautsprechern offen | Darüber laufen Sonos-Ansagen mit Lautstärke. |
| Sonos **S2** | Nur S2 legt die Ansage über laufende Musik. S1-Geräte pausieren die Musik dafür. |

## Dashboard-Karte

```yaml
type: custom:voice-announce-card
title: Durchsage
entities:            # optional; ohne Angabe: Mediaplayer mit Label „sonos“, sonst alle Sonos, sonst alle Mediaplayer
  - media_player.wohnzimmer
  - entity: media_player.flur_og
    name: Flur
show_text: true      # Textfeld für TTS
show_volume: true    # Lautstärkeregler in der Karte (wird pro Gerät gemerkt)
preselect: none      # none (Standard) | all | media_player.x | [Liste]
remember_selection: false  # letzte Raumauswahl pro Gerät merken
volume: 40           # Startwert des Reglers (bzw. feste Lautstärke ohne Regler)
chime: true          # optional
chime_voice: sanft   # optional: Gong für Push-to-Talk
chime_text: glocke   # optional: Gong für das Textfeld
chime_presets: ding_dong  # optional: Gong für die Schnelltasten
max_seconds: 120
presets:             # Schnelltasten
  - Essen ist fertig!
  - Komme gleich
recorder: auto       # auto | mediarecorder | webaudio
processing: false    # Echo-/Rauschunterdrückung des Geräts (Standard: aus, Pegelanpassung bleibt an)
debug: false         # true = nach dem Senden Pegel + Knöpfe zum Anhören (Fehlersuche)
```

Die Karte wird von der Integration automatisch mitgeladen. Eine Ressource musst du nicht anlegen.

## Aktionen in Automationen

```yaml
action: voice_announce.say
target:
  entity_id: [media_player.kuche, media_player.buro]
data:
  message: "Die Waschmaschine ist fertig."
  volume: 35          # optional
  chime: true         # optional
  chime_sound: aufmerksam  # optional, sonst Standard aus den Einstellungen
```

### Lautsprecher wählen

Die Lautsprecher werden wie bei normalen HA-Aktionen über `target:` gewählt. Möglich sind Entität, Gerät, Bereich, Etage und Label, auch mehrere davon gleichzeitig. Gezählt werden nur Mediaplayer: Hat ein Skript dasselbe Label, wird es ignoriert. Ohne Ziel kommen die Standard-Lautsprecher aus den Einstellungen.

```yaml
# alle Lautsprecher mit dem Label „Durchsage Garten“
action: voice_announce.say
target:
  label_id: durchsage_garten
data:
  message: "Die Bewässerung ist an."
```

```yaml
# alle Lautsprecher im Erdgeschoss bzw. in der Küche
action: voice_announce.say
target:
  floor_id: erdgeschoss
  area_id: kueche
data:
  message: "Essen ist fertig!"
```

Findet ein Label oder Bereich keinen Lautsprecher, schlägt die Aktion mit einer klaren Meldung fehl. Sie fällt dann nicht still auf die Standard-Lautsprecher zurück. Ältere Automationen mit `entity_id` unter `data:` funktionieren weiter.

Mit eigener Stimme (z. B. bei Piper):

```yaml
action: voice_announce.say
data:
  message: "Die Pizza ist im Ofen."
  voice: de_DE-kerstin-low
```

Welche Stimmen eine Engine kennt, zeigt `voice_announce.list_voices`. Am besten in den Entwicklerwerkzeugen ausführen, die Antwort steht unten. Kennt eine Engine keine Stimmen (z. B. Google Translate), wird ohne Stimme angesagt.

```yaml
action: voice_announce.play
data:
  media_content_id: media-source://media_source/local/klingel.mp3
target:
  entity_id: media_player.wohnzimmer
```

```yaml
action: voice_announce.replay_last
target:
  area_id: lounge
```

Ereignisse, z. B. für eine Push-Benachrichtigung bei einem Fehler:

```yaml
triggers:
  - trigger: event
    event_type: voice_announce_failed
actions:
  - action: notify.mobile_app_iphone
    data:
      message: "Ansage fehlgeschlagen: {{ trigger.event.data.error }}"
```

Im Ereignis stehen `kind` (`voice`, `tts`, `media` oder `replay`), `entity_id`, `volume`, `source` und bei TTS zusätzlich `message`.

## Gong-Klänge

| Name | Klang |
|---|---|
| `sanft` | zwei weiche Töne (Standard) |
| `sanft_weich` | wie Sanft, sanft eingeblendet |
| `ding_dong` | klassische Türglocke |
| `drei_ton` | aufsteigender Dreiklang |
| `glocke` | einzelner, lang ausklingender Glockenschlag |
| `hauch` | leiser, warmer Akkord |
| `schimmer` | heller, schwebender Klang |
| `aufwind` | kurzer, aufsteigender Ton |
| `aufmerksam` | zwei kurze, helle Töne für Warnungen |
| `none` | kein Gong |

Zum Probehören: Aktion **`voice_announce.play_chime`** mit `chime_sound` und Lautsprecher.

Gong und Ansage kommen als **ein Clip** beim Lautsprecher an, auch bei Text-Ansagen: Voice Announce lässt die Ansage vorher erzeugen und setzt den Gong davor. So entsteht keine Lücke, während der Lautsprecher die Ansage abholt. Die Pause dazwischen stellst du in den Einstellungen unter **„Pause zwischen Gong und Ansage“** ein (Standard 150 ms). Klappt das Vorab-Erzeugen nicht, spielt die Integration Gong und Ansage wie früher nacheinander ab.

In den Einstellungen der Integration legst du je einen Standard für **Sprachnachrichten** und für **Text-Ansagen** fest. Eine Ansage in einer Automation kann ihn mit `chime_sound` überschreiben:

```yaml
action: voice_announce.say
data:
  message: "Die Waschmaschine ist fertig"
  chime_sound: aufmerksam
```

Schnelltasten können in YAML einen eigenen Gong bekommen:

```yaml
presets:
  - Essen ist fertig!
  - { text: "Bitte mal kommen", chime_sound: aufmerksam }
```

## Upload-API (für Kurzbefehle und Hardware)

`POST /api/voice_announce/upload`, mit Long-Lived Token als `Authorization: Bearer …`. Die Audiodatei steht im Body, als WAV, MP3 oder M4A, roh oder als Formular-Datei.

Optionale Query-Parameter:

- `entity_id`: kommagetrennt
- `volume`: 0–100
- `area_id`, `floor_id`, `label_id`, `device_id`: wie `entity_id`, kommagetrennt
- `chime`: 1 oder 0
- `chime_sound`: Name des Gongs, z. B. `sanft` oder `glocke`
- `source`: freier Text für das Ereignis

## iPhone und Apple Watch

**Text von der Uhr per Diktat:** Kurzbefehl mit „Text diktieren“ → „Inhalte von URL abrufen“

- URL: `https://<deine-ha-adresse>/api/services/voice_announce/say`
- Methode: POST
- Header: `Authorization: Bearer <TOKEN>`
- JSON-Body: `message` = *Diktierter Text*, `entity_id` = `media_player.wohnzimmer`

Unter „Auf Apple Watch anzeigen“ wird der Kurzbefehl auch auf der Uhr angeboten.

**Eigene Stimme vom iPhone:** Kurzbefehl mit „Audio aufnehmen“ → „Inhalte von URL abrufen“

- URL: `https://<deine-ha-adresse>/api/voice_announce/upload?entity_id=media_player.wohnzimmer`
- Methode: POST
- Body: *Datei* = Aufnahme

Den Kurzbefehl kannst du auf die Aktionstaste legen.

## Piper (lokale Sprachausgabe)

Für Home Assistant im Docker-Container läuft Piper als eigener Container:

```yaml
services:
  piper:
    image: rhasspy/wyoming-piper
    command: --voice de_DE-thorsten-medium
    volumes:
      - ./data:/data
    ports:
      - "10200:10200"
    restart: unless-stopped
```

Danach in HA die Integration **Wyoming Protocol** mit Host und Port 10200 hinzufügen und in Voice Announce Piper als TTS-Engine wählen, Sprache `de_DE`.

## Garmin (z. B. Venu 4)

Connect-IQ-Apps haben keinen Zugriff aufs Mikrofon. Freies Sprechen geht deshalb nicht, aber feste Ansagen. Dafür legst du Skripte an und löst sie mit der Connect-IQ-App „Home Assistant“ aus:

```yaml
script:
  durchsage_essen:
    alias: "Durchsage – Essen ist fertig"
    sequence:
      - action: voice_announce.say
        data:
          message: "Das Essen ist fertig!"
  durchsage_wiederholen:
    alias: "Durchsage – letzte wiederholen"
    sequence:
      - action: voice_announce.replay_last
```

## Entwicklung

```bash
pip install pytest-homeassistant-custom-component mutagen ha-ffmpeg
pytest
```

Lizenz: MIT
