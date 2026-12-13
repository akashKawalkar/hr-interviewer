import pytest
from test_scorecard import CANDIDATE, HR, CardDatabase, ScoringAI, finish
from test_interview import Chat

from app.config import Settings, get_settings
from app.main import app

URL = f"/api/hr/candidates/{CANDIDATE}"


class NotesDatabase(CardDatabase):
    def get_candidate(self, candidate_id):
        if candidate_id not in (CANDIDATE, "c1"):  # "c1" is what the chat uses
            return None
        form = dict.fromkeys(
            ("current_ctc", "expected_ctc", "notice_period_days", "current_location", "open_to_relocate")
        )
        return form | self.candidate | {"resume_path": "c1.pdf"}

    def get_scorecard(self, interview_id):
        return {"data": self.card} if self.card else None

    def download_resume(self, path):
        return b"%PDF-1.4"


@pytest.fixture
def chat():
    chat = Chat(NotesDatabase(), ScoringAI())
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, hr_passcode="letmein")
    yield chat
    app.dependency_overrides.clear()


def test_notes_need_the_passcode(chat):
    assert chat.client.get(URL).status_code == 401
    assert chat.client.get(f"{URL}/resume").status_code == 401


def test_notes_bring_everything_together(chat):
    finish(chat)
    notes = chat.client.get(URL, headers=HR).json()
    assert notes["scorecard"]["recommendation"] == "proceed"
    assert notes["can_score"]  # HR may score again until a decision is recorded
    chat.db.interview["final_decision"] = "hold"
    assert not chat.client.get(URL, headers=HR).json()["can_score"]
    assert notes["stated"]["expected_ctc"] == 1200000
    assert len(notes["verify_answers"]) == 2  # joining date and location
    assert len(notes["messages"]) == len(chat.db.messages)
    assert "session_key" not in str(notes)
    assert chat.client.get(f"{URL}/resume", headers=HR).content == b"%PDF-1.4"
    assert chat.client.get("/api/hr/candidates/" + "0" * 32, headers=HR).status_code == 404
