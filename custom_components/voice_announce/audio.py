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


@lru_cache(maxsize=8)
def chime_pcm(sample_rate: int = 24000, channels: int = 1) -> bytes:
    """Two-tone ding-dong (E5 -> C5) with soft harmonics, 16-bit PCM."""
    notes = ((659.25, 0.0), (523.25, 0.45))  # (frequency, start in s)
    length = 1.6
    gap_after = 0.25
    total = int((length + gap_after) * sample_rate)
    samples = [0.0] * total
    for freq, start in notes:
        offset = int(start * sample_rate)
        note_len = int((length - start) * sample_rate)
        for i in range(note_len):
            t = i / sample_rate
            attack = min(1.0, t / 0.008)
            env = attack * math.exp(-3.2 * t)
            val = (
                math.sin(2 * math.pi * freq * t)
                + 0.35 * math.sin(2 * math.pi * freq * 2 * t)
                + 0.12 * math.sin(2 * math.pi * freq * 3 * t)
            )
            idx = offset + i
            if idx < total:
                samples[idx] += 0.32 * env * val
    out = bytearray()
    for s in samples:
        v = int(max(-1.0, min(1.0, s)) * 32767)
        out += struct.pack("<h", v) * channels
    return bytes(out)


def chime_wav(sample_rate: int = 24000) -> bytes:
    """Stand-alone chime as WAV."""
    return build_wav(chime_pcm(sample_rate), sample_rate)


def chime_duration(sample_rate: int = 24000) -> float:
    return len(chime_pcm(sample_rate)) / 2 / sample_rate


def prepend_chime(raw: bytes) -> bytes | None:
    """Put the chime in front of a 16-bit PCM WAV, so Sonos plays one single clip.

    Returns None when the file is not a 16-bit PCM WAV (then the caller
    plays chime and message one after the other).
    """
    info = parse_wav(raw)
    if info is None or info.audio_format != 1 or info.bits_per_sample != 16:
        return None
    if info.channels not in (1, 2) or not 8000 <= info.sample_rate <= 48000:
        return None
    pcm = chime_pcm(info.sample_rate, info.channels) + info.data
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
