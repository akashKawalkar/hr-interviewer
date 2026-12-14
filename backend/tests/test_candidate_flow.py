import pytest
from fastapi.testclient import TestClient
from pdf_helpers import blank_pdf, text_pdf

from app.content import get_consent
from app.config import Settings, get_settings
from app.db import DatabaseError, get_db
from app.llm import get_llm
from app.main import app

PASS = {"X-HR-Passcode": "letmein"}
PDF = text_pdf(["Python developer who built a retrieval chatbot with FastAPI."] * 5)
FORM = {
    "experience_years": 1.5,
    "current_ctc": 900000,
    "expected_ctc": 1200000,
    "notice_period_days": 30,
    "current_location": "Pune",
    "open_to_relocate": "yes",
}


class FakeDatabase:
    """Holds one candidate in memory."""

    def __init__(self):
        self.candidate = None
        self.interview = None
        self.fail_upload = False
        self.templates = {}  # what HR saved

    def get_template_settings(self, role):
        return self.templates

    def set_template_settings(self, role, data):
        self.templates = data

    def create_candidate(self, name, email, role):
        self.candidate = {"id": "c1", "name": name, "email": email, "role": role}
        self.candidate["form_submitted_at"] = None
        return self.candidate

    def upload_resume(self, candidate_id, pdf):
        if self.fail_upload:
            raise DatabaseError("storage is down")
        return f"{candidate_id}.pdf"

    def update_candidate(self, candidate_id, changes):
        self.candidate |= changes
        return self.candidate

    def delete_candidate(self, candidate_id):
        self.candidate = None

    def create_interview(self, candidate_id):
        self.interview = {"id": "i1", "candidate_id": candidate_id, "token": "tok"}
        self.interview |= {"status": "invited", "consented_at": None, "stated": {}}
        return self.interview

    def get_interview_by_token(self, token):
        return self.interview if self.interview and token == "tok" else None

    def get_candidate(self, candidate_id):
        return self.candidate

    def update_interview(self, interview_id, changes):
        self.interview |= changes
        return self.interview

    def list_candidates(self):
        return [self.candidate | {"interviews": self.interview}] if self.candidate else []


@pytest.fixture
def db():
    return FakeDatabase()


@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_llm] = lambda: None  # these tests never reach the AI
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, hr_passcode="letmein"
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


def upload(client, pdf=PDF, headers=PASS):
    return client.post(
        "/api/hr/candidates",
        headers=headers,
        data={"name": "Asha Rao", "email": "asha@example.com"},
        files={"resume": ("cv.pdf", pdf, "application/pdf")},
    )


@pytest.mark.parametrize("headers", [{}, {"X-HR-Passcode": "wrong"}])
def test_hr_endpoints_need_the_passcode(client, db, headers):
    assert client.get("/api/hr/candidates", headers=headers).status_code == 401
    assert upload(client, headers=headers).status_code == 401
    assert db.candidate is None


def test_upload_creates_a_candidate_with_a_link(client, db):
    response = upload(client)
    assert response.status_code == 201 and response.json() == {"token": "tok"}
    assert "retrieval chatbot" in db.candidate["resume_text"]
    assert client.get("/api/hr/candidates", headers=PASS).json()[0]["status"] == "invited"


def test_a_scanned_resume_saves_nothing(client, db):
    response = upload(client, pdf=blank_pdf())
    assert response.status_code == 422 and "Scanned" in response.json()["detail"]
    assert db.candidate is None


def test_a_storage_failure_leaves_no_half_made_candidate(client, db):
    db.fail_upload = True
    assert upload(client).status_code == 502
    assert db.candidate is None


def test_consent_then_form_once(client, db):
    upload(client)
    assert client.get("/api/interview/tok").json()["step"] == "consent"
    assert client.post("/api/interview/tok/form", json=FORM).status_code == 403

    stale = client.post("/api/interview/tok/consent", json={"version": "0"})
    assert stale.status_code == 409
    version = get_consent().version
    agreed = client.post("/api/interview/tok/consent", json={"version": version})
    assert agreed.json()["step"] == "form" and db.interview["consent_version"] == version

    sent = client.post("/api/interview/tok/form", json=FORM)
    assert sent.json()["step"] == "ready" and db.candidate["expected_ctc"] == 1200000
    assert client.post("/api/interview/tok/form", json=FORM).status_code == 409


@pytest.mark.parametrize(
    "change",
    [
        {"experience_years": 6.5},
        {"expected_ctc": 0},
        {"expected_ctc": 120_000_000_000},
        {"notice_period_days": -1},
        {"current_location": "  "},
        {"open_to_relocate": "maybe"},
    ],
)
def test_form_limits(client, change):
    upload(client)
    client.post("/api/interview/tok/consent", json={"version": "1"})
    assert client.post("/api/interview/tok/form", json=FORM | change).status_code == 422


def test_unknown_link(client):
    assert client.get("/api/interview/nope").status_code == 404
