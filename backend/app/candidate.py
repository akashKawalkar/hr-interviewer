"""Endpoints behind the candidate's private link: consent first, then the form."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.content import Consent, get_consent, get_content
from app.db import Database, get_db

router = APIRouter(prefix="/api/interview/{token}")

Db = Annotated[Database, Depends(get_db)]
MAX_CTC = 100_000_000  # catches rupees typed where lakhs were asked for


def find(token: str, db: Db) -> tuple[dict, dict]:
    interview = db.get_interview_by_token(token)
    if not interview:
        raise HTTPException(404, "This interview link is not valid.")
    return interview, db.get_candidate(interview["candidate_id"])


Found = Annotated[tuple[dict, dict], Depends(find)]


class State(BaseModel):
    step: Literal["consent", "form", "ready", "closed"]
    name: str
    company: str
    role: str
    consent: Consent


def state_of(interview: dict, candidate: dict) -> State:
    if interview["status"] in ("completed", "abandoned"):
        step = "closed"
    elif not interview["consented_at"]:
        step = "consent"
    elif not candidate["form_submitted_at"]:
        step = "form"
    else:
        step = "ready"
    company = get_content().company
    return State(
        step=step,
        name=candidate["name"],
        company=company.name,
        role=candidate["role"],
        consent=get_consent(),
    )


@router.get("")
def read_state(found: Found) -> State:
    return state_of(*found)


class Agreement(BaseModel):
    version: str


@router.post("/consent")
def give_consent(agreement: Agreement, found: Found, db: Db) -> State:
    interview, candidate = found
    if agreement.version != get_consent().version:
        raise HTTPException(409, "The consent text has changed. Reload the page.")
    if interview["status"] == "invited" and not interview["consented_at"]:
        interview = db.update_interview(
            interview["id"],
            {
                "consented_at": datetime.now(UTC).isoformat(),
                "consent_version": agreement.version,
            },
        )
    return state_of(interview, candidate)


class CandidateForm(BaseModel):
    """Salaries are annual INR."""

    model_config = ConfigDict(str_strip_whitespace=True)

    experience_years: float = Field(ge=0, le=6)
    current_ctc: int = Field(ge=0, le=MAX_CTC)
    expected_ctc: int = Field(gt=0, le=MAX_CTC)
    notice_period_days: int = Field(ge=0, le=365)
    current_location: str = Field(min_length=1, max_length=100)
    open_to_relocate: Literal["yes", "no", "depends"]


@router.post("/form")
def submit_form(form: CandidateForm, found: Found, db: Db) -> State:
    interview, candidate = found
    step = state_of(interview, candidate).step
    if step == "consent":
        raise HTTPException(403, "Please give your consent first.")
    if step != "form":
        raise HTTPException(409, "The form has already been submitted.")
    changes = form.model_dump() | {
        "experience_years": round(form.experience_years, 1),
        "form_submitted_at": datetime.now(UTC).isoformat(),
    }
    candidate = db.update_candidate(candidate["id"], changes)
    return state_of(interview, candidate)
