import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from test_candidate_flow import FakeDatabase

from app import engine
from app.config import Settings, get_settings
from app.content import get_content
from app.db import get_db
from app.guardrails import has_prohibited_topic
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
        self.interview["allow_typing"] = True  # most tests answer in text
        self.messages, self.flags = [], []
        self.templates = {"default": "full"}
        self.started = datetime.now(UTC)
        self.bands = {
            ("AI Engineer", "fresher"): {"role": "AI Engineer", "level": "fresher", "min_ctc": 600_000, "max_ctc": 1_000_000},
            ("AI Engineer", "0-2"): {"role": "AI Engineer", "level": "0-2", "min_ctc": 800_000, "max_ctc": 1_400_000},
            ("AI Engineer", "2-4"): {"role": "AI Engineer", "level": "2-4", "min_ctc": 1_400_000, "max_ctc": 2_400_000},
            ("AI Engineer", "4-6"): {"role": "AI Engineer", "level": "4-6", "min_ctc": 2_400_000, "max_ctc": 3_800_000},
        }

    def get_interview(self, interview_id):
        return self.interview

    def update_message(self, message_id, changes):
        message = next(m for m in self.messages if m["id"] == message_id)
        message |= changes
        return message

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

    def get_band(self, role, level):
        return self.bands.get((role, level))

    def add_flag(self, iid, type, evidence, message_id=None):
        self.flags.append({"type": type, "evidence": evidence, "message_id": message_id})

    def list_flags(self, iid):
        return self.flags


class FakeAI:
    """Answers with the move it is told to; `down` makes every call fail."""

    def __init__(self):
        self.move, self.evasive, self.down, self.calls = "next", False, False, []
        self.scripted_turns = []

    def generate(self, system, messages, **kwargs):
        self.calls.append(system)
        if self.down:
            raise LLMError("down")
        if self.scripted_turns:
            turn = self.scripted_turns.pop(0)
            if isinstance(turn, Exception):
                raise turn
            return Reply(text=json.dumps(turn))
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


def test_typing_is_refused_unless_hr_allows_it(chat):
    chat.db.interview["allow_typing"] = False
    chat.start()
    assert chat.say().status_code == 403
    assert len(chat.db.messages) == 1
    assert chat.say(voice={"recordings": []}).status_code == 200


def test_main_questions_keep_their_fixed_wording(chat):
    chat.start()
    chat.say()
    assert chat.db.messages[-1]["content"] == get_content().questions["experienced"][1].text


def test_start_greets_and_only_that_tab_can_continue(chat):
    state = chat.start()
    assert state["step"] == "interview" and state["input"] == "text"
    assert "Hello Asha" in state["messages"][0]["content"]
    assert chat.client.get(URL, headers=HEADERS).json()["step"] == "interview"  # refresh
    other = chat.client.get(URL).json()  # new tab
    assert other["step"] == "elsewhere" and other["messages"] == []
    assert chat.client.post(f"{URL}/messages", json={"client_msg_id": "x"}).status_code == 409


def test_only_a_main_question_shows_how_long_to_answer(chat):
    assert chat.start()["answer_time"] == "about 1 minute"
    chat.db.messages[-1]["content"] = "Could you say more about that?"  # a follow-up
    assert chat.client.get(URL, headers=HEADERS).json()["answer_time"] == ""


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
    assert chat.db.interview["question_id"] == "e_feedback"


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


def test_a_long_interview_still_asks_every_question(chat):
    chat.db.started -= timedelta(minutes=40)
    chat.start()
    chat.ai.move = "follow_up"
    for question_id in ids()[1:4]:
        chat.say()
        assert chat.db.interview["question_id"] == question_id  # no follow-ups this late


def test_sending_twice_and_an_unanswered_message(chat):
    chat.start()
    chat.say()
    chat.sent = 0
    chat.say()  # same id again
    assert len(chat.db.messages) == 3
    chat.db.add_candidate_message("i1", "left unanswered", "lost")
    state = chat.client.get(URL, headers=HEADERS).json()
    assert state["messages"][-1]["sender"] == "agent" and len(chat.db.messages) == 5


def _jump_to_salary(chat):
    chat.start()
    chat.db.save_agent_turn(
        "i1", reply_to=None, content="salary?", question_id="e_salary", source="script", stage="salary"
    )


@pytest.mark.parametrize(
    ("expected_ctc", "direction"),
    [
        (799_999, "below"),
        (1_400_001, "above"),
    ],
)
def test_salary_out_of_band_flags_below_and_above(chat, expected_ctc, direction):
    _jump_to_salary(chat)
    state = chat.say("", salary={"current_ctc": 700_000, "expected_ctc": expected_ctc}).json()
    assert [f["type"] for f in chat.db.flags] == ["salary_out_of_band"]
    evidence = chat.db.flags[0]["evidence"]
    assert direction in evidence
    assert f"{expected_ctc:,}" in evidence
    assert "800,000" in evidence and "1,400,000" in evidence
    reply = state["messages"][-1]["content"].lower()
    assert "band" not in reply and "flag" not in reply


@pytest.mark.parametrize("expected_ctc", [800_000, 1_400_000])
def test_salary_on_band_limits_is_not_flagged_and_uses_interview_figure(chat, expected_ctc):
    chat.db.candidate["expected_ctc"] = 5_000_000  # form figure is out of band, must be ignored
    _jump_to_salary(chat)
    chat.say("", salary={"current_ctc": 700_000, "expected_ctc": expected_ctc})
    assert chat.db.flags == []


def test_missing_salary_band_flags_without_crashing(chat):
    chat.db.bands = {}
    _jump_to_salary(chat)
    chat.say("", salary={"current_ctc": 700_000, "expected_ctc": 1_200_000})
    assert [f["type"] for f in chat.db.flags] == ["salary_out_of_band"]
    assert "no salary band" in chat.db.flags[0]["evidence"].lower()


def test_salary_flag_is_not_duplicated_when_message_processed_twice(chat):
    _jump_to_salary(chat)
    chat.say("", salary={"current_ctc": 700_000, "expected_ctc": 2_000_000})
    assert len(chat.db.flags) == 1
    candidate_msg_only = chat.db.messages[:-1]
    chat.db.interview |= {"question_id": "e_salary", "stage": "salary", "status": "in_progress"}
    engine.answer(chat.db, chat.ai, chat.db.interview, chat.db.candidate, candidate_msg_only)
    assert len(chat.db.flags) == 1


@pytest.mark.parametrize(
    "text",
    [
        "What is your age?",
        "How old are you?",
        "I am 27 years old.",
        "What is your date of birth?",
        "My d.o.b. is 1998-05-12.",
        "Which religion do you follow?",
        "What is your caste?",
        "I am Hindu.",
        "What is your marital status?",
        "Are you married?",
        "I am single.",
        "She is divorced.",
        "Tell me about your family.",
        "What does your spouse do?",
        "My husband works in Bengaluru.",
        "Do you have children?",
        "I have two kids.",
        "My parents live in Pune.",
        "Are you pregnant?",
        "What are your family plans?",
        "I will be taking maternity leave.",
        "Are you single?",
        "When were you born?",
        "Where were you born?",
        "Do you have any dependents?",
        "Does your partner work too?",
        "Do you go to church or temple?",
    ],
)
def test_filter_blocks_prohibited_topics(text):
    assert has_prohibited_topic(text)


@pytest.mark.parametrize(
    "text",
    [
        "How do you manage state across services?",
        "Python is my primary language.",
        "We moved logs to object storage.",
        "Postgres is our single source of truth.",
        "The child overrides a method on the parent class.",
        "It spawns a child process for each worker.",
        "We benchmarked a family of models on this task.",
        "We have a family of models in production.",
        "The event loop is single-threaded.",
        "It was single-handedly built by me.",
        "Each page is single use.",
        "We set a max-age header on the cache.",
        "Your partner team owned the API.",
        "Did the project have external dependencies?",
    ],
)
def test_filter_allows_ordinary_interview_language(text):
    assert not has_prohibited_topic(text)


def test_filter_ignores_candidate_name():
    assert not has_prohibited_topic(
        "Hello Christian, walk me through your recent project.", "Christian Rao"
    )
    assert has_prohibited_topic("Hello Christian, are you married?", "Christian Rao")


def test_all_questions_and_scripted_texts_pass_filter():
    content = get_content()
    for track, questions in content.questions.items():
        for q in questions:
            assert not has_prohibited_topic(q.text), f"{track}/{q.id} failed filter"

    db = ChatDatabase()
    engine.greet(db, None, db.interview, db.candidate)
    scripted = [
        db.messages[0]["content"],
        engine.SCRIPTED_FOLLOW_UP,
        engine.SCRIPTED_CHALLENGE,
        f"Thank you. {content.questions['experienced'][1].text}",
        f"Thank you. {content.questions['experienced'][-2].text} Please use the boxes below.",
        "Thank you for your time today, Asha. That is the end of the interview, and the HR team will be in touch.",
    ]
    for text in scripted:
        assert not has_prohibited_topic(text, db.candidate["name"])


def test_blocked_ai_reply_is_retried_then_replaced_by_script_without_side_effects(chat):
    chat.start()
    chat.db.save_agent_turn(
        "i1", reply_to=None, content="q", question_id="e_availability", source="script", stage="verify"
    )
    bad_turn = {
        "answered": True,
        "evasive": True,
        "move": "follow_up",
        "acknowledgement": "Got it.",
        "question": "Are you married or planning to have kids?",
        "think_seconds": 15,
        "observations": [{"trait": "ownership", "quote": "I built th", "note": "good"}],
    }
    chat.ai.scripted_turns = [bad_turn, bad_turn]
    state = chat.say("I built the search part myself.").json()
    assert len(chat.ai.calls) == 2
    assert chat.db.messages[-1]["source"] == "script"
    assert not has_prohibited_topic(state["messages"][-1]["content"], chat.db.candidate["name"])
    assert chat.db.interview["question_id"] == "e_location"
    assert chat.db.flags == []
    assert chat.db.interview["stated"].get("observations", []) == []


def test_blocked_first_reply_followed_by_clean_reply_uses_clean_reply(chat):
    chat.start()
    bad_turn = {
        "answered": True,
        "evasive": False,
        "move": "follow_up",
        "acknowledgement": "Okay.",
        "question": "How old are you?",
        "think_seconds": 15,
        "observations": [{"trait": "curiosity", "quote": "I built th", "note": "from rejected"}],
    }
    clean_turn = {
        "answered": True,
        "evasive": False,
        "move": "follow_up",
        "acknowledgement": "Thanks.",
        "question": "When can you join?",
        "think_seconds": 5,
        "observations": [{"trait": "ownership", "quote": "I built th", "note": "built it"}],
    }
    chat.ai.scripted_turns = [bad_turn, clean_turn]
    state = chat.say("I built the search part myself.").json()
    assert len(chat.ai.calls) == 2
    assert chat.db.messages[-1]["source"] == "llm"
    assert state["messages"][-1]["content"] == "When can you join?"
    assert chat.db.interview["question_id"] == ids()[0]
    assert [o["note"] for o in chat.db.interview["stated"]["observations"]] == ["built it"]


def test_volunteered_family_observations_are_dropped_transcript_unchanged(chat):
    chat.start()
    candidate_text = "My spouse works in Bengaluru, and I built the API myself."
    chat.ai.scripted_turns = [
        {
            "answered": True,
            "evasive": False,
            "move": "next",
            "acknowledgement": "Thanks.",
            "question": "When can you join?",
            "think_seconds": 5,
            "observations": [
                {"trait": "motivation", "quote": "My spouse works", "note": "relocating with family"},
                {"trait": "ownership", "quote": "I built the API", "note": "mentions their wife"},
                {"trait": "ownership", "quote": "I built the API", "note": "took ownership of backend"},
            ],
        }
    ]
    # Note: _record keeps at most turn.observations[:2], so test quote and note filtering across two turns
    chat.say(candidate_text)
    assert chat.db.messages[1]["content"] == candidate_text
    assert chat.db.interview["stated"]["observations"] == []

    candidate_text_2 = "My parents live here, and I led the migration."
    chat.ai.scripted_turns = [
        {
            "answered": True,
            "evasive": False,
            "move": "next",
            "acknowledgement": "Got it.",
            "question": "Are you open to Bengaluru?",
            "think_seconds": 5,
            "observations": [
                {"trait": "ownership", "quote": "I led the migration", "note": "mentions his mother"},
                {"trait": "ownership", "quote": "I led the migration", "note": "led database migration"},
            ],
        }
    ]
    chat.say(candidate_text_2)
    assert chat.db.messages[3]["content"] == candidate_text_2
    assert [o["note"] for o in chat.db.interview["stated"]["observations"]] == [
        "led database migration"
    ]


def test_only_hr_can_allow_typing(chat):
    candidate = "11111111-1111-1111-1111-111111111111"
    chat.db.get_interview_for_candidate = lambda _: chat.db.interview
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, hr_passcode="letmein")
    chat.db.interview["allow_typing"] = False
    url = f"/api/hr/candidates/{candidate}/typing"
    assert chat.client.post(url, json={"allowed": True}).status_code == 401
    saved = chat.client.post(url, json={"allowed": True}, headers={"X-HR-Passcode": "letmein"})
    assert saved.status_code == 200 and chat.db.interview["allow_typing"] is True
    assert chat.client.post(f"{URL}/start", json={"session_key": KEY}).json()["allow_typing"] is True
