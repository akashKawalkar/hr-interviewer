"""How each spoken answer was delivered: start delay, long pauses, pace and pitch.

For HR only. Nothing here is scored, and no emotion or confidence is inferred. Each candidate is
compared only with their own first answers.
"""

import logging
from collections.abc import Callable
from functools import lru_cache

import numpy as np

from app.voice import audio

LONG_PAUSE_MS = 2000
MIN_TALK_MS = 8000  # shorter answers say too little about how someone speaks
MIN_WORDS = 15
BASELINE = 2  # this many first answers show what is usual for the candidate

# What counts as a clear change. Starting guesses of our own, not from research.
START_TIMES, START_EXTRA_MS = 2.0, 3000
EXTRA_PAUSES = 2
PACE_SHARE = 0.25
PITCH_SEMITONES = 2.0
RANGE_TIMES, RANGE_EXTRA = 1.5, 1.0

PITCH = "F0semitoneFrom27.5Hz_sma3nz_"


@lru_cache
def _extractor():
    """openSMILE, or None if it cannot be loaded: everything else still works without it."""
    try:
        import opensmile

        return opensmile.Smile(
            feature_set=opensmile.FeatureSet.eGeMAPSv02,
            feature_level=opensmile.FeatureLevel.Functionals,
        )
    except Exception as error:
        logging.getLogger("uvicorn.error").warning("openSMILE is not available: %s", error)
        return None


def pitch_available() -> bool:
    return _extractor() is not None


def pitch(samples: np.ndarray) -> dict | None:
    """The middle pitch and how far it moved, both in semitones."""
    extractor = _extractor()
    if extractor is None:
        return None
    row = extractor.process_signal(samples, audio.RATE).iloc[0]
    middle = float(row[PITCH + "percentile50.0"])
    if not middle > 0:  # no voiced sound was found
        return None
    return {"pitch": round(middle, 1), "pitch_range": round(float(row[PITCH + "pctlrange0-2"]), 1)}


def _measure(message: dict) -> dict | None:
    """What the browser timed. None if the answer is too short, or was not spoken."""
    metrics = message.get("metrics") or {}
    voice = metrics.get("voice") or {}
    talk = voice.get("talk_ms") or 0
    words = len(message["content"].split())
    if talk < MIN_TALK_MS or words < MIN_WORDS or metrics.get("unclear_audio"):
        return None
    long = [p for p in voice.get("pauses_ms") or [] if p >= LONG_PAUSE_MS]
    return {
        "message_id": message["id"],
        "start_ms": metrics.get("first_key_ms"),
        "long_pauses": len(long),
        "longest_pause_ms": max(long, default=0),
        "words_per_minute": round(words * 60_000 / talk),
        "think_seconds": metrics.get("think_seconds"),
        "pitch": None,
        "pitch_range": None,
    }


def _usual(baseline: list[dict], key: str) -> float | None:
    values = [a[key] for a in baseline if a[key] is not None]
    return sum(values) / len(values) if values else None


def _changes(answer: dict, usual: dict) -> list[str]:
    """In plain words, what was clearly different from the candidate's first answers."""
    notes = []
    start, before = answer["start_ms"], usual["start_ms"]
    if start is not None and before is not None:
        if start >= before * START_TIMES and start >= before + START_EXTRA_MS:
            note = f"Started after {start / 1000:.0f} s (usually {before / 1000:.0f} s)"
            if (answer["think_seconds"] or 0) >= 30:
                note += ", on a question that invites more thought"
            notes.append(note)
    if answer["long_pauses"] >= usual["long_pauses"] + EXTRA_PAUSES:
        notes.append(
            f"{answer['long_pauses']} long pauses, the longest "
            f"{answer['longest_pause_ms'] / 1000:.0f} s (usually {usual['long_pauses']:.0f})"
        )
    pace, before = answer["words_per_minute"], usual["words_per_minute"]
    if abs(pace - before) >= before * PACE_SHARE:
        way = "faster" if pace > before else "slower"
        notes.append(f"Spoke {way}: {pace} words a minute (usually {before:.0f})")
    level, before = answer["pitch"], usual["pitch"]
    if level is not None and before is not None and abs(level - before) >= PITCH_SEMITONES:
        notes.append(f"Voice pitched {'higher' if level > before else 'lower'} than usual")
    moved, before = answer["pitch_range"], usual["pitch_range"]
    if moved is not None and before and abs(moved - before) >= RANGE_EXTRA:
        if moved >= before * RANGE_TIMES:
            notes.append("Pitch varied more than usual")
        elif moved <= before / RANGE_TIMES:
            notes.append("Pitch varied less than usual (flatter)")
    return notes


def report(messages: list[dict], pitch_of: Callable[[dict], dict | None]) -> dict:
    """`pitch_of` gives the pitch of one answer's recording, or None."""
    answers, question = [], ""
    for message in messages:
        if message["sender"] == "agent":
            question = message["content"]
            continue
        measured = _measure(message)
        if measured:
            answers.append(measured | (pitch_of(message) or {}) | {"question": question})

    compared = len(answers) > BASELINE
    usual = {}
    if compared:
        first = answers[:BASELINE]
        keys = ("start_ms", "long_pauses", "words_per_minute", "pitch", "pitch_range")
        usual = {key: _usual(first, key) for key in keys}
    for index, answer in enumerate(answers):
        answer["baseline"] = index < BASELINE
        answer["changes"] = _changes(answer, usual) if compared and index >= BASELINE else []
    return {"compared": compared, "pitch_available": pitch_available(), "answers": answers}
