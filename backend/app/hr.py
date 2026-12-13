"""Endpoints for HR. Every one of them needs the passcode."""

import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.content import get_content
from app.db import Database, DatabaseError, get_db
from app.resume import MAX_BYTES, ResumeError, read_resume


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
    status: str
    form_submitted: bool
    token: str


@router.get("/candidates")
def list_candidates(db: Annotated[Database, Depends(get_db)]) -> list[CandidateRow]:
    rows = []
    for candidate in db.list_candidates():
        # Supabase gives one object for a one-to-one link; accept a list too.
        interview = candidate["interviews"]
        if isinstance(interview, list):
            interview = interview[0] if interview else None
        if not interview:
            continue
        rows.append(
            CandidateRow(
                id=candidate["id"],
                name=candidate["name"],
                email=candidate["email"],
                status=interview["status"],
                form_submitted=candidate["form_submitted_at"] is not None,
                token=interview["token"],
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
) -> Created:
    if not name.strip():
        raise HTTPException(422, "Enter the candidate's name.")
    pdf = resume.file.read(MAX_BYTES + 1)
    try:
        text = read_resume(pdf)  # checked first, so a bad file leaves nothing behind
    except ResumeError as error:
        raise HTTPException(422, str(error)) from error

    role = get_content().company.role
    candidate = db.create_candidate(name.strip(), email.strip(), role)
    path = None
    try:
        path = db.upload_resume(candidate["id"], pdf)
        db.update_candidate(candidate["id"], {"resume_path": path, "resume_text": text})
        interview = db.create_interview(candidate["id"])
    except DatabaseError:
        if path:
            db.delete_resume(path)
        db.delete_candidate(candidate["id"])
        raise
    return Created(token=interview["token"])
