import numpy as np
import pytest
from test_interview import HEADERS, URL, Chat, ChatDatabase, FakeAI

from app import engine
from app.content import get_content
from app.db import DatabaseError
from app.main import app
from app.voice import audio, stt, tts, turn

WAV = audio.write_wav(np.zeros(1600, dtype=np.float32), audio.RATE)
SEND = HEADERS | {"Content-Type": "audio/wav"}


class VoiceDatabase(ChatDatabase):
    fail = False

    def upload_recording(self, interview_id, wav):
        if self.fail:
            raise DatabaseError("no bucket")
        return f"{interview_id}/a.wav"


@pytest.fixture
def chat():
    yield Chat(VoiceDatabase(), FakeAI())
    app.dependency_overrides.clear()


def turn_reply(**changes):
    return {
        "answered": True,
        "evasive": False,
        "move": "next",
        "acknowledgement": "I see.",
        "question": "AI question?",
        "think_seconds": 15,
        "observations": [],
    } | changes


def test_wav_round_trip_and_bad_audio():
    assert len(audio.read_wav(WAV)) == 1600
    for bad in (b"not audio", audio.write_wav(np.zeros(10), 44100), audio.write_wav(np.zeros(0), 16000)):
        with pytest.raises(audio.AudioError):
            audio.read_wav(bad)


def test_turn_features_have_the_models_shape():
    assert turn.features(np.zeros(100, dtype=np.float32)).shape == (1, 80, 800)
    assert turn.features(np.ones(20 * audio.RATE, dtype=np.float32)).shape == (1, 80, 800)


@pytest.mark.parametrize(
    "reply, unclear",
    [
        ({"text": "I built the search part.", "segments": [{"avg_logprob": -0.2}]}, False),
        ({"text": " ", "segments": []}, True),
        ({"text": "Thank you.", "segments": []}, True),
        ({"text": "so so so so", "segments": [{"compression_ratio": 3.1}]}, True),
        ({"text": "mm hmm yes", "segments": [{"no_speech_prob": 0.9, "avg_logprob": -0.8}]}, True),
        ({"text": "Yes.", "segments": [{"no_speech_prob": 0.9, "avg_logprob": -0.1}]}, False),
    ],
)
def test_unclear_audio(reply, unclear):
    assert stt.judge(reply).unclear is unclear


def test_a_recorded_line_replaces_the_generated_voice(tmp_path, monkeypatch):
    monkeypatch.setattr(tts, "RECORDED_DIR", tmp_path)
    tts.line_file("Got it.").write_bytes(b"my voice")
    assert tts.speak("Got it.") == b"my voice"
    assert tts.line_file("Got it.") != tts.line_file("Got it!")


def test_long_messages_are_spoken_in_sentences():
    text = "Hello Asha, I am the interviewer for this role.\n\nOk. What draws you to this role?"
    assert tts.parts(text) == [
        "Hello Asha, I am the interviewer for this role.",
        "Ok. What draws you to this role?",
    ]


def test_a_fixed_question_sounds_the_same_whatever_comes_before(tmp_path, monkeypatch):
    monkeypatch.setattr(tts, "RECORDED_DIR", tmp_path)
    question = "What draws you to this role?"
    assert tts.parts(f"Sure.\n\n{question}")[-1] == tts.parts(question)[0]


def test_fixed_lines_are_prepared_on_disk(tmp_path, monkeypatch):
    class Kokoro:
        calls = 0

        def create(self, text, **kwargs):
            Kokoro.calls += 1
            return np.zeros(100, dtype=np.float32), audio.RATE

    monkeypatch.setattr(tts, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(tts, "RECORDED_DIR", tmp_path / "none")
    monkeypatch.setattr(tts, "_kokoro", lambda: Kokoro())
    monkeypatch.setattr(tts, "_cache", type(tts._cache)())
    wav = tts.speak("A fixed line for the test.", keep=True)
    tts._cache.clear()  # as after a restart
    assert tts.speak("A fixed line for the test.") == wav
    assert Kokoro.calls == 1


def test_speech_is_only_for_this_tab_and_only_the_interviewers_messages(chat, monkeypatch):
    spoken = []
    monkeypatch.setattr(tts, "speak", lambda text: spoken.append(text) or WAV)
    chat.start()
    chat.say()
    assert chat.client.get(f"{URL}/voice/speech/0", headers=HEADERS).status_code == 200
    assert spoken == [tts.parts(chat.db.messages[0]["content"])[0]]
    # The screen shows the words of each sentence as it is spoken.
    content = chat.db.messages[0]["content"]
    counted = 0
    for part, sentence in enumerate(tts.parts(content)):
        headers = chat.client.get(f"{URL}/voice/speech/0?part={part}", headers=HEADERS).headers
        assert int(headers["X-Words-Before"]) == counted
        assert int(headers["X-Words"]) == len(sentence.split())
        counted += len(sentence.split())
    assert counted == len(content.split())
    assert chat.client.get(f"{URL}/voice/speech/1", headers=HEADERS).status_code == 404
    assert chat.client.get(f"{URL}/voice/speech/0").status_code == 409
    assert chat.client.get(f"{URL}/voice/lines/nothing", headers=HEADERS).status_code == 404


def test_transcribe_keeps_going_without_the_recording(chat, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda key, wav, hint="": stt.Transcript(text="Hi there", unclear=False))
    chat.start()
    url = f"{URL}/voice/transcribe"
    heard = chat.client.post(url, content=WAV, headers=SEND).json()
    assert heard == {"text": "Hi there", "unclear": False, "recording": "i1/a.wav"}
    chat.db.fail = True
    assert chat.client.post(url, content=WAV, headers=SEND).json()["recording"] is None
    assert chat.client.post(url, content=b"junk", headers=SEND).status_code == 422


def test_a_voice_answer_keeps_only_its_own_recordings(chat):
    chat.start()
    chat.say(voice={"recordings": ["i1/a.wav", "other/b.wav"]})
    assert chat.db.messages[1]["metrics"]["voice"]["recordings"] == ["i1/a.wav"]


def test_unclear_audio_moves_on_without_asking_the_ai(chat):
    chat.start()
    chat.say(text="", unclear_audio=True)
    first, reply = chat.db.messages[1], chat.db.messages[2]
    assert first["content"] == engine.UNCLEAR_AUDIO
    assert reply["question_id"] != first["question_id"]
    assert chat.ai.calls == [] and chat.db.flags == []


def test_asking_about_the_budget_is_answered_noted_and_not_flagged(chat):
    chat.start()
    ask = turn_reply(asked="salary_budget", answered=False, evasive=True)
    chat.ai.scripted_turns = [ask]
    chat.say("What is the salary budget?")
    reply = chat.db.messages[-1]
    assert reply["content"].startswith(engine.FIXED_REPLIES["salary_budget"])
    assert reply["question_id"] == chat.db.messages[0]["question_id"]
    assert chat.db.flags == []
    noted = chat.db.interview["stated"]["candidate_questions"]
    assert noted[0]["text"] == "What is the salary budget?"

    # the follow-up is still available for the real answer
    chat.ai.scripted_turns = [turn_reply(move="follow_up", question="Which part?")]
    chat.say()
    assert chat.db.messages[-1]["content"] == "Which part?"


def test_an_answer_that_also_asks_still_moves_on(chat):
    chat.start()
    chat.ai.scripted_turns = [turn_reply(asked="company", facts=[1])]
    chat.say()
    next_question = get_content().questions["experienced"][1].text
    assert chat.db.messages[-1]["content"] == (
        f"{get_content().faq[0]}\n\n{engine.CONTINUE_ON}\n\n{next_question}"
    )
