"""Endpoints for HR. Every one of them needs the passcode."""

import secrets
from typing import Annotated
from uuid import UUID

import numpy as np
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Response,
    UploadFile,
)
from pydantic import BaseModel

from app import ats, decisions, hr_notes, jobs, photo, scorecard, templates
from app.config import Settings, get_settings
from app.content import get_content
from app.db import Database, DatabaseError, get_db
from app.llm import LLM, LLMError, get_llm
from app.resume import MAX_BYTES, ResumeError, read_resume
from app.voice import audio, delivery, prepare, vocabulary


RUN_SCHEMA = "Run schema.sql again in the Supabase SQL editor, then reload this page."


def require_passcode(
    settings: Annotated[Settings, Depends(get_settings)],
    x_hr_passcode: Annotated[str, Header()] = "",
) -> None:
    expected = settings.value("HR_PASSCODE")
    if not expected:
        raise HTTPException(503, "Set HR_PASSCODE in backend/.env, then restart the backend.")
    if not secrets.compare_digest(x_hr_passcode.encode(), expected.encode()):
        raise HTTPException(401, "Wrong passcode.")


router = APIRouter(prefix="/api/hr", dependencies=[Depends(require_passcode)])


class CandidateRow(BaseModel):
    id: str
    name: str
    email: str
    role: str
    status: str
    form_submitted: bool
    token: str
    recommendation: str | None  # None until there is a scorecard
    hold_reasons: list[str]
    decision: str | None  # the human one
    open_flags: int
    allow_typing: bool
    photo_check: bool
    photo_concern: bool  # the AI saw something in the photo, or could not look


def _one(linked):
    """Supabase gives one object for a one-to-one link; accept a list too."""
    if isinstance(linked, list):
        return linked[0] if linked else None
    return linked


@router.get("/candidates")
def list_candidates(db: Annotated[Database, Depends(get_db)]) -> list[CandidateRow]:
    rows = []
    for candidate in db.list_candidates():
        interview = _one(candidate["interviews"])
        if not interview:
            continue
        card = _one(interview.get("scorecards"))
        seen = interview.get("environment_check")
        rows.append(
            CandidateRow(
                id=candidate["id"],
                name=candidate["name"],
                email=candidate["email"],
                role=candidate["role"],
                status=interview["status"],
                form_submitted=candidate["form_submitted_at"] is not None,
                token=interview["token"],
                recommendation=card["recommendation"] if card else None,
                hold_reasons=card["data"].get("hold_reasons", []) if card else [],
                decision=interview.get("final_decision"),
                open_flags=sum(f["status"] == "open" for f in interview.get("flags", [])),
                allow_typing=bool(interview.get("allow_typing")),
                photo_check=bool(interview.get("photo_check")),
                photo_concern=bool(seen) and (not seen.get("checked") or bool(photo.tips(seen))),
            )
        )
    return rows


class Created(BaseModel):
    token: str


@router.post("/candidates", status_code=201)
def create_candidate(
    db: Annotated[Database, Depends(get_db)],
    name: Annotated[str, Form(max_length=100)],
    email: Annotated[str, Form(max_length=200, pattern=r"^\s*[^@\s]+@[^@\s]+\.[^@\s]+\s*$")],
    resume: Annotated[UploadFile, File()],
    llm: Annotated[LLM, Depends(get_llm)],
    background: BackgroundTasks,
    template: Annotated[str, Form(max_length=40)] = "",  # empty: the default one
    job: Annotated[str, Form(max_length=60)] = "",  # empty: the one that comes with the app
) -> Created:
    if not name.strip():
        raise HTTPException(422, "Enter the candidate's name.")
    pdf = resume.file.read(MAX_BYTES + 1)
    try:
        text = read_resume(pdf)  # checked first, so a bad file leaves nothing behind
    except ResumeError as error:
        raise HTTPException(422, str(error)) from error

    role = _role(db, job)
    if template:
        saved = templates.settings_for(db, role)
        if template not in {t.id for t in [*templates.builtin(), *saved.custom]}:
            raise HTTPException(422, "That template no longer exists. Reload the page.")
    candidate = db.create_candidate(name.strip(), email.strip(), role)
    path = None
    try:
        path = db.upload_resume(candidate["id"], pdf)
        db.update_candidate(candidate["id"], {"resume_path": path, "resume_text": text})
        interview = db.create_interview(candidate["id"])
        if template:
            db.update_interview(interview["id"], {"stated": {"template_id": template}})
    except DatabaseError:
        if path:
            db.delete_resume(path)
        db.delete_candidate(candidate["id"])
        raise
    background.add_task(vocabulary.prepare, db, llm, interview["id"], text, role)
    return Created(token=interview["token"])


@router.post("/candidates/{candidate_id}/scorecard")
def make_scorecard(
    candidate_id: UUID,
    db: Annotated[Database, Depends(get_db)],
    llm: Annotated[LLM, Depends(get_llm)],
) -> dict:
    """For a failed automatic run, or a candidate who left partway."""
    interview = db.get_interview_for_candidate(str(candidate_id))
    if not interview:
        raise HTTPException(404, "Candidate not found.")
    if interview.get("final_decision"):
        raise HTTPException(409, "A final decision is already recorded.")
    messages = db.list_messages(interview["id"])
    stale = interview["status"] == "in_progress" and scorecard.is_stale(messages)
    if interview["status"] not in ("completed", "abandoned") and not stale:
        raise HTTPException(
            409,
            f"The interview is not finished. An unfinished one can be scored after "
            f"{scorecard.STALE_AFTER_MINUTES} minutes of silence.",
        )
    candidate = db.get_candidate(str(candidate_id))
    try:
        return scorecard.create(db, llm, interview, candidate, messages)
    except LLMError as error:
        raise HTTPException(502, f"Could not create the scorecard: {error}. Try again.") from error


def _candidate(db: Database, candidate_id: UUID) -> dict:
    candidate = db.get_candidate(str(candidate_id))
    if not candidate:
        raise HTTPException(404, "Candidate not found.")
    return candidate


@router.get("/candidates/{candidate_id}")
def read_notes(candidate_id: UUID, db: Annotated[Database, Depends(get_db)]) -> dict:
    candidate = _candidate(db, candidate_id)
    interview = db.get_interview_for_candidate(str(candidate_id))
    if not interview:
        raise HTTPException(404, "Candidate not found.")
    return hr_notes.build(
        candidate,
        interview,
        db.list_messages(interview["id"]),
        db.list_flags(interview["id"]),
        db.get_scorecard(interview["id"]),
    )


@router.delete("/candidates/{candidate_id}", status_code=204)
def delete_candidate(candidate_id: UUID, db: Annotated[Database, Depends(get_db)]) -> None:
    """Removes the candidate for good, with everything they gave and everything made from it."""
    _candidate(db, candidate_id)
    interview = db.get_interview_for_candidate(str(candidate_id))
    # Files first: if that fails, the candidate is still listed and HR can try again.
    db.delete_files(str(candidate_id), interview["id"] if interview else None)
    db.delete_candidate(str(candidate_id))  # the database removes the rest with it


@router.get("/candidates/{candidate_id}/resume")
def read_resume_file(candidate_id: UUID, db: Annotated[Database, Depends(get_db)]) -> Response:
    path = _candidate(db, candidate_id).get("resume_path")
    if not path:
        raise HTTPException(404, "There is no resume for this candidate.")
    return Response(db.download_resume(path), media_type="application/pdf")


def _interview(db: Database, candidate_id: UUID) -> dict:
    interview = db.get_interview_for_candidate(str(candidate_id))
    if not interview:
        raise HTTPException(404, "Candidate not found.")
    return interview


@router.post("/candidates/{candidate_id}/flags/{flag_id}")
def review_flag(
    candidate_id: UUID,
    flag_id: int,
    review: decisions.FlagReview,
    db: Annotated[Database, Depends(get_db)],
) -> dict:
    decisions.review_flag(db, _interview(db, candidate_id), flag_id, review)
    return {"saved": True}


@router.post("/candidates/{candidate_id}/decision")
def record_decision(
    candidate_id: UUID,
    choice: decisions.Decision,
    db: Annotated[Database, Depends(get_db)],
) -> dict:
    decisions.decide(db, _interview(db, candidate_id), choice)
    return {"saved": True}


class Typing(BaseModel):
    allowed: bool


@router.post("/candidates/{candidate_id}/typing")
def set_typing(
    candidate_id: UUID, typing: Typing, db: Annotated[Database, Depends(get_db)]
) -> dict:
    """Lets one candidate type their answers instead of speaking."""
    db.update_interview(_interview(db, candidate_id)["id"], {"allow_typing": typing.allowed})
    return {"saved": True}


class PhotoCheck(BaseModel):
    required: bool


@router.post("/candidates/{candidate_id}/photo-check")
def set_photo_check(
    candidate_id: UUID, choice: PhotoCheck, db: Annotated[Database, Depends(get_db)]
) -> dict:
    """Whether this candidate is photographed before the interview."""
    db.update_interview(_interview(db, candidate_id)["id"], {"photo_check": choice.required})
    return {"saved": True}


@router.get("/candidates/{candidate_id}/photo")
def read_photo(candidate_id: UUID, db: Annotated[Database, Depends(get_db)]) -> Response:
    interview = _interview(db, candidate_id)
    if not interview.get("environment_check"):
        raise HTTPException(404, "There is no photo for this candidate.")
    return Response(db.download_photo(interview["id"]), media_type="image/jpeg")


@router.get("/candidates/{candidate_id}/answers/{message_id}/audio")
def read_answer_audio(
    candidate_id: UUID, message_id: int, db: Annotated[Database, Depends(get_db)]
) -> Response:
    """The candidate's voice for one answer: its stretches of speech, joined."""
    interview = _interview(db, candidate_id)
    message = next((m for m in db.list_messages(interview["id"]) if m["id"] == message_id), None)
    paths = hr_notes.recordings(message) if message else []
    if not paths:
        raise HTTPException(404, "There is no recording for this answer.")
    joined = np.concatenate([audio.read_wav(db.download_recording(path)) for path in paths])
    return Response(audio.write_wav(joined, audio.RATE), media_type="audio/wav")


_pitches: dict[tuple[str, ...], dict | None] = {}  # recordings never change


@router.get("/candidates/{candidate_id}/delivery")
def read_delivery(candidate_id: UUID, db: Annotated[Database, Depends(get_db)]) -> dict:
    """How the spoken answers sounded. Separate from the notes, as it reads every recording."""
    interview = _interview(db, candidate_id)

    def pitch_of(message: dict) -> dict | None:
        paths = tuple(hr_notes.recordings(message))
        if not paths or not delivery.pitch_available():
            return None
        if paths not in _pitches:
            try:
                parts = [audio.read_wav(db.download_recording(path)) for path in paths]
                _pitches[paths] = delivery.pitch(np.concatenate(parts))
            except (DatabaseError, audio.AudioError):
                return None  # the other measures still show
        return _pitches[paths]

    return delivery.report(db.list_messages(interview["id"]), pitch_of)


def _role(db: Database, job: str) -> str:
    """The name of the job asked for; the built-in one if none was."""
    if not job:
        return get_content().company.role
    if all(other.name != job for other in _listed_jobs(db)):
        raise HTTPException(422, "That job no longer exists. Reload the page.")
    return job


@router.get("/jobs")
def read_jobs(db: Annotated[Database, Depends(get_db)]) -> dict:
    bands: dict[str, dict] = {}
    for band in db.list_bands():
        figures = {"min_ctc": band["min_ctc"], "max_ctc": band["max_ctc"]}
        bands.setdefault(band["role"], {})[band["level"]] = figures
    return {
        "levels": jobs.LEVELS,
        "jobs": [
            job.model_dump()
            | {"builtin": jobs.is_builtin(job.name), "bands": bands.get(job.name, {})}
            for job in _listed_jobs(db)
        ],
    }


def _listed_jobs(db: Database) -> list[jobs.Job]:
    """Every job. A database failure stops the request, so a job is never taken as missing."""
    try:
        rows = db.list_jobs()
    except DatabaseError as error:
        if jobs.missing_table(error):
            raise HTTPException(503, RUN_SCHEMA) from error
        raise
    return [jobs.builtin(), *(jobs.Job(name=r["name"], about=r["about"]) for r in rows)]


def _save_job(db: Database, job: jobs.Saved, new: bool, background: BackgroundTasks) -> dict:
    if wrong := jobs.problem(job):
        raise HTTPException(422, wrong)
    try:
        jobs.save(db, job, new)
    except DatabaseError as error:
        if jobs.missing_table(error):
            raise HTTPException(503, RUN_SCHEMA) from error
        if error.status == 409:
            raise HTTPException(409, "There is already a job with that name.") from error
        if error.status == 404:
            raise HTTPException(404, "That job no longer exists. Reload the page.") from error
        raise
    if not jobs.is_builtin(job.name):
        facts = jobs.facts(db, job.name)[len(get_content().faq) :]
        background.add_task(prepare.job, job.name, facts)
    return {"saved": True}


@router.post("/jobs", status_code=201)
def add_job(
    job: jobs.Saved, db: Annotated[Database, Depends(get_db)], background: BackgroundTasks
) -> dict:
    taken = _listed_jobs(db)
    if any(other.name.lower() == job.name.lower() for other in taken):
        raise HTTPException(409, "There is already a job with that name.")
    if len(taken) >= jobs.MAX_JOBS:
        raise HTTPException(409, f"At most {jobs.MAX_JOBS} jobs.")
    return _save_job(db, job, True, background)  # the database refuses a name taken meanwhile


@router.put("/jobs")
def change_job(
    job: jobs.Saved, db: Annotated[Database, Depends(get_db)], background: BackgroundTasks
) -> dict:
    """Changes the description and bands. The name stays, as candidates are filed under it."""
    if all(other.name != job.name for other in _listed_jobs(db)):
        raise HTTPException(404, "That job no longer exists. Reload the page.")
    return _save_job(db, job, False, background)


@router.get("/templates")
def read_templates(db: Annotated[Database, Depends(get_db)], job: str = "") -> dict:
    content = get_content()
    role = _role(db, job)
    try:
        db.get_template_settings(role)
    except DatabaseError as error:
        raise HTTPException(503, RUN_SCHEMA) from error
    saved = templates.settings_for(db, role)
    builtin = {t.id for t in templates.builtin()}
    return {
        "role": role,
        "default": saved.default,
        "templates": [
            t.model_dump() | {"builtin": t.id in builtin}
            for t in [*templates.builtin(), *saved.custom]
        ],
        "bank": {
            track: [
                {"id": q.id, "stage": q.stage, "text": q.text, "assesses": q.assesses}
                for q in content.questions[track]
            ]
            for track in templates.TRACKS
        },
        "competencies": [
            {
                "name": c.name,
                "subcriteria": [
                    {"id": s.id, "name": s.name}
                    for s in c.subcriteria
                    if not s.from_follow_ups
                ],
            }
            for c in content.competencies
        ],
    }


@router.put("/templates")
def save_templates(
    choice: templates.Settings, db: Annotated[Database, Depends(get_db)], job: str = ""
) -> dict:
    """Applies to interviews that start from now on."""
    if wrong := templates.problem(choice):
        raise HTTPException(422, wrong)
    try:
        db.set_template_settings(_role(db, job), choice.model_dump())
    except DatabaseError as error:
        raise HTTPException(503, RUN_SCHEMA) from error
    return {"saved": True}


@router.get("/salary")
def salary_check(db: Annotated[Database, Depends(get_db)]) -> dict:
    bands = db.list_bands()
    return {"bands": bands, "candidates": decisions.salary_rows(db.list_candidates(), bands)}


@router.get("/candidates/{candidate_id}/ats")
def export_to_ats(candidate_id: UUID, db: Annotated[Database, Depends(get_db)]) -> dict:
    """Only after a person has decided."""
    notes = read_notes(candidate_id, db)
    if not notes["decision"]:
        raise HTTPException(409, "Record a final decision first.")
    return ats.record(notes)
