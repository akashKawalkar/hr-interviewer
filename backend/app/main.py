import logging
import threading
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import candidate, hr
from app.config import Settings, get_settings
from app.db import DatabaseError
from app.voice import api as voice_api
from app.voice.prepare import prepare


@asynccontextmanager
async def lifespan(app: FastAPI):
    if get_settings().voice_enabled:
        threading.Thread(target=prepare, daemon=True).start()
    yield


app = FastAPI(title="HR Interviewer Agent", lifespan=lifespan)
app.include_router(hr.router)
app.include_router(candidate.router)
app.include_router(voice_api.router)


@app.exception_handler(DatabaseError)
def database_error(request: Request, error: DatabaseError) -> JSONResponse:
    """The details go to the server log only."""
    logging.getLogger("uvicorn.error").error("Database: %s", error)
    return JSONResponse({"detail": "The database is not available. Please try again."}, 502)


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
