"""Audio helpers: built-in chime and WAV handling (pure Python, no ffmpeg)."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import math
import struct


@dataclass(frozen=True)
class WavInfo:
    """Basic facts about a PCM WAV file."""

    sample_rate: int
    channels: int
    bits_per_sample: int
    audio_format: int
    data: bytes

    @property
    def duration(self) -> float:
        frame = self.channels * self.bits_per_sample // 8
        if not frame or not self.sample_rate:
            return 0.0
        return len(self.data) / frame / self.sample_rate


def parse_wav(raw: bytes) -> WavInfo | None:
    """Parse a RIFF/WAVE file. Returns None if it is not a readable WAV."""
    if len(raw) < 12 or raw[0:4] != b"RIFF" or raw[8:12] != b"WAVE":
        return None
    pos = 12
    fmt: tuple[int, int, int, int] | None = None
    data: bytes | None = None
    while pos + 8 <= len(raw):
        chunk_id = raw[pos : pos + 4]
        size = struct.unpack("<I", raw[pos + 4 : pos + 8])[0]
        body = raw[pos + 8 : pos + 8 + size]
        if chunk_id == b"fmt " and len(body) >= 16:
            audio_format, channels, rate, _, _, bits = struct.unpack("<HHIIHH", body[:16])
            fmt = (audio_format, channels, rate, bits)
        elif chunk_id == b"data":
            data = body
        pos += 8 + size + (size & 1)
    if fmt is None or data is None:
        return None
    audio_format, channels, rate, bits = fmt
    return WavInfo(rate, channels, bits, audio_format, data)


def build_wav(pcm: bytes, sample_rate: int, channels: int = 1, bits: int = 16) -> bytes:
    """Wrap raw little-endian PCM in a WAV header."""
    block_align = channels * bits // 8
    header = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE"
    header += b"fmt " + struct.pack(
        "<IHHIIHH", 16, 1, channels, sample_rate, sample_rate * block_align, block_align, bits
    )
    header += b"data" + struct.pack("<I", len(pcm))
    return header + pcm


# ---------- Gongs ----------
# Alle Klaenge sind selbst synthetisiert (keine fremden Aufnahmen).
# Note: f=Frequenz, s=Start, d=Dauer, a=Lautstaerke, h=Obertoene,
#       decay=Anschlag mit Abklingen ODER att/rel=Einblenden und Ausklingen, det=Chor
CHIMES: dict[str, dict] = {
    "sanft": {"label": "Sanft", "length": 1.0, "notes": [
        dict(f=783.99, s=0.0, d=0.6, decay=7.0, h=(1, .15)),
        dict(f=1174.66, s=0.16, d=0.8, decay=6.0, h=(1, .15))]},
    "sanft_weich": {"label": "Sanft (weich einblendend)", "length": 0.9, "notes": [
        dict(f=783.99, s=0.0, d=0.9, att=0.12, rel=0.22, h=(1, .15)),
        dict(f=1174.66, s=0.18, d=0.9, att=0.12, rel=0.25, h=(1, .15))]},
    "ding_dong": {"label": "Ding-Dong", "length": 1.6, "notes": [
        dict(f=659.25, s=0.0, d=1.6, decay=3.2, h=(1, .35, .12)),
        dict(f=523.25, s=0.45, d=1.15, decay=3.2, h=(1, .35, .12))]},
    "drei_ton": {"label": "Drei-Ton", "length": 2.0, "notes": [
        dict(f=523.25, s=0.0, d=1.2, decay=3.5, h=(1, .35, .12)),
        dict(f=659.25, s=0.28, d=1.2, decay=3.5, h=(1, .35, .12)),
        dict(f=783.99, s=0.56, d=1.4, decay=3.0, h=(1, .35, .12))]},
    "glocke": {"label": "Glocke", "length": 2.4, "notes": [
        dict(f=392.0, s=0.0, d=2.4, decay=1.8, h=(1, .6, .3, .2, .1))]},
    "hauch": {"label": "Hauch", "length": 1.0, "notes": [
        dict(f=392.0, s=0, d=1.2, att=.35, rel=.25, det=.003),
        dict(f=587.33, s=0, d=1.2, att=.35, rel=.25, det=.003, a=.22),
        dict(f=783.99, s=0, d=1.2, att=.35, rel=.25, det=.003, a=.15)]},
    "schimmer": {"label": "Schimmer", "length": 1.0, "notes": [
        dict(f=1046.5, s=0, d=1.2, att=.3, rel=.35, det=.004, h=(1, .1)),
        dict(f=1567.98, s=.05, d=1.2, att=.3, rel=.3, det=.004, a=.18, h=(1,))]},
    "aufwind": {"label": "Aufwind", "length": 0.8, "glide": (600, 900, 0.45, 0.4, 0.15)},
    "aufmerksam": {"label": "Aufmerksam (Warnung)", "length": 0.6, "notes": [
        dict(f=1318.5, s=0, d=.14, decay=6, h=(1, .2), atk=.003),
        dict(f=1318.5, s=.22, d=.18, decay=6, h=(1, .2), atk=.003)]},
}
DEFAULT_CHIME_SOUND = "sanft"
CHIME_GAP = 0.15  # Stille zwischen Gong und Ansage


def _synth(name: str, rate: int) -> list[float]:
    spec = CHIMES.get(name) or CHIMES[DEFAULT_CHIME_SOUND]
    total = int(spec["length"] * rate)
    buf = [0.0] * total
    if "glide" in spec:
        f0, f1, glide_t, att, rel = spec["glide"]
        ph = 0.0
        for i in range(total):
            t = i / rate
            f = f0 + (f1 - f0) * min(1.0, t / glide_t)
            ph += 2 * math.pi * f / rate
            env = (0.5 - 0.5 * math.cos(math.pi * min(1.0, t / att))) * (math.exp(-(t - att) / rel) if t > att else 1)
            buf[i] = env * (math.sin(ph) + 0.2 * math.sin(2 * ph))
    else:
        for n in spec["notes"]:
            o = int(n["s"] * rate)
            harm, amp, det = n.get("h", (1, .2)), n.get("a", .3), n.get("det", 0.0)
            for i in range(int(n["d"] * rate)):
                if o + i >= total:
                    break
                t = i / rate
                if "decay" in n:
                    env = min(1.0, t / n.get("atk", 0.008)) * math.exp(-n["decay"] * t)
                else:
                    att, rel = n["att"], n["rel"]
                    env = (0.5 - 0.5 * math.cos(math.pi * t / att)) if t < att else math.exp(-(t - att) / rel)
                v = 0.0
                for k, h in enumerate(harm):
                    f = n["f"] * (k + 1)
                    if det:
                        v += h * (math.sin(2 * math.pi * f * t) + math.sin(2 * math.pi * f * (1 + det) * t)) / 2
                    else:
                        v += h * math.sin(2 * math.pi * f * t)
                buf[o + i] += amp * env * v
    peak = max(abs(x) for x in buf) or 1.0
    fade = int(0.03 * rate)  # gegen Knacken am Ende
    for i in range(fade):
        buf[total - fade + i] *= 1 - i / fade
    return [x / peak * 0.85 for x in buf] + [0.0] * int(CHIME_GAP * rate)


@lru_cache(maxsize=32)
def chime_pcm(sample_rate: int = 24000, channels: int = 1, name: str = DEFAULT_CHIME_SOUND) -> bytes:
    """Gong als 16-bit PCM."""
    out = bytearray()
    for x in _synth(name, sample_rate):
        out += struct.pack("<h", int(max(-1.0, min(1.0, x)) * 32767)) * channels
    return bytes(out)


def chime_wav(sample_rate: int = 24000, name: str = DEFAULT_CHIME_SOUND) -> bytes:
    """Stand-alone chime as WAV."""
    return build_wav(chime_pcm(sample_rate, 1, name), sample_rate)


def chime_duration(sample_rate: int = 24000, name: str = DEFAULT_CHIME_SOUND) -> float:
    """Length in seconds, computed without synthesizing (safe in the event loop)."""
    spec = CHIMES.get(name) or CHIMES[DEFAULT_CHIME_SOUND]
    return (int(spec["length"] * sample_rate) + int(CHIME_GAP * sample_rate)) / sample_rate


def prepend_chime(raw: bytes, name: str = DEFAULT_CHIME_SOUND) -> bytes | None:
    """Put the chime in front of a 16-bit PCM WAV, so Sonos plays one single clip.

    Returns None when the file is not a 16-bit PCM WAV (then the caller
    plays chime and message one after the other).
    """
    info = parse_wav(raw)
    if info is None or info.audio_format != 1 or info.bits_per_sample != 16:
        return None
    if info.channels not in (1, 2) or not 8000 <= info.sample_rate <= 48000:
        return None
    pcm = chime_pcm(info.sample_rate, info.channels, name) + info.data
    return build_wav(pcm, info.sample_rate, info.channels)


def sniff_extension(raw: bytes, content_type: str | None) -> tuple[str, str]:
    """Pick file extension and MIME type that Sonos understands."""
    ct = (content_type or "").split(";")[0].strip().lower()
    if raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
        return "wav", "audio/wav"
    if raw[:3] == b"ID3" or (len(raw) > 1 and raw[0] == 0xFF and raw[1] & 0xE0 == 0xE0):
        return "mp3", "audio/mpeg"
    if raw[4:8] == b"ftyp":
        return "m4a", "audio/mp4"
    if raw[:4] == b"fLaC":
        return "flac", "audio/flac"
    if raw[:4] == b"\x1aE\xdf\xa3":
        return "webm", "audio/webm"
    if raw[:4] == b"OggS":
        return "ogg", "audio/ogg"
    mapping = {
        "audio/wav": ("wav", "audio/wav"),
        "audio/x-wav": ("wav", "audio/wav"),
        "audio/mpeg": ("mp3", "audio/mpeg"),
        "audio/mp4": ("m4a", "audio/mp4"),
        "audio/x-m4a": ("m4a", "audio/mp4"),
        "audio/aac": ("aac", "audio/aac"),
    }
    return mapping.get(ct, ("bin", ct or "application/octet-stream"))
