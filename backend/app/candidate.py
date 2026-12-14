"""Endpoints behind the candidate's private link: consent, form, then the interview."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app import engine, jobs, photo, review, scorecard
from app.content import Consent, get_consent, get_content
from app.db import Database, get_db
from app.llm import LLM, get_llm
from app.voice import vocabulary

router = APIRouter(prefix="/api/interview/{token}")

Db = Annotated[Database, Depends(get_db)]
Ai = Annotated[LLM, Depends(get_llm)]
# Kept in the browser tab: a refresh sends it again, a new tab does not have it.
Key = Annotated[str, Header(alias="X-Session-Key")]
MAX_CTC = 100_000_000  # catches rupees typed where lakhs were asked for


def find(token: str, db: Db) -> tuple[dict, dict]:
    interview = db.get_interview_by_token(token)
    if not interview:
        raise HTTPException(404, "This interview link is not valid.")
    return interview, db.get_candidate(interview["candidate_id"])


Found = Annotated[tuple[dict, dict], Depends(find)]


class ChatMessage(BaseModel):
    """Only what the candidate may see."""

    sender: Literal["agent", "candidate"]
    content: str
    client_msg_id: str | None


class State(BaseModel):
    step: Literal["consent", "form", "ready", "interview", "elsewhere", "closed"]
    name: str
    company: str
    role: str
    consent: Consent
    messages: list[ChatMessage] = []
    input: Literal["text", "salary"] | None = None  # what the chat should ask for
    think_seconds: int = 15  # how much thought the current question deserves
    answer_time: str = ""  # a guide to the length of the answer; empty on follow-ups
    allow_typing: bool = False  # HR's switch, for a candidate who cannot use a microphone
    closing: bool = False  # the last question: silence simply ends the interview
    no_rush: bool = False  # just offered to stop: do not nudge
    review: bool = False  # the interview is over and misheard words can still be corrected
    photo_required: bool = False  # HR's switch
    photo_taken: bool = False


def _answer_time(interview: dict, candidate: dict, messages: list[dict]) -> str:
    """The guide for a main question, as asked. A follow-up or an aside has none."""
    last = next((m for m in reversed(messages) if m["sender"] == "agent"), None)
    if not last:
        return ""
    return next(
        (
            q.answer_time
            for q in engine.questions_for(candidate, interview["stated"])
            if q.id == last.get("question_id") and q.text in last["content"]
        ),
        "",
    )


def state_of(
    interview: dict, candidate: dict, messages: list[dict] | None = None, key: str = ""
) -> State:
    same_tab = bool(key) and key == interview.get("session_key")
    if interview["status"] == "in_progress":
        step = "interview" if same_tab else "elsewhere"
    elif interview["status"] != "invited":
        step = "closed"
    elif not interview["consented_at"]:
        step = "consent"
    elif not candidate["form_submitted_at"]:
        step = "form"
    else:
        step = "ready"
    company = get_content().company
    consent = get_consent()
    photo_required = bool(interview.get("photo_check"))
    if photo_required:
        consent = consent.model_copy(update={"points": [*consent.points, consent.photo_point]})
    state = State(
        step=step,
        name=candidate["name"],
        company=company.name,
        role=candidate["role"],
        consent=consent,
        photo_required=photo_required,
        photo_taken=bool(interview.get("environment_check")),
        allow_typing=bool(interview.get("allow_typing")),
    )
    if same_tab and messages:
        state.messages = [ChatMessage(**m) for m in messages]
        if step == "interview":
            state.input = "salary" if interview["stage"] == "salary" else "text"
            state.think_seconds = interview["stated"].get("think_seconds", 15)
            state.closing = interview["stage"] == "close"
            state.no_rush = bool(interview["stated"].get("awaiting_choice"))
            state.answer_time = _answer_time(interview, candidate, messages)
    state.review = same_tab and step == "closed" and review.pending(interview["stated"])
    return state


def catch_up(
    db: Database,
    llm: LLM,
    interview: dict,
    candidate: dict,
    key: str,
    background: BackgroundTasks,
) -> State:
    """Says whatever the interviewer still owes, then returns the chat."""
    messages = []
    if key and key == interview.get("session_key"):
        messages = db.list_messages(interview["id"])
        owed = interview["status"] == "in_progress" and (
            not messages or messages[-1]["sender"] == "candidate"
        )
        if owed:
            if messages:
                engine.answer(db, llm, interview, candidate, messages)
            else:
                engine.greet(db, llm, interview, candidate)
            interview = db.get_interview(interview["id"])
            messages = db.list_messages(interview["id"])
            if interview["status"] in ("completed", "abandoned"):  # it has just ended
                # A completed one is scored after the candidate has checked the words.
                if interview["status"] == "completed" and review.offer(
                    db, llm, interview, messages
                ):
                    interview = db.get_interview(interview["id"])
                else:
                    background.add_task(scorecard.create_in_background, db, llm, interview["id"])
    return state_of(interview, candidate, messages, key)


@router.get("")
def read_state(
    found: Found, db: Db, llm: Ai, background: BackgroundTasks, key: Key = ""
) -> State:
    return catch_up(db, llm, *found, key, background)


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
def submit_form(
    form: CandidateForm, found: Found, db: Db, llm: Ai, background: BackgroundTasks
) -> State:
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
    resume = candidate.get("resume_text") or ""
    if "vocabulary" not in interview["stated"]:  # normally made when HR added the resume
        role = candidate["role"]
        background.add_task(
            vocabulary.prepare, db, llm, interview["id"], resume, role, jobs.work(db, role)
        )
    return state_of(interview, candidate)


class Start(BaseModel):
    session_key: str = Field(min_length=16, max_length=100)


@router.post("/start")
def start(body: Start, found: Found, db: Db, llm: Ai, background: BackgroundTasks) -> State:
    interview, candidate = found
    state = state_of(interview, candidate, key=body.session_key)
    step = state.step
    if step == "ready":
        if state.photo_required and not state.photo_taken:
            raise HTTPException(409, "Please take your photo first, or contact HR.")
        interview = db.update_interview(
            interview["id"], {"status": "in_progress", "session_key": body.session_key}
        )
    elif step != "interview":
        raise HTTPException(409, "This interview cannot be started.")
    return catch_up(db, llm, interview, candidate, body.session_key, background)


Jpeg = Annotated[bytes, Body(media_type="image/jpeg", max_length=photo.MAX_BYTES)]


class PhotoReply(BaseModel):
    """What the candidate is told. HR's note stays on the server."""

    tips: list[str]
    retakes_left: int


@router.post("/photo")
def take_photo(image: Jpeg, found: Found, db: Db, llm: Ai) -> PhotoReply:
    interview, candidate = found
    state = state_of(interview, candidate)
    if state.step != "ready" or not state.photo_required:
        raise HTTPException(409, "A photo is not needed now.")
    if not image.startswith(b"\xff\xd8\xff"):
        raise HTTPException(422, "That is not a photo.")
    attempts = (interview.get("environment_check") or {}).get("attempts", 0)
    if attempts >= photo.MAX_ATTEMPTS:
        raise HTTPException(429, "No more retakes. You can start the interview.")
    db.upload_photo(interview["id"], image)
    result = photo.check(llm, image)
    record = result | {"attempts": attempts + 1, "taken_at": datetime.now(UTC).isoformat()}
    db.update_interview(interview["id"], {"environment_check": record})
    return PhotoReply(tips=photo.tips(result), retakes_left=photo.MAX_ATTEMPTS - attempts - 1)


class Salary(BaseModel):
    """Annual INR."""

    current_ctc: int = Field(ge=0, le=MAX_CTC)
    expected_ctc: int = Field(gt=0, le=MAX_CTC)


class Spoken(BaseModel):
    """How a voice answer arrived."""

    recordings: list[str] = Field(default_factory=list, max_length=20)
    speech_ms: int | None = Field(default=None, ge=0)
    transcribe_ms: int | None = Field(default=None, ge=0)
    talk_ms: int | None = Field(default=None, ge=0)  # time spent speaking, pauses left out
    pauses_ms: list[int] = Field(default_factory=list, max_length=100)  # silences between


class Answer(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    client_msg_id: str = Field(min_length=1, max_length=100)
    text: str = Field(default="", max_length=4000)
    salary: Salary | None = None
    voice: Spoken | None = None
    unclear_audio: bool = False  # twice not understood and not typed: move on, no score
    no_answer: bool = False  # stayed silent after being nudged: move on, no score
    first_key_ms: int | None = Field(default=None, ge=0)
    response_ms: int | None = Field(default=None, ge=0)


@router.post("/messages")
def send_message(
    body: Answer,
    found: Found,
    db: Db,
    llm: Ai,
    background: BackgroundTasks,
    key: Key = "",
) -> State:
    interview, candidate = found
    step = state_of(interview, candidate, key=key).step
    if step == "closed":  # a resend after the last reply was lost
        return catch_up(db, llm, interview, candidate, key, background)
    if step != "interview":
        raise HTTPException(409, "This interview is not open in this tab.")

    messages = db.list_messages(interview["id"])
    if not messages or messages[-1]["sender"] == "candidate":
        # An earlier message still needs its reply. Give that first; the page keeps this draft.
        return catch_up(db, llm, interview, candidate, key, background)
    if any(m["client_msg_id"] == body.client_msg_id for m in messages):
        return state_of(interview, candidate, messages, key)

    if interview["stage"] == "salary":
        if not body.salary:
            raise HTTPException(422, "Enter your salary figures in the boxes.")
        figures = body.salary
        content = (
            f"Current salary: INR {figures.current_ctc:,} per year. "
            f"Expected salary: INR {figures.expected_ctc:,} per year."
        )
        stated = interview["stated"] | figures.model_dump()
        interview = db.update_interview(interview["id"], {"stated": stated})
    elif body.unclear_audio:
        content = engine.UNCLEAR_AUDIO
    elif body.no_answer:
        content = engine.NO_ANSWER
    elif body.text:
        if not body.voice and not interview.get("allow_typing"):
            raise HTTPException(403, "Please answer aloud. Contact HR if you cannot.")
        content = body.text
    else:
        raise HTTPException(422, "The answer is empty.")

    metrics = {
        "first_key_ms": body.first_key_ms,
        "response_ms": body.response_ms,
        "think_seconds": interview["stated"].get("think_seconds"),
    }
    if body.voice:
        ours = f'{interview["id"]}/'  # only this interview's own recordings
        metrics["voice"] = body.voice.model_dump() | {
            "recordings": [r for r in body.voice.recordings if r.startswith(ours)]
        }
    if body.unclear_audio:
        metrics["unclear_audio"] = True
    db.add_candidate_message(
        interview["id"],
        content,
        body.client_msg_id,
        input_mode="voice" if body.voice or body.unclear_audio or body.no_answer else "text",
        metrics=metrics,
    )
    return catch_up(db, llm, interview, candidate, key, background)


def _reviewing(found: Found, key: Key = "") -> dict:
    interview, _ = found
    if not key or key != interview.get("session_key") or not review.pending(interview["stated"]):
        raise HTTPException(409, "The time to correct your answers is over.")
    return interview


Reviewing = Annotated[dict, Depends(_reviewing)]


class SpokenAnswerText(BaseModel):
    id: int
    question: str
    text: str


class ReviewSheet(BaseModel):
    seconds_left: int
    answers: list[SpokenAnswerText]


@router.post("/review/open")
def open_review(interview: Reviewing, db: Db) -> ReviewSheet:
    spoken = review.answers(interview["stated"], db.list_messages(interview["id"]))
    return ReviewSheet(seconds_left=review.open_review(db, interview), answers=spoken)


class Changes(BaseModel):
    changes: list[review.Change] = Field(default_factory=list, max_length=review.MAX_CHANGES)


@router.post("/review")
def send_review(
    body: Changes, interview: Reviewing, db: Db, llm: Ai, background: BackgroundTasks
) -> dict:
    spoken = review.answers(interview["stated"], db.list_messages(interview["id"]))
    if wrong := review.problem(body.changes, spoken):
        raise HTTPException(422, wrong)
    # Marked first, so that it cannot be sent twice.
    stated = interview["stated"]
    stated = stated | {"review": stated["review"] | {"done": True}}
    db.update_interview(interview["id"], {"stated": stated})
    background.add_task(review.finish, db, llm, interview["id"], body.changes)
    return {"saved": True}
