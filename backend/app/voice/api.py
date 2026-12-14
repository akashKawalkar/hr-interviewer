"""Voice endpoints behind the candidate's link. All of them need the tab that started."""

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Response

from app.candidate import Db, Found, Key, state_of
from app.config import Settings, get_settings
from app.db import DatabaseError
from app.voice import audio, stt, tts, turn, vocabulary

MAX_AUDIO_BYTES = 10_000_000  # about five minutes at 16 kHz

# Fixed things the interviewer says. Each can be replaced by a recording (see tts.line_file).
LINES = {
    "got_it": "Got it.",
    "skip": "Sorry, I still couldn't catch that. Let's move on.",
    "repeat": "Sorry, I didn't catch that. Could you say it again?",
    "type_instead": "Sorry, I still couldn't catch that. Please type your answer instead.",
    "nudge": "It's okay if you're not sure. Take a moment, or we can move on.",
    "move_on": "No problem, let's move on.",
    "wrap_up": "Thank you, let's pause there.",
}

router = APIRouter(prefix="/api/interview/{token}/voice")

Wav = Annotated[bytes, Body(media_type="audio/wav", max_length=MAX_AUDIO_BYTES)]


def open_interview(found: Found, key: Key = "") -> dict:
    interview, candidate = found
    if state_of(interview, candidate, key=key).step != "interview":
        raise HTTPException(409, "This interview is not open in this tab.")
    return interview


Open = Annotated[dict, Depends(open_interview)]


def _samples(data: bytes):
    try:
        return audio.read_wav(data)
    except audio.AudioError as error:
        raise HTTPException(422, str(error)) from error


def _spoken(text: str) -> Response:
    try:
        return Response(tts.speak(text), media_type="audio/wav")
    except tts.VoiceUnavailable as error:
        logging.getLogger("uvicorn.error").warning("Voice: %s", error)
        raise HTTPException(503, "The voice is not available.") from error


@router.get("/speech/{index}")
def speech(index: int, found: Found, db: Db, key: Key = "", part: int = 0) -> Response:
    """Speaks one sentence of one of the interviewer's messages, by its place in the chat. The
    X-Parts header says how many there are. X-Words-Before and X-Words say which words of the
    message this sentence is, so the screen can show them as they are spoken. Also works for the
    goodbye, when the interview has just closed."""
    interview, _ = found
    if not key or key != interview.get("session_key"):
        raise HTTPException(409, "This interview is not open in this tab.")
    messages = db.list_messages(interview["id"])
    if not 0 <= index < len(messages) or messages[index]["sender"] != "agent":
        raise HTTPException(404, "There is nothing to say.")
    sentences = tts.parts(messages[index]["content"])
    if not 0 <= part < len(sentences):
        raise HTTPException(404, "There is nothing to say.")
    response = _spoken(sentences[part])
    response.headers["X-Parts"] = str(len(sentences))
    response.headers["X-Words-Before"] = str(sum(len(s.split()) for s in sentences[:part]))
    response.headers["X-Words"] = str(len(sentences[part].split()))
    return response


@router.get("/lines/{name}")
def line(name: str, interview: Open) -> Response:
    if name not in LINES:
        raise HTTPException(404, "There is no such line.")
    return _spoken(LINES[name])


@router.post("/turn")
def finished(recording: Wav, interview: Open) -> dict:
    """How finished the answer sounds, from 0 to 1. Null means judge by silence alone."""
    samples = _samples(recording)
    try:
        return {"probability": turn.finished_probability(samples)}
    except Exception as error:
        logging.getLogger("uvicorn.error").warning("Smart Turn failed: %s", error)
        return {"probability": None}


class Heard(stt.Transcript):
    recording: str | None  # where the audio is kept


@router.post("/transcribe")
def transcribe(
    recording: Wav,
    interview: Open,
    found: Found,
    db: Db,
    settings: Annotated[Settings, Depends(get_settings)],
) -> Heard:
    _samples(recording)
    path = None
    # Saved while it is being transcribed, so the candidate waits for only one of the two.
    with ThreadPoolExecutor(max_workers=1) as pool:
        upload = pool.submit(db.upload_recording, interview["id"], recording)
        try:
            hint = vocabulary.hint(interview["stated"].get("vocabulary", []), found[1]["role"])
            heard = stt.transcribe(settings.value("GROQ_API_KEY"), recording, hint=hint)
        except stt.TranscriptionError as error:
            logging.getLogger("uvicorn.error").warning("Transcription failed: %s", error)
            raise HTTPException(502, "Could not turn your speech into text.") from error
        try:
            path = upload.result()
        except DatabaseError as error:  # the interview matters more than the recording
            logging.getLogger("uvicorn.error").error("Recording not kept: %s", error)
    return Heard(**heard.model_dump(), recording=path)
