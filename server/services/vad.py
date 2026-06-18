"""Server-side VAD helpers for `/ws` listen sessions."""

from __future__ import annotations

from dataclasses import dataclass


class VADUnavailable(RuntimeError):
    pass


@dataclass
class VADFeedResult:
    should_stop: bool
    processed_frames: int
    speech_started: bool
    speech_start_triggered: bool
    silence_frames: int
    silence_ms: int
    last_frame_voiced: bool
    last_rms: float


def _pcm_rms(frame: bytes) -> float:
    try:
        import numpy as np  # type: ignore
    except Exception as exc:  # pragma: no cover
        raise VADUnavailable("numpy is not available") from exc

    if not frame:
        return 0.0
    samples = np.frombuffer(frame, dtype=np.int16)
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(samples.astype(np.float32) ** 2)))


class StreamingVAD:
    """Frame-based VAD endpoint detector.

    Feed PCM s16le bytes continuously; the detector buffers internally and evaluates
    20ms frames using WebRTC VAD. Once speech has started, if tailing silence reaches
    the configured threshold, `feed()` returns `True` to indicate stop.
    """

    def __init__(
        self,
        sample_rate_hz: int = 16000,
        channels: int = 1,
        frame_ms: int = 20,
        vad_mode: int = 2,
        min_speech_frames: int = 2,
        stop_silence_ms: int = 800,
        energy_threshold: float = 120.0,
    ):
        if frame_ms not in {10, 20, 30}:
            raise ValueError("WebRTC VAD supports only 10/20/30ms frames")

        try:
            import webrtcvad  # type: ignore
        except Exception as exc:  # pragma: no cover
            raise VADUnavailable(
                "webrtcvad is not available. Install `webrtcvad-wheels`."
            ) from exc

        self.sample_rate_hz = sample_rate_hz
        self.channels = channels
        self.frame_ms = frame_ms
        self.bytes_per_sample = 2
        self.frame_bytes = int(
            sample_rate_hz * channels * self.bytes_per_sample * frame_ms / 1000
        )
        self.vad = webrtcvad.Vad(vad_mode)
        self.min_speech_frames = min_speech_frames
        self.stop_silence_frames = max(1, stop_silence_ms // frame_ms)
        self.energy_threshold = energy_threshold

        self._pending = bytearray()
        self.speech_started = False
        self._speech_run = 0
        self._silence_run = 0

    def reset(self) -> None:
        self._pending.clear()
        self.speech_started = False
        self._speech_run = 0
        self._silence_run = 0

    def feed(self, pcm_chunk: bytes) -> VADFeedResult:
        """Consume PCM and return endpointing state for this chunk."""
        if not pcm_chunk:
            return VADFeedResult(
                should_stop=False,
                processed_frames=0,
                speech_started=self.speech_started,
                speech_start_triggered=False,
                silence_frames=self._silence_run,
                silence_ms=self._silence_run * self.frame_ms,
                last_frame_voiced=False,
                last_rms=0.0,
            )

        self._pending.extend(pcm_chunk)
        should_stop = False
        speech_start_triggered = False
        processed_frames = 0
        last_frame_voiced = False
        last_rms = 0.0

        while len(self._pending) >= self.frame_bytes:
            frame = bytes(self._pending[: self.frame_bytes])
            del self._pending[: self.frame_bytes]
            processed_frames += 1

            voiced = self.vad.is_speech(frame, self.sample_rate_hz)
            rms = _pcm_rms(frame)
            if rms < self.energy_threshold:
                voiced = False
            last_frame_voiced = voiced
            last_rms = rms

            if voiced:
                self._speech_run += 1
                self._silence_run = 0
                if not self.speech_started and self._speech_run >= self.min_speech_frames:
                    self.speech_started = True
                    speech_start_triggered = True
            else:
                self._speech_run = 0
                if self.speech_started:
                    self._silence_run += 1
                    if self._silence_run >= self.stop_silence_frames:
                        should_stop = True
                        break

        return VADFeedResult(
            should_stop=should_stop,
            processed_frames=processed_frames,
            speech_started=self.speech_started,
            speech_start_triggered=speech_start_triggered,
            silence_frames=self._silence_run,
            silence_ms=self._silence_run * self.frame_ms,
            last_frame_voiced=last_frame_voiced,
            last_rms=last_rms,
        )
