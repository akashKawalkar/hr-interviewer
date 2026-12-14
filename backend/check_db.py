"""Round-trip test against your real Supabase project. Creates test rows, then removes them.

Run from the backend folder, after running schema.sql: .venv\\Scripts\\python check_db.py
"""

import sys

from app.db import DatabaseError, get_db

PDF = b"%PDF-1.4\n% test file\n%%EOF\n"


def expect(condition: bool, label: str) -> None:
    if not condition:
        raise AssertionError(label)
    print(f"OK  {label}")


def main() -> int:
    db = get_db()
    candidate_id = None
    path = None
    try:
        expect(len(db.list_bands()) >= 4, "salary bands are seeded")
        db.list_jobs()
        print("OK  jobs table exists")

        candidate = db.create_candidate("Test Candidate", "test@example.com", "AI Engineer")
        candidate_id = candidate["id"]
        path = db.upload_resume(candidate_id, PDF)
        expect(db.download_resume(path) == PDF, "resume PDF uploads and downloads")

        interview = db.create_interview(candidate_id)
        iid = interview["id"]
        expect(db.get_interview_by_token(interview["token"])["id"] == iid, "interview link works")
        consent = {"consented_at": "2026-12-13T00:00:00+00:00", "consent_version": "1"}
        extra = {"session_key": "test-key", "environment_check": {"ok": True}}
        saved = db.update_interview(iid, consent | extra)
        expect(saved["consent_version"] == "1", "consent and session columns exist")
        db.update_interview(iid, {"status": "in_progress"})

        turn = dict(content="Hello", question_id="f_intro", source="llm", stage="verify")
        first = db.save_agent_turn(iid, reply_to=None, **turn)
        again = db.save_agent_turn(iid, reply_to=None, **turn)
        expect(first["id"] == again["id"], "greeting is saved only once")

        sent = db.add_candidate_message(iid, "Hi there", "msg-1", metrics={"response_ms": 1200})
        expect(sent["metrics"] == {"response_ms": 1200}, "message timing is saved")
        resent = db.add_candidate_message(iid, "Hi there", "msg-1")
        expect(sent["id"] == resent["id"], "double send is saved only once")

        reply = dict(content="Next", question_id="f_motivation", source="script", stage="assess")
        a = db.save_agent_turn(iid, reply_to=sent["id"], **reply)
        b = db.save_agent_turn(iid, reply_to=sent["id"], **reply)
        expect(a["id"] == b["id"], "one reply per candidate message")
        expect(db.get_interview(iid)["stage"] == "assess", "reply and stage are saved together")
        expect([m["seq"] for m in db.list_messages(iid)] == [1, 2, 3], "transcript is in order")

        db.add_flag(iid, "evasive", "Hi there", sent["id"])
        db.save_scorecard(iid, {"scores": []}, "hold")
        rows = [c for c in db.list_candidates() if c["id"] == candidate_id]
        expect(bool(rows) and bool(rows[0]["interviews"]), "dashboard query returns the interview")
        print("\nDatabase is ready.")
        return 0
    except (DatabaseError, AssertionError) as error:
        print(f"FAILED  {error}")
        return 1
    finally:
        try:
            if path:
                db.delete_resume(path)
            if candidate_id:
                db.delete_candidate(candidate_id)
        except DatabaseError as error:
            print(f"Could not remove test data: {error}")


if __name__ == "__main__":
    sys.exit(main())
