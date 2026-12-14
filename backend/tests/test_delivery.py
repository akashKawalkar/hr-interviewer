import numpy as np
from test_hr_notes import chat  # noqa: F401  (the fixture)
from test_scorecard import CANDIDATE, HR, finish

from app.voice import delivery
from app.voice.audio import RATE, write_wav

LONG = "word " * 30


def answer(id, talk_ms=12_000, pauses=(), start=2000, content=LONG, think=15):
    return {
        "id": id,
        "sender": "candidate",
        "content": content,
        "metrics": {
            "first_key_ms": start,
            "think_seconds": think,
            "voice": {"talk_ms": talk_ms, "pauses_ms": list(pauses)},
        },
    }


def report(*answers, pitches=None):
    question = {"id": 0, "sender": "agent", "content": "Tell me more?"}
    messages = [m for a in answers for m in (question, a)]
    return delivery.report(messages, lambda m: (pitches or {}).get(m["id"]))


def test_a_clear_change_from_the_first_answers_is_described():
    changed = answer(3, talk_ms=20_000, pauses=[2500, 4000, 900], start=7000)
    result = report(answer(1), answer(2), changed)
    assert result["compared"]
    assert [a["baseline"] for a in result["answers"]] == [True, True, False]
    assert result["answers"][2]["changes"] == [
        "Started after 7 s (usually 2 s)",
        "2 long pauses, the longest 4 s (usually 0)",
        "Spoke slower: 90 words a minute (usually 150)",
    ]


def test_small_differences_are_not_reported():
    result = report(answer(1), answer(2), answer(3, talk_ms=13_000, pauses=[2500], start=3000))
    assert result["answers"][2]["changes"] == []


def test_pitch_changes_are_described():
    usual = {"pitch": 24.0, "pitch_range": 4.0}
    pitches = {1: usual, 2: usual, 3: {"pitch": 27.0, "pitch_range": 1.5}}
    result = report(answer(1), answer(2), answer(3), pitches=pitches)
    assert result["answers"][2]["changes"] == [
        "Voice pitched higher than usual",
        "Pitch varied less than usual (flatter)",
    ]


def test_short_and_typed_answers_are_left_out():
    typed = {"id": 9, "sender": "candidate", "content": LONG, "metrics": {}}
    result = report(answer(1, talk_ms=3000), answer(2, content="Yes I can."), typed, answer(3))
    assert [a["message_id"] for a in result["answers"]] == [3]
    assert not result["compared"]


def test_opensmile_finds_the_pitch_of_a_tone():
    time = np.arange(RATE * 3) / RATE
    low = delivery.pitch((0.3 * np.sin(2 * np.pi * 110 * time)).astype(np.float32))
    high = delivery.pitch((0.3 * np.sin(2 * np.pi * 220 * time)).astype(np.float32))
    assert abs(high["pitch"] - low["pitch"] - 12) < 0.5  # an octave is 12 semitones
    assert delivery.pitch(np.zeros(RATE, dtype=np.float32)) is None


def test_hr_gets_pitch_from_the_stored_recordings(chat):
    time = np.arange(RATE * 2) / RATE
    wav = write_wav((0.3 * np.sin(2 * np.pi * 150 * time)).astype(np.float32), RATE)
    chat.db.download_recording = lambda path: wav
    finish(chat)
    spoken = next(m for m in chat.db.messages if m["sender"] == "candidate")
    spoken["content"] = LONG
    spoken["metrics"] = {"voice": {"talk_ms": 12_000, "recordings": ["c1/one.wav"]}}

    url = f"/api/hr/candidates/{CANDIDATE}/delivery"
    assert chat.client.get(url).status_code == 401
    [found] = chat.client.get(url, headers=HR).json()["answers"]
    assert found["message_id"] == spoken["id"]
    assert found["pitch"] > 0
