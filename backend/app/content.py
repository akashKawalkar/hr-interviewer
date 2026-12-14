"""Loads the company profile, competencies and question sets from app/content/*.yaml."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, model_validator

CONTENT_DIR = Path(__file__).resolve().parent / "content"

Stage = Literal["verify", "assess", "salary", "close"]
STAGES: tuple[Stage, ...] = ("verify", "assess", "salary", "close")
Track = Literal["fresher", "experienced"]


class Company(BaseModel):
    name: str
    location: str
    role: str
    about: str
    values: list[str]
    role_facts: list[str] = []  # about the role above only


class Check(BaseModel):
    """One yes/no thing to look for in the answers."""

    id: str
    label: str  # what HR reads
    text: str  # what the AI is asked


class Subcriterion(BaseModel):
    id: str
    name: str
    checks: list[Check]
    from_follow_ups: bool = False  # judged on answers to follow-ups, whatever the question


class Competency(BaseModel):
    id: str
    name: str
    subcriteria: list[Subcriterion]


class Question(BaseModel):
    id: str
    stage: Stage
    text: str
    assesses: list[str] = []  # sub-criteria ids
    think_seconds: int = 15  # thinking time it deserves, to compare pauses like with like
    challenge: bool = False  # may carry the one gentle challenge
    answer_time: str = ""  # how long a full answer usually takes, shown to the candidate
    theme: str = ""  # a topic from a template; the AI words the text for each candidate


class Consent(BaseModel):
    version: str
    points: list[str]
    photo_point: str  # added when HR has the photo check on


class Content(BaseModel):
    company: Company
    rules: list[str]
    competencies: list[Competency]
    faq: list[str]  # what the interviewer may tell a candidate, word for word
    questions: dict[Track, list[Question]]

    @model_validator(mode="after")
    def check_references(self) -> "Content":
        """Catches editing mistakes in the YAML files as soon as they are loaded."""
        known = {c.id for c in self.competencies}
        if len(known) != len(self.competencies):
            raise ValueError("competency ids must be unique")

        subs = [s for c in self.competencies for s in c.subcriteria]
        if len({s.id for s in subs}) != len(subs):
            raise ValueError("sub-criterion ids must be unique")

        ids = [q.id for qs in self.questions.values() for q in qs]
        if len(set(ids)) != len(ids):
            raise ValueError("question ids must be unique")

        for track, questions in self.questions.items():
            order = [STAGES.index(q.stage) for q in questions]
            if order != sorted(order):
                raise ValueError(f"{track}: questions must be in stage order")
            used = {s for q in questions for s in q.assesses}
            asked = {s.id for s in subs if not s.from_follow_ups}
            if used - asked:
                raise ValueError(f"{track}: unknown sub-criteria {used - asked}")
            if asked - used:
                raise ValueError(f"{track}: no question covers {asked - used}")
        return self


def _read(name: str):
    return yaml.safe_load((CONTENT_DIR / name).read_text(encoding="utf-8"))


@lru_cache
def get_content() -> Content:
    competencies = _read("competencies.yaml")
    return Content(
        company=_read("company.yaml"),
        rules=competencies["rules"],
        competencies=competencies["competencies"],
        faq=_read("faq.yaml")["facts"],
        questions=_read("questions.yaml"),
    )


@lru_cache
def get_consent() -> Consent:
    return Consent(**_read("consent.yaml"))
