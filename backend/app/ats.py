"""Mock ATS push: builds the record a real applicant tracking system would be sent.

No real system is connected. HR downloads the record as a JSON file.
"""

from datetime import UTC, datetime


def record(notes: dict) -> dict:
    """Takes the notes page data. The transcript stays out: candidate notes are confidential."""
    card = notes["scorecard"] or {}
    return {
        "mock": True,
        "exported_at": datetime.now(UTC).isoformat(),
        "candidate": {key: notes[key] for key in ("name", "email", "role")},
        "decision": notes["decision"],
        "ai_recommendation": card.get("recommendation"),
        "average_score": card.get("average"),
        "incomplete_interview": card.get("incomplete"),
        "scores": {s["id"]: s["score"] for s in card.get("scores", [])},
        # A welfare concern is for HR only, not for the tracking system.
        "flags": [
            {"type": f["type"], "status": f["status"]}
            for f in notes["flags"]
            if f["type"] != "distress"
        ],
    }
