import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from test_candidate_flow import FakeDatabase

from app.config import Settings, get_settings
from app.content import get_content
from app.db import get_db
from app.llm import LLMError, Reply, get_llm
from app.main import app

KEY = "tab-key-0123456789"
HEADERS = {"X-Session-Key": KEY}
URL = "/api/interview/tok"


class ChatDatabase(FakeDatabase):
    def __init__(self, experience: float = 1.5):
        super().__init__()
        self.create_candidate("Asha Rao", "asha@example.com", "AI Engineer")
        self.candidate |= {"experience_years": experience, "form_submitted_at": "now"}
        self.create_interview("c1")
        self.interview |= {"consented_at": "now", "stage": "verify", "question_id": None}
        self.messages, self.flags = [], []
        self.started = datetime.now(UTC)

    def get_interview(self, interview_id):
        return self.interview

    def list_messages(self, interview_id):
        return list(self.messages)

    def _add(self, **row):
        row |= {"id": len(self.messages) + 1, "created_at": self.started.isoformat()}
        self.messages.append(row)
        return row

    def add_candidate_message(self, iid, content, client_msg_id, input_mode="text", metrics=None):
        return self._add(
            sender="candidate",
            content=content,
            client_msg_id=client_msg_id,
            question_id=self.interview["question_id"],
            metrics=metrics,
        )

    def save_agent_turn(
        self, iid, *, reply_to, content, question_id, source, stage, status="in_progress"
    ):
        self.interview |= {"question_id": question_id, "stage": stage, "status": status}
        return self._add(
            sender="agent",
            content=content,
            question_id=question_id,
            source=source,
            client_msg_id=None,
        )

    def add_flag(self, iid, type, evidence, message_id=None):
        self.flags.append({"type": type, "evidence": evidence, "message_id": message_id})

    def list_flags(self, iid):
        return self.flags


class FakeAI:
    """Answers with the move it is told to; `down` makes every call fail."""

    def __init__(self):
        self.move, self.evasive, self.down, self.calls = "next", False, False, []

    def generate(self, system, messages, **kwargs):
        self.calls.append(system)
        if self.down:
            raise LLMError("down")
        quote = messages[-1].text[:10]
        turn = {
            "answered": True,
            "evasive": self.evasive,
            "move": self.move,
            "acknowledgement": "I see.",
            "question": "AI question?",
            "think_seconds": 15,
            "observations": [
                {"trait": "ownership", "quote": quote, "note": "n"},
                {"trait": "curiosity", "quote": "never said this", "note": "n"},
            ],
        }
        return Reply(text=json.dumps(turn))


class Chat:
    def __init__(self, db, ai):
        self.db, self.ai, self.sent = db, ai, 0
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_llm] = lambda: ai
        app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
        self.client = TestClient(app)

    def start(self):
        return self.client.post(f"{URL}/start", json={"session_key": KEY}).json()

    def say(self, text="I built the search part myself.", **extra):
        self.sent += 1
        body = {"client_msg_id": f"m{self.sent}", "text": text} | extra
        return self.client.post(f"{URL}/messages", json=body, headers=HEADERS)


@pytest.fixture
def chat():
    yield Chat(ChatDatabase(), FakeAI())
    app.dependency_overrides.clear()


def ids():
    return [q.id for q in get_content().questions["experienced"]]


def test_start_greets_and_only_that_tab_can_continue(chat):
    state = chat.start()
    assert state["step"] == "interview" and state["input"] == "text"
    assert "Hello Asha" in state["messages"][0]["content"]
    assert chat.client.get(URL, headers=HEADERS).json()["step"] == "interview"  # refresh
    other = chat.client.get(URL).json()  # new tab
    assert other["step"] == "elsewhere" and other["messages"] == []
    assert chat.client.post(f"{URL}/messages", json={"client_msg_id": "x"}).status_code == 409


def test_a_fresher_gets_the_fresher_questions(chat):
    chat.db.candidate["experience_years"] = 0
    chat.start()
    assert chat.db.interview["question_id"] == "f_intro"


def test_only_one_follow_up_per_question(chat):
    chat.start()
    chat.ai.move = "follow_up"
    chat.say()
    assert chat.db.interview["question_id"] == ids()[0]
    chat.say()
    assert chat.db.interview["question_id"] == ids()[1]
    assert chat.db.messages[-1]["source"] == "script"  # the AI's disallowed move was replaced


def test_still_evasive_after_the_follow_up_is_flagged(chat):
    chat.start()
    chat.ai.evasive = True
    chat.say("Not sure, things happen.")  # the AI says "next", code still follows up
    assert chat.db.interview["question_id"] == ids()[0] and chat.db.flags == []
    chat.say("Hard to say really.")
    assert [f["type"] for f in chat.db.flags] == ["evasive"]
    assert "Hard to say really." in chat.db.flags[0]["evidence"]


def test_only_real_quotes_are_kept_and_timing_is_saved(chat):
    chat.start()
    chat.say(first_key_ms=900, response_ms=4000)
    assert [o["trait"] for o in chat.db.interview["stated"]["observations"]] == ["ownership"]
    assert chat.db.messages[1]["metrics"] == {
        "first_key_ms": 900,
        "response_ms": 4000,
        "think_seconds": get_content().questions["experienced"][0].think_seconds,
    }


def test_the_challenge_happens_once(chat):
    chat.start()
    chat.db.save_agent_turn(
        "i1", reply_to=None, content="q", question_id="e_project", source="llm", stage="assess"
    )
    chat.ai.move = "challenge"
    chat.say()
    assert chat.db.interview["question_id"] == "e_project"
    assert chat.db.interview["stated"]["challenged"] == "e_project"
    chat.ai.evasive = True
    chat.say()  # the reply to a challenge is never flagged
    assert chat.db.flags == []
    chat.db.save_agent_turn(
        "i1", reply_to=None, content="q", question_id="e_teamwork", source="llm", stage="assess"
    )
    chat.ai.evasive = False
    chat.say()
    assert '"challenge":' not in chat.ai.calls[-1]
    assert chat.db.interview["question_id"] == "e_working_style"


def test_the_challenge_is_asked_even_if_the_ai_wants_to_move_on(chat):
    chat.start()
    chat.db.save_agent_turn(
        "i1", reply_to=None, content="q", question_id="e_project", source="llm", stage="assess"
    )
    chat.say()  # the fake AI says "next"
    assert chat.db.interview["question_id"] == "e_project"
    assert chat.db.interview["stated"]["challenged"] == "e_project"
    assert chat.db.messages[-1]["source"] == "script"


def test_a_full_interview_with_the_ai_down(chat):
    chat.ai.down = True
    chat.start()
    for _ in ids():
        if chat.db.interview["stage"] == "salary":
            assert chat.say().status_code == 422  # figures must come from the boxes
            salary = {"current_ctc": 900000, "expected_ctc": 1200000}
            state = chat.say("", salary=salary).json()
        else:
            state = chat.say().json()
    assert state["step"] == "closed" and state["input"] is None
    assert "end of the interview" in state["messages"][-1]["content"]
    assert chat.db.interview["stated"]["expected_ctc"] == 1200000
    asked = [m["question_id"] for m in chat.db.messages if m["sender"] == "agent"]
    assert asked == [*ids(), ids()[-1]]


def test_after_fifteen_minutes_it_goes_to_salary(chat):
    chat.db.started -= timedelta(minutes=20)
    chat.start()
    state = chat.say().json()
    assert state["input"] == "salary" and "boxes below" in state["messages"][-1]["content"]


def test_sending_twice_and_an_unanswered_message(chat):
    chat.start()
    chat.say()
    chat.sent = 0
    chat.say()  # same id again
    assert len(chat.db.messages) == 3
    chat.db.add_candidate_message("i1", "left unanswered", "lost")
    state = chat.client.get(URL, headers=HEADERS).json()
    assert state["messages"][-1]["sender"] == "agent" and len(chat.db.messages) == 5
