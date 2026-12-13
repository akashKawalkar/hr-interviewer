"""The human checkpoint: HR reviews flags and records the final decision. The AI does neither."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app import salary, scorecard
from app.db import Database


class Signed(BaseModel):
    """Who decided and why."""

    model_config = ConfigDict(str_strip_whitespace=True)

    by: str = Field(min_length=1, max_length=100)
    note: str = Field(min_length=1, max_length=1000)


class FlagReview(Signed):
    status: Literal["approved", "rejected"]


class Decision(Signed):
    decision: Literal["proceed", "hold", "reject"]


def _now() -> str:
    return datetime.now(UTC).isoformat()


def review_flag(db: Database, interview: dict, flag_id: int, review: FlagReview) -> None:
    if all(flag["id"] != flag_id for flag in db.list_flags(interview["id"])):
        raise HTTPException(404, "Flag not found.")
    db.update_flag(
        flag_id,
        {
            "status": review.status,
            "decided_by": review.by,
            "decision_note": review.note,
            "decided_at": _now(),
        },
    )


def decide(db: Database, interview: dict, choice: Decision) -> None:
    """A reviewed flag, approved or rejected, no longer blocks Proceed."""
    stale = interview["status"] == "in_progress" and scorecard.is_stale(
        db.list_messages(interview["id"])
    )
    if interview["status"] not in ("completed", "abandoned") and not stale:
        raise HTTPException(409, "The interview is not finished yet.")
    if choice.decision == "proceed":
        waiting = sum(flag["status"] == "open" for flag in db.list_flags(interview["id"]))
        if waiting:
            raise HTTPException(409, f"Review the open flags first ({waiting}).")
    db.update_interview(
        interview["id"],
        {
            "final_decision": choice.decision,
            "decided_by": choice.by,
            "decision_note": choice.note,
            "decided_at": _now(),
        },
    )


def salary_rows(candidates: list[dict], bands: list[dict]) -> list[dict]:
    """Every candidate who gave a figure, against the band for their level."""
    by_level = {(b["role"], b["level"]): b for b in bands}
    rows = []
    for candidate in candidates:
        interview = candidate["interviews"]
        if isinstance(interview, list):
            interview = interview[0] if interview else None
        if not interview or candidate["form_submitted_at"] is None:
            continue
        level = salary.level_for(float(candidate["experience_years"]))
        band = by_level.get((candidate["role"], level))
        said = interview["stated"].get("expected_ctc")

        def position(figure: int | None) -> str | None:
            if figure is None or not band:
                return None
            return salary.compare(figure, band["min_ctc"], band["max_ctc"])

        flag = next((f for f in interview.get("flags", []) if f["type"] == "salary_out_of_band"), None)
        rows.append(
            {
                "id": candidate["id"],
                "name": candidate["name"],
                "level": level,
                "min_ctc": band["min_ctc"] if band else None,
                "max_ctc": band["max_ctc"] if band else None,
                "form_expected": candidate["expected_ctc"],
                "form_position": position(candidate["expected_ctc"]),
                "interview_expected": said,
                "interview_position": position(said),
                "flag_status": flag["status"] if flag else None,
            }
        )
    return rows
