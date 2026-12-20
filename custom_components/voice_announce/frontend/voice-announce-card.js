/*
 * Voice Announce Card – Push-to-talk und Text-Ansagen für Home Assistant.
 *
 * type: custom:voice-announce-card
 * title: Durchsage            (optional)
 * entities:                   (optional; sonst Label "sonos", sonst alle Sonos, sonst alle Mediaplayer)
 *   - media_player.wohnzimmer
 * show_text: true             (optional, Textfeld für TTS)
 * volume: 40                  (optional, sonst Integrations-Standard)
 * chime: true                 (optional, sonst Integrations-Standard)
 * chime_voice: sanft          (optional, Gong für Push-to-Talk)
 * chime_text: glocke          (optional, Gong für das Textfeld)
 * chime_presets: ding_dong    (optional, Gong für die Schnelltasten)
 * presets:                    (Text oder {text, chime_sound})
 *   - Essen ist fertig!
 *   - { text: "Bitte kommen", chime_sound: aufmerksam }
 * max_seconds: 120            (optional)
 */

const TARGET_RATE = 24000;
const CARD_VERSION = "1.1.0b4";
const CHIME_OPTIONS = [
  { value: "sanft", label: "Sanft" },
  { value: "sanft_weich", label: "Sanft (weich einblendend)" },
  { value: "ding_dong", label: "Ding-Dong" },
  { value: "drei_ton", label: "Drei-Ton" },
  { value: "glocke", label: "Glocke" },
  { value: "hauch", label: "Hauch" },
  { value: "schimmer", label: "Schimmer" },
  { value: "aufwind", label: "Aufwind" },
  { value: "aufmerksam", label: "Aufmerksam (Warnung)" },
  { value: "none", label: "Kein Gong" },
];

class VoiceAnnounceCard extends HTMLElement {
  setConfig(config) {
    // recorder: auto | mediarecorder | webaudio; processing: Echo-/Rauschunterdrueckung des Geraets
    this._config = { show_text: true, max_seconds: 120, recorder: "auto", processing: false, debug: false, show_volume: true,
      preselect: "none", remember_selection: false, ...config };
    this._selected = null;
    this._built = false;
  }

  static getConfigElement() {
    return document.createElement("voice-announce-card-editor");
  }

  static getStubConfig() {
    return { title: "Durchsage" };
  }

  getCardSize() {
    return this._config && this._config.show_text ? 5 : 4;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._built) this._build();
    this._renderChips();
  }

  // ---------- Lautsprecher ----------
  _entities() {
    const hass = this._hass;
    if (this._config.entities && this._config.entities.length) {
      return this._config.entities.map((e) => (typeof e === "string" ? e : e.entity));
    }
    const all = Object.keys(hass.states).filter((e) => e.startsWith("media_player."));
    const reg = hass.entities || {};
    // 1. eigenes Label "sonos"  2. alle Lautsprecher der Sonos-Integration  3. alle Mediaplayer
    const labeled = all.filter((e) => (reg[e]?.labels || []).includes("sonos"));
    if (labeled.length) return labeled;
    const sonos = all.filter((e) => reg[e]?.platform === "sonos");
    return sonos.length ? sonos : all;
  }

  _name(entityId) {
    const conf = (this._config.entities || []).find((e) => typeof e === "object" && e.entity === entityId);
    if (conf && conf.name) return conf.name;
    const st = this._hass.states[entityId];
    return (st && st.attributes.friendly_name) || entityId;
  }

  // ---------- UI ----------
  _build() {
    this._built = true;
    const root = this.attachShadow ? (this.shadowRoot || this.attachShadow({ mode: "open" })) : this;
    root.innerHTML = `
      <style>
        ha-card { padding: 16px; }
        .title { font-size: 1.2em; font-weight: 500; margin-bottom: 12px; }
        .vol { display: flex; align-items: center; gap: 10px; margin: 0 0 16px; }
        .vol-slider { flex: 1; accent-color: var(--primary-color); height: 28px; }
        .vol-val { min-width: 3.2em; text-align: right; font-variant-numeric: tabular-nums;
                   color: var(--secondary-text-color); }
        .presets { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin-top: 12px; }
        .presets:empty { display: none; }
        .preset { border: none; border-radius: 16px; padding: 8px 14px; cursor: pointer; font-size: .9em;
                  background: var(--secondary-background-color, #eee); color: var(--primary-text-color); }
        .preset:active { transform: scale(.96); }
        .preset:disabled { opacity: .4; cursor: default; }
        .chips { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }
        .chip { border: 1px solid var(--divider-color); border-radius: 16px; padding: 6px 12px;
                cursor: pointer; user-select: none; font-size: 0.9em; background: none;
                color: var(--primary-text-color); }
        .chip.on { background: var(--primary-color); color: var(--text-primary-color, #fff);
                   border-color: var(--primary-color); }
        .chip.off { opacity: .4; }
        .ptt-wrap { display: flex; flex-direction: column; align-items: center; gap: 8px; }
        .ptt { width: 120px; height: 120px; border-radius: 50%; border: none; cursor: pointer;
               background: var(--primary-color); color: var(--text-primary-color, #fff);
               font-size: 15px; font-weight: 500; touch-action: none; user-select: none;
               -webkit-user-select: none; -webkit-touch-callout: none;
               box-shadow: 0 2px 6px rgba(0,0,0,.25); transition: transform .1s, background .2s; }
        .ptt.rec { background: var(--error-color, #db4437); transform: scale(1.08); }
        .ptt:disabled, .ptt.off { opacity: .4; }
        .text button:disabled { opacity: .4; cursor: default; }
        .ver { position: absolute; right: 12px; top: 8px; font-size: 10px; opacity: .4; }
        ha-card { position: relative; }
        .dbg { display: flex; gap: 8px; flex-wrap: wrap; justify-content: center; }
        .dbg[hidden] { display: none; }
        .dbg button { font-size: .8em; padding: 6px 10px; border-radius: 14px; cursor: pointer;
                      border: 1px solid var(--divider-color); background: none; color: var(--primary-text-color); }
        .status { min-height: 1.4em; font-size: .9em; color: var(--secondary-text-color); text-align: center; }
        .text { display: flex; gap: 8px; margin-top: 16px; }
        .text input { flex: 1; padding: 10px; border-radius: 8px; border: 1px solid var(--divider-color);
                      background: var(--card-background-color); color: var(--primary-text-color); font-size: 1em; }
        .text button { padding: 0 16px; border-radius: 8px; border: none; cursor: pointer;
                       background: var(--primary-color); color: var(--text-primary-color, #fff); }
      </style>
      <ha-card>
        <div class="ver">v${CARD_VERSION}</div>
        ${this._config.title ? `<div class="title"></div>` : ""}
        <div class="chips"></div>
        ${this._config.show_volume ? `
        <div class="vol">
          <span class="vol-icon">🔊</span>
          <input type="range" min="5" max="100" step="5" class="vol-slider" aria-label="Lautstärke">
          <span class="vol-val"></span>
        </div>` : ""}
        <div class="ptt-wrap">
          <button class="ptt">Halten<br>zum Sprechen</button>
          <div class="status"></div>
          ${this._config.debug ? `<div class="dbg" hidden>
            <button class="play-local">▶ Aufnahme (iPhone)</button>
            <button class="play-ha">▶ Umgewandelt (HA)</button>
          </div>` : ""}
        </div>
        <div class="presets"></div>
        ${this._config.show_text ? `
        <div class="text">
          <input type="text" placeholder="Text ansagen …" enterkeyhint="send">
          <button class="send">Ansagen</button>
        </div>` : ""}
      </ha-card>`;
    // Titel als Text setzen, nie als HTML (Konfiguration darf kein Markup einschleusen)
    const titleEl = root.querySelector(".title");
    if (titleEl) titleEl.textContent = this._config.title;
    this._root = root;
    if (this._config.show_volume) {
      const slider = root.querySelector(".vol-slider");
      const label = root.querySelector(".vol-val");
      let initial = this._config.volume ?? 35;
      try {
        const stored = window.localStorage.getItem(this._storeKey());
        if (stored !== null && !isNaN(+stored)) initial = +stored;
      } catch (e) {}
      this._volume = initial;
      slider.value = initial;
      label.textContent = `${initial} %`;
      slider.addEventListener("input", () => {
        this._volume = +slider.value;
        label.textContent = `${slider.value} %`;
      });
      slider.addEventListener("change", () => {
        try { window.localStorage.setItem(this._storeKey(), String(this._volume)); } catch (e) {}
      });
    }
    if (this._config.debug) {
      root.querySelector(".play-local").addEventListener("click", () => this._playUrl(this._lastLocalUrl));
      root.querySelector(".play-ha").addEventListener("click", () => this._playUrl(this._lastHaUrl));
    }
    const presetBox = root.querySelector(".presets");
    (this._config.presets || []).forEach((p) => {
      const text = String((p && typeof p === "object" ? p.text : p) || "").trim();
      if (!text) return;
      const sound = (p && typeof p === "object" && p.chime_sound) || this._config.chime_presets;
      const b = document.createElement("button");
      b.className = "preset";
      b.textContent = text;
      b.addEventListener("click", () => this._sayText(text, sound));
      presetBox.appendChild(b);
    });
    const ptt = root.querySelector(".ptt");
    ptt.addEventListener("pointerdown", (ev) => { ev.preventDefault(); ptt.setPointerCapture?.(ev.pointerId); this._start(); });
    ["pointerup", "pointercancel"].forEach((t) => ptt.addEventListener(t, (ev) => { ev.preventDefault(); this._stop(); }));
    ptt.addEventListener("contextmenu", (ev) => ev.preventDefault());
    if (this._config.show_text) {
      const input = root.querySelector(".text input");
      root.querySelector(".send").addEventListener("click", () => this._say(input));
      input.addEventListener("keydown", (ev) => { if (ev.key === "Enter") this._say(input); });
    }
  }

  _initialSelection(ents) {
    if (this._config.remember_selection) {
      try {
        const stored = JSON.parse(window.localStorage.getItem(this._storeKey("rooms")) || "null");
        if (Array.isArray(stored)) return new Set(stored.filter((e) => ents.includes(e)));
      } catch (e) {}
    }
    const pre = this._config.preselect;
    if (pre === "all") return new Set(ents);
    if (Array.isArray(pre)) return new Set(pre.filter((e) => ents.includes(e)));
    if (typeof pre === "string" && pre.includes(".")) return new Set(ents.includes(pre) ? [pre] : []);
    return new Set();
  }

  _saveSelection() {
    this._updateEnabled();
    if (!this._config.remember_selection) return;
    try { window.localStorage.setItem(this._storeKey("rooms"), JSON.stringify([...this._selected])); } catch (e) {}
  }

  _updateEnabled() {
    if (!this._root) return;
    const none = !this._targets().length;
    const ptt = this._root.querySelector(".ptt");
    if (ptt) ptt.classList.toggle("off", none);
    const send = this._root.querySelector(".send");
    if (send) send.disabled = none;
    this._root.querySelectorAll(".preset").forEach((b) => { b.disabled = none; });
    const st = this._root.querySelector(".status");
    if (none && st && !st.textContent) this._status("Bitte zuerst einen Raum wählen");
    if (!none && st && st.textContent === "Bitte zuerst einen Raum wählen") this._status("");
  }

  _storeKey(kind = "volume") {
    return `voice-announce-${kind}:${this._config.title || "default"}`;
  }

  _currentVolume() {
    if (this._config.show_volume && this._volume != null) return this._volume;
    return this._config.volume;
  }

  _renderChips() {
    const ents = this._entities();
    if (!this._selected) this._selected = this._initialSelection(ents);
    const chips = this._root.querySelector(".chips");
    const key = ents.join(",") + "|" + [...this._selected].join(",") +
      "|" + ents.map((e) => this._hass.states[e]?.state).join(",");
    if (key === this._chipKey) return;
    this._chipKey = key;
    chips.innerHTML = "";
    const allOn = ents.every((e) => this._selected.has(e));
    chips.appendChild(this._chip("Alle", allOn, () => {
      this._selected = allOn ? new Set() : new Set(ents);
      this._saveSelection();
      this._renderChips();
    }));
    ents.forEach((e) => {
      const unavailable = !this._hass.states[e] || this._hass.states[e].state === "unavailable";
      const c = this._chip(this._name(e), this._selected.has(e), () => {
        this._selected.has(e) ? this._selected.delete(e) : this._selected.add(e);
        this._saveSelection();
        this._renderChips();
      });
      if (unavailable) c.classList.add("off");
      chips.appendChild(c);
    });
    this._updateEnabled();
  }

  _chip(label, on, onClick) {
    const b = document.createElement("button");
    b.className = "chip" + (on ? " on" : "");
    b.textContent = label;
    b.addEventListener("click", onClick);
    return b;
  }

  _status(text) {
    this._root.querySelector(".status").textContent = text || "";
  }

  _targets() {
    return [...this._selected].filter((e) => this._hass.states[e]?.state !== "unavailable");
  }

  // ---------- Text ----------
  async _say(input) {
    const message = input.value.trim();
    if (!message) return;
    if (await this._sayText(message, this._config.chime_text)) input.value = "";
  }

  async _sayText(message, chimeSound) {
    const targets = this._targets();
    if (!targets.length) return this._status("Bitte zuerst einen Raum wählen");
    const data = { message, entity_id: targets };
    const vol = this._currentVolume();
    if (vol != null) data.volume = vol;
    if (this._config.chime != null) data.chime = this._config.chime;
    if (this._config.voice) data.voice = this._config.voice;
    if (chimeSound) data.chime_sound = chimeSound;
    this._status("Sende …");
    try {
      await this._hass.callService("voice_announce", "say", data);
      this._status(`Angesagt ✓ „${message}“`);
      return true;
    } catch (err) {
      this._status("Fehler: " + (err.message || err));
      return false;
    }
  }

  // ---------- Push-to-talk ----------
  // Das Mikrofon wird einmal geoeffnet und wiederverwendet (die iOS-WebView haengt,
  // wenn getUserMedia erneut aufgerufen wird). Aufgenommen wird bevorzugt mit
  // MediaRecorder (iOS: AAC/MP4), sonst per Web Audio als WAV. Der Server wandelt
  // alles in MP3 um. Freigabe nach 60 s ohne Benutzung oder im Hintergrund.
  _micAlive() {
    return this._mic && this._mic.stream.getAudioTracks().some((t) => t.readyState === "live");
  }

  async _openMic() {
    if (this._micAlive()) return this._mic;
    this._closeMic();
    const media = navigator.mediaDevices.getUserMedia({
      audio: this._config.processing
        ? { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
        : { echoCancellation: false, noiseSuppression: false, autoGainControl: true },
    });
    let stream;
    try {
      stream = await Promise.race([
        media,
        new Promise((_, rej) => setTimeout(() => rej(new Error(
          "keine Antwort – App neu starten bzw. iOS-Einstellungen → Home Assistant → Mikrofon prüfen")), 8000)),
      ]);
    } catch (err) {
      media.then((st) => st.getTracks().forEach((t) => t.stop())).catch(() => {});
      throw err;
    }
    const want = this._config.recorder;
    const mode = want === "webaudio" ? "wa" : (want === "mediarecorder" || window.MediaRecorder) && window.MediaRecorder ? "mr" : "wa";
    const mic = { stream, mode };
    if (mic.mode === "wa") {
      const AC = window.AudioContext || window.webkitAudioContext;
      mic.ctx = new AC();
      mic.ctx.resume().catch(() => {});
      mic.source = mic.ctx.createMediaStreamSource(stream);
      mic.proc = mic.ctx.createScriptProcessor(4096, 1, 1);
      mic.proc.onaudioprocess = (e) => { if (mic.sink) mic.sink.push(new Float32Array(e.inputBuffer.getChannelData(0))); };
      mic.source.connect(mic.proc);
      mic.proc.connect(mic.ctx.destination);
    }
    this._mic = mic;
    if (!this._visHandler) {
      this._visHandler = () => { if (document.hidden && !this._rec) this._closeMic(); };
      document.addEventListener("visibilitychange", this._visHandler);
    }
    return mic;
  }

  _closeMic() {
    clearTimeout(this._idleTimer);
    const mic = this._mic;
    this._mic = null;
    if (!mic) return;
    try { mic.proc && mic.proc.disconnect(); } catch (e) {}
    try { mic.source && mic.source.disconnect(); } catch (e) {}
    try { mic.stream.getTracks().forEach((t) => t.stop()); } catch (e) {}
    try { mic.ctx && mic.ctx.close(); } catch (e) {}
  }

  _scheduleIdleClose() {
    clearTimeout(this._idleTimer);
    this._idleTimer = setTimeout(() => { if (!this._rec) this._closeMic(); }, 60000);
  }

  disconnectedCallback() {
    this._closeMic();
    if (this._visHandler) document.removeEventListener("visibilitychange", this._visHandler);
    this._visHandler = null;
  }

  async _start() {
    if (this._rec) return;
    if (!this._targets().length) return this._status("Bitte zuerst einen Raum wählen");
    if (!navigator.mediaDevices?.getUserMedia) {
      return this._status("Mikrofon nicht verfügbar – Dashboard über HTTPS öffnen");
    }
    clearTimeout(this._idleTimer);
    const rec = { chunks: [], released: false, started: Date.now(), live: false };
    this._rec = rec;
    this._root.querySelector(".ptt").classList.add("rec");
    if (!this._micAlive()) this._status("Mikrofon wird geöffnet …");
    try {
      const mic = await this._openMic();
      if (rec.released) {
        this._rec = null;
        this._resetButton();
        this._scheduleIdleClose();
        return this._status("Bereit – Taste gedrückt halten, während du sprichst");
      }
      rec.mode = mic.mode;
      if (mic.mode === "mr") {
        rec.mr = new MediaRecorder(mic.stream);
        rec.mr.ondataavailable = (e) => { if (e.data && e.data.size) rec.chunks.push(e.data); };
        rec.done = new Promise((res) => { rec.mr.onstop = res; });
        // Ohne Zeitscheibe aufnehmen: Safari schreibt sonst in jedes Stueck einen eigenen
        // MP4-Kopf, und ffmpeg liest nur das erste Stueck (Stimme fehlt nach dem Anfang).
        rec.mr.start();
      } else {
        if (mic.ctx.state !== "running") mic.ctx.resume().catch(() => {});
        rec.rate = mic.ctx.sampleRate;
        mic.sink = rec.chunks;
      }
      rec.started = Date.now();
      rec.live = true;
      this._tick(rec);
    } catch (err) {
      this._closeMic();
      this._rec = null;
      this._resetButton();
      this._status("Kein Mikrofonzugriff: " + (err.message || err));
    }
  }

  _tick(rec) {
    if (this._rec !== rec || rec.released) return;
    const s = (Date.now() - rec.started) / 1000;
    this._status(`● Aufnahme ${s.toFixed(0)} s – loslassen zum Senden`);
    if (s >= this._config.max_seconds) return this._stop();
    setTimeout(() => this._tick(rec), 250);
  }

  async _stop() {
    const rec = this._rec;
    if (!rec) return;
    rec.released = true;
    if (!rec.live) return; // Mikrofon war noch nicht offen
    this._rec = null;
    this._resetButton();
    this._scheduleIdleClose();
    const duration = (Date.now() - rec.started) / 1000;
    let blob;
    if (rec.mode === "mr") {
      try { rec.mr.stop(); } catch (e) {}
      await Promise.race([rec.done, new Promise((r) => setTimeout(r, 2000))]);
      blob = new Blob(rec.chunks, { type: rec.mr.mimeType || "audio/mp4" });
    } else {
      if (this._mic) this._mic.sink = null;
      const samples = merge(rec.chunks);
      if (!samples.length) {
        return this._status(`Keine Audiodaten empfangen (Web Audio, ${this._mic?.ctx?.state}) – bitte melden`);
      }
      blob = encodeWav(downsample(samples, rec.rate, TARGET_RATE), TARGET_RATE);
    }
    if (duration < 0.5) return this._status("Zu kurz – Taste gedrückt halten, während du sprichst");
    if (blob.size < 1000) {
      return this._status(`Aufnahme leer (${blob.size} Bytes, ${rec.mode}) – bitte melden`);
    }
    this._lastDuration = duration;
    this._lastInfo = `${duration.toFixed(1)} s, ${Math.round(blob.size / 1024)} KB, ${rec.mode === "mr" ? (blob.type || "mr") : "wav"}`;
    await this._upload(blob);
  }

  _resetButton() {
    this._root.querySelector(".ptt").classList.remove("rec");
  }

  _playUrl(url) {
    if (!url) return;
    try { if (this._player) this._player.pause(); } catch (e) {}
    this._player = new Audio(url);
    this._player.play().catch((err) => this._status("Abspielen fehlgeschlagen: " + (err.message || err)));
  }

  async _upload(wav) {
    if (this._lastLocalUrl) URL.revokeObjectURL(this._lastLocalUrl);
    this._lastLocalUrl = URL.createObjectURL(wav);
    this._lastHaUrl = null;
    const params = new URLSearchParams({ entity_id: this._targets().join(","), source: "card" });
    if (this._lastDuration) params.set("duration", this._lastDuration.toFixed(1));
    const vol = this._currentVolume();
    if (vol != null) params.set("volume", vol);
    if (this._config.chime != null) params.set("chime", this._config.chime ? "1" : "0");
    if (this._config.chime_voice) params.set("chime_sound", this._config.chime_voice);
    const path = `/api/voice_announce/upload?${params}`;
    const init = { method: "POST", headers: { "Content-Type": (wav.type || "audio/wav").split(";")[0] }, body: wav };
    this._status("Sende …");
    try {
      let resp;
      if (this._hass.fetchWithAuth) {
        resp = await this._hass.fetchWithAuth(path, init);
      } else {
        init.headers.Authorization = `Bearer ${this._hass.auth.data.access_token}`;
        resp = await fetch(path, init);
      }
      if (!resp.ok) {
        let msg = resp.status;
        try { msg = (await resp.json()).message || msg; } catch (e) {}
        throw new Error(msg);
      }
      let info = {};
      try { info = await resp.json(); } catch (e) {}
      this._lastHaUrl = info.url || null;
      const lvl = info.mean_volume != null
        ? ` · Pegel Ø ${info.mean_volume} dB, max ${info.max_volume} dB, +${info.gain_db ?? 0} dB`
        : "";
      const silent = info.max_volume != null && info.max_volume < -50 ? " ⚠️ praktisch still" : "";
      const cut = info.duration != null && this._lastDuration && info.duration < this._lastDuration * 0.6
        ? ` ⚠️ HA liest nur ${info.duration} s` : "";
      this._status(`Gesendet ✓ (${this._lastInfo || ""}${lvl})${silent}${cut}`);
      const dbg = this._root.querySelector(".dbg");
      if (dbg) dbg.hidden = false;
    } catch (err) {
      this._status("Fehler: " + (err.message || err));
    }
  }
}

// ---------- Audio-Hilfen ----------
function merge(chunks) {
  const len = chunks.reduce((n, c) => n + c.length, 0);
  const out = new Float32Array(len);
  let off = 0;
  for (const c of chunks) { out.set(c, off); off += c.length; }
  return out;
}

function downsample(input, from, to) {
  if (to >= from) return input;
  const ratio = from / to;
  const out = new Float32Array(Math.floor(input.length / ratio));
  for (let i = 0; i < out.length; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(input.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = start; j < end; j++) sum += input[j];
    out[i] = sum / Math.max(1, end - start);
  }
  return out;
}

function encodeWav(samples, rate) {
  // leichte Normalisierung, damit leise Aufnahmen hörbar sind
  let peak = 0;
  for (let i = 0; i < samples.length; i++) peak = Math.max(peak, Math.abs(samples[i]));
  const gain = peak > 0.01 ? Math.min(4, 0.9 / peak) : 1;
  const buf = new ArrayBuffer(44 + samples.length * 2);
  const v = new DataView(buf);
  const str = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  str(0, "RIFF"); v.setUint32(4, 36 + samples.length * 2, true); str(8, "WAVE");
  str(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  str(36, "data"); v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i] * gain));
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buf], { type: "audio/wav" });
}

// ---------- Visueller Editor ----------
const EDITOR_LABELS = {
  title: "Titel",
  entities: "Lautsprecher (leer = alle Sonos bzw. alle mit Label „sonos“)",
  preselect: "Vorauswahl beim Öffnen",
  remember_selection: "Letzte Raumauswahl auf diesem Gerät merken",
  show_volume: "Lautstärkeregler anzeigen",
  volume: "Lautstärke (Startwert)",
  show_text: "Textfeld für Text-Ansagen anzeigen",
  presets: "Schnelltasten (je Zeile ein Text)",
  voice: "Stimme für Text-Ansagen (leer = Standard der Integration)",
  chime_voice: "Gong für Push-to-Talk",
  chime_text: "Gong für das Textfeld",
  chime_presets: "Gong für die Schnelltasten",
  max_seconds: "Maximale Aufnahmedauer",
  debug: "Diagnose anzeigen (Pegel, Aufnahme anhören)",
};

class VoiceAnnounceCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._form) this._form.hass = hass;
    if (!this._voicesRequested) {
      this._voicesRequested = true;
      this._loadVoices();
    }
  }

  async _loadVoices() {
    try {
      const res = await this._hass.callWS({
        type: "execute_script",
        sequence: [{ action: "voice_announce.list_voices", response_variable: "r" }, { stop: "ok", response_variable: "r" }],
      });
      const voices = Object.values(res?.response?.voices || {}).flat();
      if (voices.length) {
        this._voices = voices;
        this._render();
      }
    } catch (e) { /* Engine ohne Stimmen -> Textfeld bleibt */ }
  }

  _schema() {
    return [
      { name: "title", selector: { text: {} } },
      { name: "entities", selector: { entity: { domain: "media_player", multiple: true } } },
      {
        name: "preselect",
        selector: { select: { mode: "dropdown", options: [
          { value: "none", label: "Kein Raum" },
          { value: "all", label: "Alle Räume" },
        ] } },
      },
      { name: "remember_selection", selector: { boolean: {} } },
      { name: "show_volume", selector: { boolean: {} } },
      { name: "volume", selector: { number: { min: 5, max: 100, step: 5, unit_of_measurement: "%", mode: "slider" } } },
      { name: "show_text", selector: { boolean: {} } },
      { name: "presets", selector: { text: { multiple: true } } },
      this._voices && this._voices.length
        ? { name: "voice", selector: { select: { mode: "dropdown", custom_value: true,
            options: [{ value: "", label: "Standard der Integration" },
                      ...this._voices.map((v) => ({ value: v.id, label: v.name }))] } } }
        : { name: "voice", selector: { text: {} } },
      ...["chime_voice", "chime_text", "chime_presets"].map((name) => ({
        name, selector: { select: { mode: "dropdown",
          options: [{ value: "", label: "Standard der Integration" }, ...CHIME_OPTIONS] } } })),
      { name: "max_seconds", selector: { number: { min: 10, max: 300, step: 10, unit_of_measurement: "s", mode: "box" } } },
      { name: "debug", selector: { boolean: {} } },
    ];
  }

  _data() {
    const c = this._config || {};
    return {
      title: c.title ?? "",
      entities: (c.entities || []).map((e) => (typeof e === "string" ? e : e.entity)),
      preselect: Array.isArray(c.preselect) || (typeof c.preselect === "string" && c.preselect.includes("."))
        ? "none" : (c.preselect || "none"),
      remember_selection: c.remember_selection ?? false,
      show_volume: c.show_volume ?? true,
      volume: c.volume ?? 35,
      show_text: c.show_text ?? true,
      presets: (c.presets || []).map((p) => (p && typeof p === "object" ? p.text : p)),
      voice: c.voice ?? "",
      chime_voice: c.chime_voice ?? "",
      chime_text: c.chime_text ?? "",
      chime_presets: c.chime_presets ?? "",
      max_seconds: c.max_seconds ?? 120,
      debug: c.debug ?? false,
    };
  }

  _render() {
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (s) => EDITOR_LABELS[s.name] || s.name;
      this._form.addEventListener("value-changed", (ev) => this._changed(ev.detail.value));
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.schema = this._schema();
    this._form.data = this._data();
  }

  _changed(value) {
    const old = this._config || {};
    // vorhandene Anzeigenamen (entity + name) behalten
    const names = {};
    (old.entities || []).forEach((e) => { if (typeof e === "object" && e.name) names[e.entity] = e.name; });
    const cfg = { ...old, ...value };
    cfg.entities = (value.entities || []).map((e) => (names[e] ? { entity: e, name: names[e] } : e));
    if (!cfg.entities.length) delete cfg.entities;
    if (!cfg.title) delete cfg.title;
    if (!cfg.voice) delete cfg.voice;
    ["chime_voice", "chime_text", "chime_presets"].forEach((k) => { if (!cfg[k]) delete cfg[k]; });
    // Gong je Schnelltaste aus YAML behalten
    const presetChime = {};
    (old.presets || []).forEach((p) => { if (p && typeof p === "object" && p.chime_sound) presetChime[p.text] = p.chime_sound; });
    cfg.presets = (cfg.presets || []).filter((t) => t && String(t).trim())
      .map((t) => (presetChime[t] ? { text: t, chime_sound: presetChime[t] } : t));
    if (!cfg.presets.length) delete cfg.presets;
    this._config = cfg;
    this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: cfg }, bubbles: true, composed: true }));
  }
}

// ---------- Seitenleisten-Panel ----------
class VoiceAnnouncePanel extends HTMLElement {
  set hass(hass) {
    this._hass = hass;
    this._render();
    if (this._card) this._card.hass = hass;
    if (this._menu) this._menu.hass = hass;
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  set panel(panel) {
    this._panel = panel;
    this._render();
  }

  _render() {
    if (this._built || !this._hass) return;
    this._built = true;
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host { display: block; background: var(--primary-background-color); min-height: 100vh; }
        .toolbar { display: flex; align-items: center; height: var(--header-height, 56px); padding: 0 12px;
                   background: var(--app-header-background-color, var(--primary-color));
                   color: var(--app-header-text-color, var(--text-primary-color, #fff)); font-size: 20px; gap: 8px; }
        .content { max-width: 560px; margin: 0 auto; padding: 16px; }
      </style>
      <div class="toolbar"><span class="menu"></span><span>Durchsage</span></div>
      <div class="content"></div>`;
    this._menu = document.createElement("ha-menu-button");
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    root.querySelector(".menu").appendChild(this._menu);
    this._card = document.createElement("voice-announce-card");
    const cfg = { ...((this._panel && this._panel.config && this._panel.config.card) || {}) };
    delete cfg.title; // Titel steht schon in der Kopfzeile
    this._card.setConfig(cfg);
    this._card.hass = this._hass;
    root.querySelector(".content").appendChild(this._card);
  }
}

if (!customElements.get("voice-announce-card-editor")) {
  customElements.define("voice-announce-card-editor", VoiceAnnounceCardEditor);
}
if (!customElements.get("voice-announce-panel")) {
  customElements.define("voice-announce-panel", VoiceAnnouncePanel);
}

if (!customElements.get("voice-announce-card")) {
  customElements.define("voice-announce-card", VoiceAnnounceCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "voice-announce-card",
    name: "Voice Announce",
    description: "Push-to-talk und Text-Ansagen auf Sonos & Co.",
  });
}
