"""Speech to text with Groq's Whisper, and the checks for audio it could not understand."""

import logging
import re
import time

import httpx
from pydantic import BaseModel

URL = "https://api.groq.com/openai/v1/audio/transcriptions"
MODEL = "whisper-large-v3-turbo"

# A segment beyond these is not to be trusted. Starting values, to tune by testing.
MAX_NO_SPEECH = 0.6
MIN_LOGPROB = -1.0
MAX_COMPRESSION = 2.4  # higher means the same words over and over
# What Whisper tends to invent over noise or silence.
INVENTED = {"thank you", "thanks for watching", "thank you for watching", "you", "bye"}


class TranscriptionError(RuntimeError):
    pass


class Transcript(BaseModel):
    text: str
    unclear: bool


def judge(reply: dict) -> Transcript:
    """Turns Whisper's verbose_json into the text, or marks it unclear."""
    text = " ".join(str(reply.get("text", "")).split())
    segments = reply.get("segments") or []
    bad = [
        s
        for s in segments
        if (s.get("no_speech_prob", 0) > MAX_NO_SPEECH and s.get("avg_logprob", 0) < -0.5)
        or s.get("avg_logprob", 0) < MIN_LOGPROB
        or s.get("compression_ratio", 1) > MAX_COMPRESSION
    ]
    plain = " ".join(re.findall(r"[a-z']+", text.lower()))
    unclear = (
        not re.search(r"\w", text)
        or plain in INVENTED
        or bool(segments) and len(bad) * 2 > len(segments)
    )
    return Transcript(text=text, unclear=unclear)


def transcribe(
    api_key: str, wav: bytes, client: httpx.Client | None = None, hint: str = ""
) -> Transcript:
    started = time.perf_counter()
    send = client.post if client else httpx.post
    try:
        response = send(
            URL,
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": ("answer.wav", wav, "audio/wav")},
            data={
                "model": MODEL,
                "language": "en",
                "temperature": "0",
                "response_format": "verbose_json",
            }
            | ({"prompt": hint} if hint else {}),
            timeout=30,
        )
    except httpx.HTTPError as error:
        raise TranscriptionError(f"cannot reach Groq ({type(error).__name__})") from error
    if response.is_error:
        raise TranscriptionError(f"Groq: HTTP {response.status_code} {response.text[:200]}")
    logging.getLogger("uvicorn.error").info(
        "transcription: %.1f s", time.perf_counter() - started
    )
    return judge(response.json())
