"""Audio conversion helpers used by device `/ws` flow.

Goal: best-effort conversion of raw Opus packets (one packet per WS binary frame)
into PCM/WAV for upstream ASR services that don't accept raw Opus.

This module keeps dependencies optional:
- If `opuslib` is available at runtime, it will be used to decode packets.
- Otherwise, callers can fallback to mock ASR.
"""

from __future__ import annotations

import io
import wave


class OpusDecodeUnavailable(RuntimeError):
    pass


class OpusEncodeUnavailable(RuntimeError):
    pass


def create_opus_decoder(sample_rate_hz: int = 16000, channels: int = 1):
    try:
        from opuslib import Decoder  # type: ignore
    except Exception as exc:  # pragma: no cover
        raise OpusDecodeUnavailable(
            "opuslib is not available. Install `opuslib` and ensure `libopus` is present."
        ) from exc

    return Decoder(sample_rate_hz, channels)


def create_opus_encoder(sample_rate_hz: int = 16000, channels: int = 1):
    try:
        from opuslib import Encoder  # type: ignore
    except Exception as exc:  # pragma: no cover
        raise OpusEncodeUnavailable(
            "opuslib is not available. Install `opuslib` and ensure `libopus` is present."
        ) from exc

    return Encoder(sample_rate_hz, channels, "audio")


def decode_opus_packet_to_pcm(
    decoder,
    packet: bytes,
    sample_rate_hz: int = 16000,
) -> bytes:
    if not packet:
        return b""

    # Opus supports 2.5/5/10/20/40/60ms frames; some implementations can use up to 120ms.
    max_frame_ms = 120
    frame_size = int(sample_rate_hz * max_frame_ms / 1000)
    return decoder.decode(packet, frame_size)


def decode_opus_packets_to_wav(
    packets: list[bytes],
    sample_rate_hz: int = 16000,
    channels: int = 1,
) -> bytes:
    """Decode a list of raw Opus packets to WAV bytes (PCM s16le).

    Assumptions:
    - Each element in `packets` is a complete Opus packet (boundary-preserving).
    - Output is PCM s16le wrapped in WAV container.
    """
    decoder = create_opus_decoder(sample_rate_hz, channels)
    pcm = bytearray()

    for packet in packets:
        if not packet:
            continue
        pcm.extend(decode_opus_packet_to_pcm(decoder, packet, sample_rate_hz))

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)  # s16le
        wav.setframerate(sample_rate_hz)
        wav.writeframes(bytes(pcm))

    return buffer.getvalue()


def encode_pcm_to_opus_packets(
    pcm: bytes,
    sample_rate_hz: int = 16000,
    channels: int = 1,
    frame_ms: int = 20,
    bitrate: int = 24000,
) -> list[bytes]:
    if frame_ms <= 0:
        raise ValueError("frame_ms must be positive")

    encoder = create_opus_encoder(sample_rate_hz, channels)
    try:
        encoder.bitrate = bitrate
    except Exception:
        # Some libopus builds reject explicit bitrate settings; default is acceptable.
        pass

    samples_per_frame = int(sample_rate_hz * frame_ms / 1000)
    frame_bytes = samples_per_frame * channels * 2
    packets: list[bytes] = []

    for offset in range(0, len(pcm), frame_bytes):
        chunk = pcm[offset : offset + frame_bytes]
        if len(chunk) < frame_bytes:
            chunk = chunk + b"\x00" * (frame_bytes - len(chunk))
        packets.append(encoder.encode(chunk, samples_per_frame))

    return packets
