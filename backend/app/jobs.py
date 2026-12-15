"""The jobs candidates are interviewed for.

One comes with the app (content/company.yaml); HR adds the others on the Jobs page. A job is its
name, what the work involves and a salary band for each level. Templates are kept per job too.
"""

import logging
from typing import get_args

from pydantic import BaseModel, ConfigDict, Field

from app.content import get_content
from app.db import Database, DatabaseError
from app.guardrails import has_prohibited_topic
from app.salary import Level

LEVELS: tuple[str, ...] = get_args(Level)
MAX_JOBS = 30
MAX_PAY = 100_000_000


class Band(BaseModel):
    """Annual INR."""

    min_ctc: int = Field(gt=0, le=MAX_PAY)
    max_ctc: int = Field(gt=0, le=MAX_PAY)


class Job(BaseModel):
    name: str
    about: str = ""  # one fact to a line, each read out word for word if a candidate asks


class Saved(Job):
    """A job as HR sends it. The limits are for HR's form only: company.yaml is not held to them."""

    model_config = ConfigDict(str_strip_whitespace=True)

    # Letters, digits, spaces and the marks job titles use: "C++ Developer", "UI/UX Designer".
    name: str = Field(min_length=2, max_length=60, pattern=r"^[\w +#./&()-]+$")
    about: str = Field(default="", max_length=1000)
    bands: dict[str, Band]


def builtin() -> Job:
    company = get_content().company
    return Job(name=company.role, about="\n".join(company.role_facts))


def is_builtin(name: str) -> bool:
    return name == get_content().company.role


def missing_table(error: DatabaseError) -> bool:
    """Only an old schema.sql. Any other database error is passed on."""
    return "PGRST205" in str(error) or "PGRST202" in str(error)


def added(db: Database) -> list[Job]:
    """The jobs HR added. Raises DatabaseError, except before schema.sql has been run again."""
    try:
        return [Job(name=row["name"], about=row["about"]) for row in db.list_jobs()]
    except DatabaseError as error:
        if not missing_table(error):
            raise
        logging.getLogger("uvicorn.error").error("Run schema.sql again: %s", error)
        return []


def find(db: Database, name: str) -> Job | None:
    if is_builtin(name):
        return builtin()
    return next((job for job in added(db) if job.name == name), None)


def _lines(about: str) -> list[str]:
    return [line.strip() for line in about.splitlines() if line.strip()]


def facts(db: Database, name: str) -> list[str]:
    """What the interviewer may tell a candidate for this job, word for word."""
    job = find(db, name)
    return [*get_content().faq, *(_lines(job.about) if job else [])]


def work(db: Database, name: str) -> str:
    """What HR wrote about a job they added, for the AI. The built-in job needs no more than the
    company's own description."""
    job = None if is_builtin(name) else find(db, name)
    return " ".join(_lines(job.about)) if job else ""


def problem(job: Saved) -> str:
    """Why this job cannot be saved, or ""."""
    if has_prohibited_topic(f"{job.name}\n{job.about}"):
        return "Age, religion, marital status and family cannot be part of a job."
    if set(job.bands) != set(LEVELS):
        return "Give a salary band for every level."
    for level, band in job.bands.items():
        if band.max_ctc < band.min_ctc:
            return f"{level}: the highest pay is below the lowest."
    return ""


def save(db: Database, job: Saved, new: bool) -> None:
    """The job and its bands are saved together or not at all. A new job never replaces one."""
    about = None if is_builtin(job.name) else job.about  # the built-in one is in company.yaml
    db.save_job(job.name, about, {level: b.model_dump() for level, b in job.bands.items()}, new)
