from app import engine, scorecard
from app.content import get_content


def answered(qid, mid, content):
    return {"id": mid, "question_id": qid, "sender": "candidate", "content": content}


def test_a_request_to_repeat_is_not_scored_as_an_answer():
    question = next(q for q in get_content().questions["experienced"] if q.stage == "assess")
    kept = [
        answered(question.id, 1, "Can you repeat that?"),
        answered(question.id, 2, engine.NO_ANSWER),
    ]
    parts = scorecard._parts({"stated": {"asides": [1]}}, False, kept)
    assert {parts[sub].status for sub in question.assesses} == {"no_answer"}


def test_parts_never_reached_and_unverified_checks_mean_hold():
    rows = [
        {
            "name": "A",
            "score": 1.0,
            "subcriteria": [
                {"name": "Reached", "status": "scored", "checks": [{"status": "unverified"}]},
                {"name": "Later", "status": "not_reached", "checks": []},
            ],
        }
    ]
    reasons = scorecard.hold_reasons(rows, 1.0, True)
    assert "Could not be verified: Reached" in reasons and "Not reached: Later" in reasons


def test_the_last_question_can_still_have_a_follow_up():
    question = next(q for q in get_content().questions["experienced"] if q.stage == "assess")
    prompt = engine._system_prompt({"name": "Asha"}, question, None, ["next", "follow_up"])
    assert "Allowed moves" in prompt and '"follow_up"' in prompt
