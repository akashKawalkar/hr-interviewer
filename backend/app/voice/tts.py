"""The interviewer's voice: a recorded file if there is one, otherwise Kokoro."""

import hashlib
import logging
import re
import threading
import time
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

from app.voice import MODELS_DIR, RECORDED_DIR
from app.voice.audio import write_wav

MODEL = MODELS_DIR / "kokoro-v1.0.int8.onnx"
VOICES = MODELS_DIR / "voices-v1.0.bin"
VOICE = "af_heart"  # American female
CACHE_SIZE = 40
SHORT = 30  # characters; a shorter sentence is spoken with the next one

_cache: OrderedDict[str, bytes] = OrderedDict()
_lock = threading.Lock()  # one line at a time: two at once are slower and use more memory


class VoiceUnavailable(RuntimeError):
    """The browser then reads the text with its own voice."""


def line_file(text: str) -> Path:
    """Where a recording of this exact text belongs, for example voice_lines/got-it-1a2b3c4d.wav."""
    words = "-".join(re.findall(r"[a-z0-9]+", text.lower())[:6]) or "line"
    return RECORDED_DIR / f"{words}-{hashlib.sha256(text.encode()).hexdigest()[:8]}.wav"


@lru_cache
def _kokoro():
    if not MODEL.exists() or not VOICES.exists():
        raise VoiceUnavailable("the voice model is not downloaded")
    from kokoro_onnx import Kokoro

    return Kokoro(str(MODEL), str(VOICES))


def parts(text: str) -> list[str]:
    """Sentences, so the first can play while the rest are made. Short ones are joined up."""
    if line_file(text).exists():  # a recording covers the whole message
        return [text]
    joined: list[str] = []
    for sentence in filter(None, (s.strip() for s in re.split(r"(?<=[.?!])\s+|\n+", text))):
        if joined and len(joined[-1]) < SHORT:
            joined[-1] += f" {sentence}"
        else:
            joined.append(sentence)
    return joined or [text]


def speak(text: str) -> bytes:
    """WAV of the text."""
    recorded = line_file(text)
    if recorded.exists():
        return recorded.read_bytes()
    with _lock:
        if text in _cache:
            return _cache[text]
        started = time.perf_counter()
        try:
            samples, rate = _kokoro().create(text, voice=VOICE, speed=1.0, lang="en-us")
        except VoiceUnavailable:
            raise
        except Exception as error:
            raise VoiceUnavailable(f"could not generate speech ({type(error).__name__})") from error
        logging.getLogger("uvicorn.error").info(
            "voice: %d characters in %.1f s", len(text), time.perf_counter() - started
        )
        wav = write_wav(samples, rate)
        _cache[text] = wav
        if len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
        return wav
