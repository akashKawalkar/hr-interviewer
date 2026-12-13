from datetime import timedelta
from uuid import uuid4

import pytest
from test_interview import Chat, ChatDatabase, FakeAI, ids

from app import scorecard
from app.config import Settings, get_settings
from app.llm import LLMError, Reply, ToolCall
from app.main import app

CANDIDATE = str(uuid4())
URL = f"/api/hr/candidates/{CANDIDATE}/scorecard"
HR = {"X-HR-Passcode": "letmein"}
ANSWER = "I built the search part myself."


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


def entry(competency_id, score=4, quote="built the search part"):
    return {"competency_id": competency_id, "score": score, "quote": quote, "reason": "Did it."}


ALL = [
    "communication",
    "motivation_learning",
    "ownership",
    "pressure_handling",
    "role_fit",
    "culture_fit",
]


class ScoringAI(FakeAI):
    """Interviews like FakeAI, and records the scores it is given."""

    def __init__(self):
        super().__init__()
        self.scores = [entry(c) for c in ALL]
        self.broken, self.transcripts = False, []
        self.drafts = []  # one per call; after that, `scores` is used

    def generate(self, system, messages, **kwargs):
        if not kwargs.get("tools"):
            return super().generate(system, messages, **kwargs)
        self.transcripts.append(messages[0].text)
        if self.broken:
            raise LLMError("down")
        scores = self.drafts.pop(0) if self.drafts else self.scores
        if isinstance(scores, Exception):
            raise scores
        arguments = {"scores": scores, "summary": "Built a search feature."}
        return Reply(tool_calls=[ToolCall(name="record_scorecard", arguments=arguments)])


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
    assert state["step"] == "closed"


def test_scorecard_is_made_when_the_interview_ends_without_salary_figures(chat):
    finish(chat)
    assert chat.db.card["recommendation"] == "proceed" and not chat.db.card["incomplete"]
    assert chat.db.card["average"] == 4
    assert len(chat.ai.transcripts) == 1
    assert "1,200,000" not in chat.ai.transcripts[0]


def test_scores_without_a_real_quote_are_not_counted(chat):
    chat.ai.scores = [
        entry("communication", quote="I BUILT the  search part"),  # spacing and capitals are fine
        entry("ownership", quote="I led a team of ten"),  # never said
        entry("role_fit", quote="search"),  # too short to be evidence
        entry("culture_fit", score=9),
        entry("pressure_handling", score=None),
    ]  # motivation_learning is missing altogether
    finish(chat)
    scores = {s["id"]: s["score"] for s in chat.db.card["scores"]}
    assert scores == dict.fromkeys(ALL) | {"communication": 4}
    assert chat.db.card["recommendation"] == "hold"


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


def test_one_missing_score_means_hold_and_says_why(chat):
    chat.ai.scores = [entry(c, score=5) for c in ALL[:-1]] + [entry("culture_fit", score=None)]
    finish(chat)
    assert chat.db.card["recommendation"] == "hold" and chat.db.card["average"] == 5
    assert chat.db.card["hold_reasons"] == ["Not enough evidence: Culture fit"]
    assert len(chat.ai.transcripts) == 1  # "no evidence" is an answer, so it is not retried


def test_a_refused_quote_is_asked_for_again(chat):
    good, bad = [entry(c) for c in ALL], [entry(c) for c in ALL[:-1]]
    bad.append(entry("culture_fit", quote="I built ... myself"))
    chat.ai.drafts = [bad, good]
    finish(chat)
    assert chat.db.card["recommendation"] == "proceed" and chat.db.card["hold_reasons"] == []


def test_a_quote_refused_twice_is_not_called_missing_evidence(chat):
    chat.ai.scores = [entry(c) for c in ALL[:-1]] + [entry("culture_fit", quote="never said this")]
    finish(chat)
    assert chat.db.card["recommendation"] == "hold"
    assert chat.db.card["hold_reasons"] == ["Score could not be verified: Culture fit"]


def test_a_failed_retry_keeps_the_first_scores(chat):
    chat.ai.drafts = [[entry(c) for c in ALL[:-1]], LLMError("down")]
    finish(chat)
    assert chat.db.card["average"] == 4 and chat.db.card["recommendation"] == "hold"
