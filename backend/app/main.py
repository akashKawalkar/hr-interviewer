from typing import Annotated

from fastapi import Depends, FastAPI
from pydantic import BaseModel

from app.config import Settings, get_settings

app = FastAPI(title="HR Interviewer Agent")


class Health(BaseModel):
    status: str
    missing_keys: list[str]
    voice_enabled: bool


@app.get("/api/health")
def health(settings: Annotated[Settings, Depends(get_settings)]) -> Health:
    """Reports the names of missing keys, never their values."""
    missing = settings.missing_keys()
    return Health(
        status="setup_needed" if missing else "ok",
        missing_keys=missing,
        voice_enabled=settings.voice_enabled,
    )
