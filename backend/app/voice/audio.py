"""The browser sends, and we play back, 16-bit mono WAV."""

import io
import wave

import numpy as np

RATE = 16000  # what the browser records, and what Smart Turn and Whisper expect


class AudioError(ValueError):
    pass


def read_wav(data: bytes) -> np.ndarray:
    """Samples between -1 and 1. Only 16 kHz 16-bit mono is accepted."""
    try:
        with wave.open(io.BytesIO(data)) as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (RATE, 1, 2):
                raise AudioError("The recording must be 16 kHz mono 16-bit WAV.")
            frames = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError) as error:
        raise AudioError("That is not a WAV recording.") from error
    if not frames:
        raise AudioError("The recording is empty.")
    return np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768


def write_wav(samples: np.ndarray, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    return out.getvalue()
