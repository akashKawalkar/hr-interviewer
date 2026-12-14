import json
from datetime import UTC, datetime, timedelta

import pytest
from test_interview import HEADERS, URL, Chat, ChatDatabase, FakeAI

from app import engine, review, scorecard
from app.llm import Reply
from app.main import app

SPOKEN = {"recordings": []}


class Judge(FakeAI):
    """Words themes, and believes a correction only if it is to "FastAPI"."""

    def generate(self, system, messages, **kwargs):
        schema = json.dumps(kwargs.get("json_schema") or {})
        if "misheard" in schema:
            asked = messages[0].text.split('Change "')[1:]
            verdicts = [
                {"number": n, "misheard": 'to "FastAPI"' in line, "reason": "r"}
                for n, line in enumerate(asked, 1)
            ]
            return Reply(text=json.dumps({"verdicts": verdicts}))
        if "questions" in schema and "move" not in schema:
            return Reply(text=json.dumps({"questions": ["How do you test a model?"]}))
        return super().generate(system, messages, **kwargs)


@pytest.fixture
def chat(monkeypatch):
    scored = []
    monkeypatch.setattr(scorecard, "create_in_background", lambda db, llm, iid: scored.append(iid))
    chat = Chat(ChatDatabase(), Judge())
    chat.scored = scored
    yield chat
    app.dependency_overrides.clear()


def one_question(chat, item):
    template = {"id": "one", "name": "One", "fresher": [item], "experienced": [item]}
    chat.db.templates = {"default": "one", "custom": [template]}


def finish(chat):
    one_question(chat, {"kind": "bank", "id": "e_feedback"})
    chat.start()
    chat.say("I used fast happy for two years.", voice=SPOKEN)
    return chat.say("Nothing else.", voice=SPOKEN).json()


def send(chat, changes):
    return chat.client.post(f"{URL}/review", json={"changes": changes}, headers=HEADERS)


def test_a_theme_is_worded_before_the_interview_and_asked(chat):
    one_question(chat, {"kind": "theme", "text": "Testing models", "assesses": ["openness"]})
    state = chat.start()
    assert "How do you test a model?" in state["messages"][0]["content"]
    assert state["answer_time"] == "1 to 2 minutes"


def test_the_quick_template_is_the_default(chat):
    chat.db.templates = {}
    chat.start()
    chosen = [q["id"] for q in chat.db.interview["stated"]["questions"]]
    assert chosen[:2] == ["e_intro", "e_availability"] and len(chosen) == 9


def test_a_theme_gets_a_plain_question_if_the_ai_is_down(chat):
    one_question(chat, {"kind": "theme", "text": "Testing models", "assesses": ["openness"]})
    built = engine.templates.build(chat.db, None, chat.db.candidate, "experienced", "")
    assert built[0].text == "Tell me about your experience with this: Testing models."


def test_only_believable_corrections_are_applied_then_it_is_scored(chat):
    state = finish(chat)
    assert state["step"] == "closed" and state["review"] and chat.scored == []
    sheet = chat.client.post(f"{URL}/review/open", headers=HEADERS).json()
    assert 170 <= sheet["seconds_left"] <= 180
    first = sheet["answers"][0]
    changes = [
        {"message_id": first["id"], "start": 2, "count": 2, "fixed": "FastAPI"},
        {"message_id": first["id"], "start": 5, "count": 1, "fixed": "ten"},
    ]
    assert send(chat, changes).status_code == 200
    message = next(m for m in chat.db.messages if m["id"] == first["id"])
    assert message["content"] == "I used FastAPI for two years."
    assert message["metrics"]["as_heard"] == "I used fast happy for two years."
    assert message["metrics"]["voice"]["corrections"] == [
        {"heard": "fast happy", "fixed": "FastAPI"}
    ]
    [flag] = [f for f in chat.db.flags if f["type"] == "correction"]
    assert '"two" to "ten"' in flag["evidence"]
    assert chat.scored == ["i1"]
    assert send(chat, []).status_code == 409  # once only


def test_overlapping_and_impossible_changes_are_refused(chat):
    finish(chat)
    spoken = chat.client.post(f"{URL}/review/open", headers=HEADERS).json()["answers"]
    change = {"message_id": spoken[0]["id"], "start": 0, "count": 2, "fixed": "x"}
    for bad in ([change, change], [change | {"start": 99}], [change | {"message_id": 999}]):
        assert send(chat, bad).status_code == 422


def test_the_review_closes_when_the_time_is_up(chat):
    finish(chat)
    past = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    chat.db.interview["stated"]["review"] = {"open_by": past, "closes": past}
    assert not review.pending(chat.db.interview["stated"])
    assert send(chat, []).status_code == 409
    review._score_if_unreviewed(chat.db, chat.ai, "i1")
    assert chat.scored == ["i1"]


def test_typed_answers_are_scored_at_once(chat):
    one_question(chat, {"kind": "bank", "id": "e_feedback"})
    chat.start()
    chat.say()
    state = chat.say().json()
    assert state["step"] == "closed" and not state["review"] and chat.scored == ["i1"]
