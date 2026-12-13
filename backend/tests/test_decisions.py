from datetime import timedelta

import pytest
from test_hr_notes import URL, NotesDatabase
from test_interview import Chat
from test_scorecard import HR, ScoringAI, finish

from app import decisions
from app.config import Settings, get_settings
from app.main import app


class DecisionDatabase(NotesDatabase):
    def add_flag(self, iid, type, evidence, message_id=None):
        super().add_flag(iid, type, evidence, message_id)
        self.flags[-1] |= {"id": len(self.flags), "status": "open"}

    def update_flag(self, flag_id, changes):
        self.flags[flag_id - 1] |= changes

    def update_interview(self, interview_id, changes):
        self.interview |= changes
        return self.interview


@pytest.fixture
def chat():
    chat = Chat(DecisionDatabase(), ScoringAI())
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, hr_passcode="letmein")
    yield chat
    app.dependency_overrides.clear()


def decide(chat, decision, **extra):
    body = {"decision": decision, "by": "Meera", "note": "Good answers."} | extra
    return chat.client.post(f"{URL}/decision", json=body, headers=HR)


def review(chat, flag_id, status):
    body = {"status": status, "by": "Meera", "note": "Checked."}
    return chat.client.post(f"{URL}/flags/{flag_id}", json=body, headers=HR)


@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_an_open_flag_blocks_proceed_until_reviewed(chat, status):
    finish(chat)
    chat.db.add_flag("i1", "salary_out_of_band", "too high")
    assert decide(chat, "proceed").status_code == 409
    assert chat.db.interview.get("final_decision") is None
    assert review(chat, 1, status).status_code == 200
    assert chat.db.flags[0]["decided_by"] == "Meera" and chat.db.flags[0]["decided_at"]
    assert decide(chat, "proceed").status_code == 200
    assert chat.db.interview["final_decision"] == "proceed" and chat.db.interview["decided_at"]


def test_an_open_flag_does_not_block_hold_or_reject(chat):
    finish(chat)
    chat.db.add_flag("i1", "evasive", "dodged")
    assert decide(chat, "hold").status_code == 200
    assert decide(chat, "reject").status_code == 200


def test_decisions_need_a_name_a_reason_and_the_passcode(chat):
    finish(chat)
    assert decide(chat, "hold", by="  ").status_code == 422
    assert decide(chat, "hold", note="").status_code == 422
    assert chat.client.post(f"{URL}/decision", json={}).status_code == 401
    assert review(chat, 99, "approved").status_code == 404


def test_no_decision_while_the_interview_is_running(chat):
    chat.start()
    chat.say()
    assert decide(chat, "reject").status_code == 409
    for message in chat.db.messages:
        message["created_at"] = (chat.db.started - timedelta(minutes=31)).isoformat()
    assert decide(chat, "reject").status_code == 200  # abandoned


def test_salary_rows_compare_both_figures_with_the_band():
    candidate = {
        "id": "c1",
        "name": "Asha",
        "role": "AI Engineer",
        "experience_years": 1.5,
        "expected_ctc": 1_200_000,
        "form_submitted_at": "now",
        "interviews": {"stated": {"expected_ctc": 9_000_000}, "flags": []},
    }
    band = {"role": "AI Engineer", "level": "0-2", "min_ctc": 800_000, "max_ctc": 1_400_000}
    (row,) = decisions.salary_rows([candidate], [band])
    assert row["form_position"] == "within" and row["interview_position"] == "above"
    (row,) = decisions.salary_rows([candidate], [])
    assert row["interview_position"] is None and row["min_ctc"] is None


def test_ats_export_needs_a_decision_and_leaves_out_the_transcript(chat):
    finish(chat)
    assert chat.client.get(f"{URL}/ats", headers=HR).status_code == 409
    decide(chat, "hold")
    response = chat.client.get(f"{URL}/ats", headers=HR)
    data = response.json()
    assert data["mock"] and data["decision"]["final_decision"] == "hold"
    assert data["scores"]["communication"] == 4
    assert "I built the search part myself." not in response.text
    assert chat.client.get(f"{URL}/ats").status_code == 401
