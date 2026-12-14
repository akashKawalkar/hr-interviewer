import json

import httpx
import numpy as np
import pytest
from test_interview import Chat, ChatDatabase, FakeAI

from app.config import Settings, get_settings
from app.llm import Reply
from app.main import app
from app.voice import audio, stt, vocabulary

CANDIDATE = "11111111-1111-1111-1111-111111111111"


class Database(ChatDatabase):
    def get_interview_for_candidate(self, candidate_id):
        return self.interview

    def download_recording(self, path):
        return audio.write_wav(np.zeros(1600, dtype=np.float32), audio.RATE)


@pytest.fixture
def chat():
    yield Chat(Database(), FakeAI())
    app.dependency_overrides.clear()


class Lister:
    def generate(self, system, messages, **kwargs):
        terms = ["PaddleOCR", "  Camelot ", "PaddleOCR", "my wife", "x" * 50, "FastAPI"]
        return Reply(text=json.dumps({"terms": terms}))


def test_the_terms_are_cleaned_and_kept(chat):
    vocabulary.prepare(chat.db, Lister(), "i1", "resume")
    assert chat.db.interview["stated"]["vocabulary"] == ["PaddleOCR", "Camelot", "FastAPI"]
    assert "Camelot" in vocabulary.hint(chat.db.interview["stated"]["vocabulary"])


def test_whisper_always_knows_the_core_terms_within_its_limit():
    hint = vocabulary.hint([f"technology number {n}" for n in range(100)])
    assert "chunking" in hint and "evals" in hint and "technology number 0" in hint
    assert len(hint) <= vocabulary.MAX_CHARS + 40


def test_the_company_list_is_made_only_once(tmp_path, monkeypatch):
    monkeypatch.setattr(vocabulary, "CACHE_DIR", tmp_path)
    assert vocabulary.company_terms() == []
    vocabulary.prepare_company(Lister())
    vocabulary.prepare_company(None)  # would fail if it asked again
    assert "Camelot" in vocabulary.company_terms()


def test_a_failed_list_changes_nothing(chat):
    vocabulary.prepare(chat.db, None, "i1", "resume")
    assert "vocabulary" not in chat.db.interview["stated"]


def test_the_terms_reach_whisper():
    sent = []

    def answer(request):
        sent.append(request.read())
        return httpx.Response(200, json={"text": "I used PaddleOCR.", "segments": []})

    client = httpx.Client(transport=httpx.MockTransport(answer))
    stt.transcribe("key", b"RIFF", client, hint="Terms: PaddleOCR.")
    stt.transcribe("key", b"RIFF", client)
    assert b"Terms: PaddleOCR." in sent[0] and b'name="prompt"' not in sent[1]


def test_hr_plays_an_answer(chat):
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, hr_passcode="letmein")
    chat.start()
    chat.say(voice={"recordings": ["i1/a.wav", "i1/b.wav"]})
    spoken = chat.db.messages[1]["id"]
    url = f"/api/hr/candidates/{CANDIDATE}/answers"
    hr = {"X-HR-Passcode": "letmein"}
    assert chat.client.get(f"{url}/{spoken}/audio").status_code == 401
    played = chat.client.get(f"{url}/{spoken}/audio", headers=hr)
    assert len(audio.read_wav(played.content)) == 3200  # the two stretches, joined
    assert chat.client.get(f"{url}/999/audio", headers=hr).status_code == 404
