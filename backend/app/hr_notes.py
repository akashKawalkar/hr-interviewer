"""Everything HR sees about one candidate, gathered for the notes page."""

from app import scorecard
from app.engine import questions_for


def _verify_answers(candidate: dict, stated: dict, messages: list[dict]) -> list[dict]:
    """What was said about joining date and location, to read beside the form."""
    if candidate["experience_years"] is None:
        return []
    questions = questions_for(candidate, stated)
    # The introduction is left out: the form does not cover it.
    checked = [q for q in questions if q.stage == "verify" and not q.id.endswith("_intro")]
    return [
        {"question": q.text, "message_id": m["id"], "answer": m["content"]}
        for q in checked
        for m in messages
        if m["question_id"] == q.id and m["sender"] == "candidate"
    ]


def recordings(message: dict) -> list[str]:
    """Where the audio of one answer is kept."""
    return ((message.get("metrics") or {}).get("voice") or {}).get("recordings") or []


def build(candidate: dict, interview: dict, messages: list[dict], flags: list, card: dict | None) -> dict:
    stated = interview["stated"]
    form = (
        "experience_years",
        "current_ctc",
        "expected_ctc",
        "notice_period_days",
        "current_location",
        "open_to_relocate",
    )
    done = interview["status"] in ("completed", "abandoned")  # abandoned: no response
    stale = interview["status"] == "in_progress" and scorecard.is_stale(messages)
    return {
        "name": candidate["name"],
        "email": candidate["email"],
        "role": candidate["role"],
        "has_resume": bool(candidate.get("resume_path")),
        "form": {key: candidate[key] for key in form} if candidate["form_submitted_at"] else None,
        "status": interview["status"],
        "can_decide": done or stale,
        "decision": {
            key: interview.get(key)
            for key in ("final_decision", "decided_by", "decision_note", "decided_at")
        }
        if interview.get("final_decision")
        else None,
        "stated": {
            "current_ctc": stated.get("current_ctc"),
            "expected_ctc": stated.get("expected_ctc"),
        },
        "ended": stated.get("ended"),
        "photo": interview.get("environment_check"),
        "candidate_questions": stated.get("candidate_questions", []),
        "verify_answers": _verify_answers(candidate, stated, messages),
        "scorecard": card["data"] if card else None,
        "can_score": (done or stale) and not interview.get("final_decision"),
        "impressions": (
            card["data"]["impressions"]
            if card
            else scorecard.impressions(stated.get("observations", []))
        ),
        "flags": [
            {
                k: f.get(k)
                for k in (
                    "id",
                    "type",
                    "evidence",
                    "status",
                    "message_id",
                    "decided_by",
                    "decision_note",
                )
            }
            for f in flags
        ],
        "messages": [
            {
                "id": m["id"],
                "sender": m["sender"],
                "content": m["content"],
                "response_ms": (m.get("metrics") or {}).get("response_ms"),
                "first_key_ms": (m.get("metrics") or {}).get("first_key_ms"),
                "think_seconds": (m.get("metrics") or {}).get("think_seconds"),
                "spoken": "voice" in (m.get("metrics") or {}),
                "corrections": ((m.get("metrics") or {}).get("voice") or {}).get("corrections", []),
                "has_audio": bool(recordings(m)),
            }
            for m in messages
        ],
    }
