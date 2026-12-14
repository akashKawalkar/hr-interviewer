import re
from datetime import timedelta
from uuid import uuid4

import pytest
from test_interview import Chat, ChatDatabase, FakeAI, ids

from app import scorecard
from app.config import Settings, get_settings
from app.content import get_content
from app.llm import LLMError, Reply, ToolCall
from app.main import app

CANDIDATE = str(uuid4())
URL = f"/api/hr/candidates/{CANDIDATE}/scorecard"
HR = {"X-HR-Passcode": "letmein"}
ANSWER = "I built the search part myself."
QUOTE = "built the search part"


class CardDatabase(ChatDatabase):
    def __init__(self):
        super().__init__()
        self.card = None

    def get_candidate(self, candidate_id):
        return self.candidate

    def get_interview_for_candidate(self, candidate_id):
        return self.interview if candidate_id == CANDIDATE else None

    def save_scorecard(self, interview_id, data, recommendation):
        self.card = data


ALL = [
    "communication",
    "motivation_learning",
    "ownership",
    "pressure_handling",
    "role_fit",
    "culture_fit",
]


class ScoringAI(FakeAI):
    """Interviews like FakeAI, and answers the checks: everything passes unless told otherwise."""

    def __init__(self):
        super().__init__()
        self.broken, self.asked, self.transcripts = False, [], {}
        self.fail = set()  # sub-criterion ids that answer "no" to everything
        self.quotes = {}  # sub-criterion id -> quotes to use, one per call; the last repeats

    def generate(self, system, messages, **kwargs):
        if not kwargs.get("tools"):
            return super().generate(system, messages, **kwargs)
        if self.broken:
            raise LLMError("down")
        tool = kwargs["tools"][0].name
        if tool == "record_summary":
            arguments = {"summary": "Built a search feature."}
        else:
            sub_id = re.search(r"\[(\w+)\]\.", system)[1]
            self.asked.append(sub_id)
            self.transcripts[sub_id] = messages[0].text
            quotes = self.quotes.get(sub_id, [QUOTE])
            quote = quotes.pop(0) if len(quotes) > 1 else quotes[0]
            passed = sub_id not in self.fail
            arguments = {
                "checks": [
                    {"check_id": c, "passed": passed, "quote": quote if passed else ""}
                    for c in re.findall(r"^- (\w+): ", system, re.MULTILINE)
                ]
            }
        return Reply(tool_calls=[ToolCall(name=tool, arguments=arguments)])


@pytest.fixture
def chat():
    chat = Chat(CardDatabase(), ScoringAI())
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, hr_passcode="letmein"
    )
    yield chat
    app.dependency_overrides.clear()


def finish(chat):
    chat.start()
    state = None
    for _ in range(len(ids()) + 1):  # the challenge adds one turn
        if chat.db.interview["stage"] == "salary":
            figures = {"current_ctc": 900000, "expected_ctc": 1200000}
            state = chat.say("", salary=figures).json()
        else:
            state = chat.say(ANSWER).json()
        if state["step"] == "closed":
            break
    assert state["step"] == "closed"


def sub(card, sub_id):
    return next(s for row in card["scores"] for s in row["subcriteria"] if s["id"] == sub_id)


def only(chat, *question_ids):
    """Interviews from a template with just these questions."""
    items = [{"kind": "bank", "id": i} for i in ids() if i in question_ids]
    template = {"id": "few", "name": "Few", "fresher": [], "experienced": items}
    chat.db.templates = {"default": "few", "custom": [template]}


def test_scorecard_is_made_when_the_interview_ends_without_salary_figures(chat):
    finish(chat)
    card = chat.db.card
    assert card["recommendation"] == "proceed" and not card["incomplete"]
    assert card["average"] == 5 and card["summary"]
    assert [row["id"] for row in card["scores"]] == ALL
    assert all("1,200,000" not in text for text in chat.ai.transcripts.values())


def test_each_sub_criterion_is_asked_about_on_its_own(chat):
    finish(chat)
    assert len(chat.ai.asked) == len(set(chat.ai.asked))
    assert "work that had real impact" in chat.ai.transcripts["initiative"]
    assert "colleague" not in chat.ai.transcripts["initiative"]


def test_the_score_is_the_share_of_checks_passed(chat):
    assert scorecard.check_score(0, 3) == 1 and scorecard.check_score(3, 3) == 5
    chat.ai.fail = {"accountability"}
    finish(chat)
    assert chat.db.card["scores"][2]["score"] == 3  # initiative 5, accountability 1
    assert sub(chat.db.card, "accountability")["checks"][0]["status"] == "not_found"


def test_a_yes_without_a_real_quote_is_not_counted(chat):
    chat.ai.quotes = {"openness": ["I led a team of ten"]}
    finish(chat)
    assert sub(chat.db.card, "openness")["status"] == "unverified"
    assert chat.db.card["scores"][5]["score"] is None
    assert chat.db.card["recommendation"] == "hold"
    assert chat.db.card["hold_reasons"] == ["Could not be verified: Openness"]


def test_a_refused_quote_is_asked_for_again(chat):
    chat.ai.quotes = {"openness": ["I built ... myself", QUOTE]}
    finish(chat)
    assert sub(chat.db.card, "openness")["score"] == 5
    assert chat.db.card["recommendation"] == "proceed"


def test_a_switched_off_question_is_not_asked_or_scored(chat):
    only(chat, "e_project")
    finish(chat)
    assert {m["question_id"] for m in chat.db.messages} == {"e_project"}
    card = chat.db.card
    assert sub(card, "openness")["status"] == "switched_off"
    assert [row["id"] for row in card["scores"] if row["score"] is not None] == [
        "communication",
        "ownership",
        "role_fit",
    ]
    assert card["recommendation"] == "proceed"  # what was never asked does not count against them


def test_a_change_by_hr_does_not_touch_a_running_interview(chat):
    chat.start()
    only(chat, ids()[0])
    chat.say(ANSWER)
    assert chat.db.interview["question_id"] == ids()[1]


def test_a_skipped_answer_is_left_to_hr(chat):
    only(chat, "e_learning", "e_feedback")
    chat.start()
    chat.say(ANSWER)
    chat.say("skip")
    assert sub(chat.db.card, "openness")["status"] == "no_answer"
    assert chat.db.card["recommendation"] == "hold"


def test_listening_is_judged_on_the_answers_to_follow_ups(chat):
    only(chat, "e_project")
    chat.start()
    chat.say(ANSWER)
    chat.say("I would have built the search part sooner.")
    assert sub(chat.db.card, "listening")["score"] == 5
    assert "(answering a follow-up that pushed back)" in chat.ai.transcripts["listening"]


def test_listening_is_not_assessed_without_a_follow_up(chat):
    only(chat, "e_feedback")
    finish(chat)
    assert sub(chat.db.card, "listening")["status"] == "not_enough"


def custom(items, **extra):
    template = {"id": "mine", "name": "Mine", "fresher": items, "experienced": items} | extra
    return {"default": "mine", "custom": [template]}


def test_hr_makes_a_template_and_sets_the_default(chat):
    url = "/api/hr/templates"
    assert chat.client.get(url).status_code == 401
    theme = [{"kind": "theme", "text": "Testing a model", "assesses": ["openness"]}]
    bad = [
        custom([]),
        custom([{"kind": "bank", "id": "nope"}]),
        custom([{"kind": "fixed", "text": "What is your religion?", "assesses": ["openness"]}]),
        custom(theme, id="quick"),
        {"default": "gone", "custom": []},
    ]
    for body in bad:
        assert chat.client.put(url, headers=HR, json=body).status_code == 422, body
    assert chat.client.put(url, headers=HR, json=custom(theme)).status_code == 200
    saved = chat.client.get(url, headers=HR).json()
    assert saved["default"] == "mine"
    assert [(t["id"], t["builtin"]) for t in saved["templates"]] == [
        ("quick", True),
        ("full", True),
        ("mine", False),
    ]



@pytest.mark.parametrize(
    ("scores", "incomplete", "expected"),
    [
        ([4, 4, 4, 3, 3, 3], False, "proceed"),  # exactly 3.5
        ([4, 4, 4, 3, 3, 3], True, "hold"),
        ([5, 5, 5, 5, 5, 2], False, "hold"),  # one low score
        ([4, 4, 3, 3, 3, 3], False, "hold"),
        ([3, 3, 3, 2, 2, 2], False, "hold"),  # exactly 2.5
        ([3, 3, 2, 2, 2, 2], False, "reject"),
        ([3, 3, 2, 2, 2, 2], True, "reject"),
        ([5, 5, 5, 5, 5, None], False, "hold"),  # a missing score is always left to HR
        ([1, 1, 1, 1, 1, None], False, "hold"),
    ],
)
def test_recommendation_rule(scores, incomplete, expected):
    assert scorecard.recommend(scores, incomplete) == expected


def test_a_trait_seen_in_one_answer_is_low_confidence():
    def seen(trait, message_id):
        return {"trait": trait, "quote": "q", "note": "n", "message_id": message_id}

    result = scorecard.impressions(
        [seen("ownership", 2), seen("ownership", 4), seen("curiosity", 2), seen("curiosity", 2)]
    )
    assert [(i["trait"], i["confidence"]) for i in result] == [
        ("ownership", "medium"),
        ("curiosity", "low"),
    ]


def test_hr_can_retry_after_the_ai_fails(chat):
    chat.ai.broken = True
    finish(chat)  # the candidate still finishes normally
    assert chat.db.card is None
    assert chat.client.post(URL, headers=HR).status_code == 502
    chat.ai.broken = False
    assert chat.client.post(URL, headers=HR).json()["recommendation"] == "proceed"
    chat.db.interview["final_decision"] = "hold"
    assert chat.client.post(URL, headers=HR).status_code == 409


def test_an_abandoned_interview_is_scored_only_after_silence(chat):
    chat.start()
    chat.say(ANSWER)
    assert chat.client.post(URL).status_code == 401
    assert chat.client.post(URL, headers=HR).status_code == 409  # may still be going on
    for message in chat.db.messages:
        message["created_at"] = (chat.db.started - timedelta(minutes=31)).isoformat()
    card = chat.client.post(URL, headers=HR).json()
    assert card["incomplete"] and card["recommendation"] == "hold"
