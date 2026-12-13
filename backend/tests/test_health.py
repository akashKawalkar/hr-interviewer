import pytest
from fastapi.testclient import TestClient

from app.config import REQUIRED, Settings, get_settings
from app.main import app

ALL_KEYS = {name: f"value-{name}" for name in (*REQUIRED, "GROQ_API_KEY")}


@pytest.fixture
def health(monkeypatch):
    def call(**env: str):
        for name in ALL_KEYS:
            monkeypatch.setenv(name, env.get(name, ""))
        app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
        return TestClient(app).get("/api/health")

    yield call
    app.dependency_overrides.clear()


def test_missing_keys_are_named_without_crashing(health):
    body = health().json()
    assert body["status"] == "setup_needed"
    assert body["missing_keys"] == list(REQUIRED)


def test_blank_spaces_count_as_missing(health):
    body = health(**{**ALL_KEYS, "HR_PASSCODE": "   "}).json()
    assert body["missing_keys"] == ["HR_PASSCODE"]


def test_groq_is_optional(health):
    body = health(**{**ALL_KEYS, "GROQ_API_KEY": ""}).json()
    assert body == {"status": "ok", "missing_keys": [], "voice_enabled": False}


def test_key_values_are_never_returned(health):
    response = health(**ALL_KEYS)
    assert response.json()["status"] == "ok"
    assert "value-" not in response.text
