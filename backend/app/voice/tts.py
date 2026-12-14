"""The interviewer's voice: a recorded file if there is one, otherwise Kokoro."""

import hashlib
import logging
import re
import threading
import time
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

from app.voice import CACHE_DIR, MODELS_DIR, RECORDED_DIR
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


def _file_name(text: str) -> str:
    words = "-".join(re.findall(r"[a-z0-9]+", text.lower())[:6]) or "line"
    return f"{words}-{hashlib.sha256(text.encode()).hexdigest()[:8]}.wav"


def line_file(text: str) -> Path:
    """Where a recording of this exact text belongs, for example voice_lines/got-it-1a2b3c4d.wav."""
    return RECORDED_DIR / _file_name(text)


def prepared_file(text: str) -> Path:
    """Where the generated audio of a fixed line is kept. A change of voice gets a new folder."""
    return CACHE_DIR / VOICE / _file_name(text)


@lru_cache
def _kokoro():
    if not MODEL.exists() or not VOICES.exists():
        raise VoiceUnavailable("the voice model is not downloaded")
    from kokoro_onnx import Kokoro

    return Kokoro(str(MODEL), str(VOICES))


def parts(text: str) -> list[str]:
    """Pieces to speak one after another, so the first can play while the rest are made.

    A paragraph never shares a piece with another, so a fixed question sounds the same, and is
    already prepared, whatever comes before it.
    """
    if line_file(text).exists():  # a recording covers the whole message
        return [text]
    pieces: list[str] = []
    for paragraph in filter(None, (p.strip() for p in re.split(r"\n+", text))):
        if line_file(paragraph).exists():
            pieces.append(paragraph)
            continue
        joined: list[str] = []
        for sentence in filter(None, (s.strip() for s in re.split(r"(?<=[.?!])\s+", paragraph))):
            if joined and len(joined[-1]) < SHORT:
                joined[-1] += f" {sentence}"
            else:
                joined.append(sentence)
        pieces += joined
    return pieces or [text]


def load() -> None:
    """Loads the voice model, which takes several seconds, before anyone is waiting."""
    with _lock:
        _kokoro()


def speak(text: str, keep: bool = False) -> bytes:
    """WAV of the text. `keep` saves it to disk: for fixed lines only, never a candidate's name."""
    for ready in (line_file(text), prepared_file(text)):
        if ready.exists():
            return ready.read_bytes()
    with _lock:
        wav = _cache.get(text)
        if wav is None:
            started = time.perf_counter()
            try:
                samples, rate = _kokoro().create(text, voice=VOICE, speed=1.0, lang="en-us")
            except VoiceUnavailable:
                raise
            except Exception as error:
                raise VoiceUnavailable(
                    f"could not generate speech ({type(error).__name__})"
                ) from error
            logging.getLogger("uvicorn.error").info(
                "voice: %d characters in %.1f s", len(text), time.perf_counter() - started
            )
            wav = write_wav(samples, rate)
            _cache[text] = wav
            if len(_cache) > CACHE_SIZE:
                _cache.popitem(last=False)
    if keep:
        target = prepared_file(text)
        target.parent.mkdir(parents=True, exist_ok=True)
        half = target.with_suffix(".part")
        half.write_bytes(wav)
        half.replace(target)  # a stopped server never leaves half a file
    return wav
