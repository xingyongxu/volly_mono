#!/usr/bin/env python3
"""Generate raw Opus packets and verify decode-to-WAV logic.

This script creates a short 16kHz mono sine wave, encodes it into raw Opus packets
(one packet per 20ms frame) using `opuslib`, then decodes packets back to WAV
using `services.audio_convert.decode_opus_packets_to_wav`.

Outputs are written under `data/` (which is gitignored):
- data/raw_opus_packets.bin  (length-prefixed packets)
- data/decoded_from_raw_opus.wav
"""

from __future__ import annotations

import argparse
import base64
import math
import os
import struct
from pathlib import Path

from services.audio_convert import decode_opus_packets_to_wav


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate raw Opus packets and decode to WAV")
    parser.add_argument("--seconds", type=float, default=1.0, help="Audio duration in seconds")
    parser.add_argument("--hz", type=float, default=440.0, help="Sine frequency")
    parser.add_argument("--sample-rate", type=int, default=16000, help="Sample rate (Hz)")
    parser.add_argument("--channels", type=int, default=1, help="Channels")
    parser.add_argument("--frame-ms", type=int, default=20, help="Opus frame size (ms), e.g. 20")
    parser.add_argument("--bitrate", type=int, default=24000, help="Target Opus bitrate")
    parser.add_argument(
        "--opus-lib",
        default="",
        help="Optional path to libopus dylib/so. Example on mac: /opt/brew/opt/opus/lib/libopus.0.dylib",
    )
    return parser.parse_args()


def gen_pcm_s16le_sine(
    seconds: float,
    hz: float,
    sample_rate: int,
    channels: int,
) -> bytes:
    total_samples = int(seconds * sample_rate)
    amplitude = 0.2  # keep it quiet
    pcm = bytearray()
    for n in range(total_samples):
        sample = int(32767 * amplitude * math.sin(2 * math.pi * hz * (n / sample_rate)))
        frame = struct.pack("<h", sample) * channels
        pcm.extend(frame)
    return bytes(pcm)


def encode_to_opus_packets(pcm: bytes, sample_rate: int, channels: int, frame_ms: int, bitrate: int) -> list[bytes]:
    if os.environ.get("OPUS_LIBRARY") is None:
        # Allow users to point opuslib at a non-standard location.
        # opuslib supports OPUS_LIBRARY in many environments.
        pass

    import opuslib  # type: ignore
    from opuslib import Encoder  # type: ignore

    encoder = Encoder(sample_rate, channels, "audio")
    try:
        encoder.bitrate = bitrate
    except opuslib.OpusError as exc:
        print(
            f"WARN: failed to set encoder bitrate={bitrate}, "
            f"falling back to opus default bitrate ({exc})",
            flush=True,
        )

    samples_per_frame = int(sample_rate * frame_ms / 1000)
    bytes_per_sample = 2
    frame_bytes = samples_per_frame * channels * bytes_per_sample

    packets: list[bytes] = []
    for offset in range(0, len(pcm), frame_bytes):
        chunk = pcm[offset : offset + frame_bytes]
        if len(chunk) < frame_bytes:
            # pad last frame with silence
            chunk = chunk + b"\x00" * (frame_bytes - len(chunk))
        packets.append(encoder.encode(chunk, samples_per_frame))
    return packets


def write_length_prefixed_packets(path: Path, packets: list[bytes]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        for pkt in packets:
            f.write(struct.pack(">I", len(pkt)))
            f.write(pkt)


def main() -> int:
    args = parse_args()

    if args.opus_lib:
        os.environ["OPUS_LIBRARY"] = args.opus_lib
        # Also help macOS dynamic linker find it for the current process.
        dyld_path = os.environ.get("DYLD_LIBRARY_PATH", "")
        lib_dir = str(Path(args.opus_lib).parent)
        if lib_dir not in dyld_path.split(":"):
            os.environ["DYLD_LIBRARY_PATH"] = (lib_dir + (":" + dyld_path if dyld_path else ""))

    pcm = gen_pcm_s16le_sine(args.seconds, args.hz, args.sample_rate, args.channels)

    try:
        packets = encode_to_opus_packets(
            pcm,
            sample_rate=args.sample_rate,
            channels=args.channels,
            frame_ms=args.frame_ms,
            bitrate=args.bitrate,
        )
    except ModuleNotFoundError:
        print("ERROR: opuslib not installed. Run: python3 -m pip install opuslib", flush=True)
        return 1

    out_packets = Path("data/raw_opus_packets.bin")
    out_wav = Path("data/decoded_from_raw_opus.wav")
    write_length_prefixed_packets(out_packets, packets)

    wav_bytes = decode_opus_packets_to_wav(
        packets,
        sample_rate_hz=args.sample_rate,
        channels=args.channels,
    )
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    out_wav.write_bytes(wav_bytes)

    # Print a small preview packet to help debug quickly.
    first_b64 = base64.b64encode(packets[0]).decode("ascii") if packets else ""
    print(f"OK: packets={len(packets)} first_packet_len={len(packets[0]) if packets else 0}")
    print(f"wrote: {out_packets} ({out_packets.stat().st_size} bytes)")
    print(f"wrote: {out_wav} ({out_wav.stat().st_size} bytes)")
    print(f"first_packet_base64: {first_b64[:80]}{'...' if len(first_b64) > 80 else ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
