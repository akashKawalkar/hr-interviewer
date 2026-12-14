"""Gets the voice ready when the server starts, so the candidate does not wait for it."""

import logging
import time

from app import engine, jobs, templates
from app.content import get_content
from app.db import get_db
from app.llm import get_llm
from app.voice import tts, turn, vocabulary
from app.voice.api import LINES


def introductions(role: str) -> list[str]:
    """The greeting's middle part, for each length of interview that comes with the app."""
    return list(
        {
            engine.introduction(role, engine.minutes_for(templates.resolve(t, track)))
            for t in templates.builtin()
            for track in templates.TRACKS
        }
    )


def _speak(texts: list[str]) -> None:
    for text in texts:
        for part in tts.parts(text):
            tts.speak(part, keep=True)


def job(role: str, facts: list[str]) -> None:
    """Runs in the background when HR saves a job, so that its first candidate does not wait."""
    try:
        _speak([*introductions(role), *facts])
    except Exception as error:  # they are then spoken when first needed
        logging.getLogger("uvicorn.error").warning("Voice not prepared for %s: %s", role, error)


def fixed_texts() -> list[str]:
    """Everything the interviewer says word for word."""
    content = get_content()
    questions = [q.text for track in content.questions.values() for q in track]
    return [
        *LINES.values(),
        *introductions(content.company.role),
        *questions,
        engine.SALARY_BOXES,
        engine.SCRIPTED_FOLLOW_UP,
        engine.SCRIPTED_CHALLENGE,
        engine.BACK_TO_QUESTION,
        engine.CONTINUE_ON,
        engine.ANYTHING_ELSE,
        engine.KEEP_PROFESSIONAL,
        engine.REPEAT_QUESTION,
        engine.TAKE_YOUR_TIME,
        engine.SUPPORT,
        engine.STOPPED_GOODBYE,
        engine.SILENT_GOODBYE,
        *engine.FIXED_REPLIES.values(),
        *content.faq,
        *content.company.role_facts,
    ]


def prepare() -> None:
    """The first run takes a few minutes. Later runs find the files on disk."""
    log = logging.getLogger("uvicorn.error")
    started = time.perf_counter()
    try:
        turn._session()  # loaded now rather than during the first answer
        tts.load()
        _speak(fixed_texts())
    except Exception as error:  # the interview still works, only more slowly
        log.warning("Voice not prepared: %s", error)
        return
    log.info("voice ready in %.0f s", time.perf_counter() - started)
    try:
        vocabulary.prepare_company(get_llm())
    except Exception as error:
        log.warning("No company word list: %s", error)
    try:
        db = get_db()
        for added in jobs.added(db):
            job(added.name, jobs.facts(db, added.name)[len(get_content().faq) :])
    except Exception as error:
        log.warning("Voice not prepared for the added jobs: %s", error)
