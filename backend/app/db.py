"""The only module that talks to Supabase. It uses Supabase's HTTP API with the secret key."""

import secrets
from functools import lru_cache
from typing import Any

import httpx

from app.config import get_settings

RESUME_BUCKET = "resumes"
RECORDING_BUCKET = "recordings"
PHOTO_BUCKET = "photos"


class DatabaseError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status  # Supabase's HTTP status, if it answered


class Database:
    def __init__(self, url: str, key: str, client: httpx.Client | None = None):
        self._http = client or httpx.Client(
            base_url=url, headers={"apikey": key}, timeout=20
        )

    def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            raise DatabaseError(f"cannot reach Supabase ({type(error).__name__})") from error
        if response.is_error:
            raise DatabaseError(
                f"{method} {path}: HTTP {response.status_code} {response.text[:300]}",
                response.status_code,
            )
        return response

    def _select(self, table: str, **filters: str) -> list[dict]:
        return self._send("GET", f"/rest/v1/{table}", params=filters).json()

    def _one(self, table: str, **filters: str) -> dict | None:
        rows = self._select(table, **filters, limit="1")
        return rows[0] if rows else None

    def _insert(self, table: str, row: dict, upsert: bool = False) -> dict:
        prefer = "return=representation"
        if upsert:
            prefer += ",resolution=merge-duplicates"
        return self._send(
            "POST", f"/rest/v1/{table}", json=row, headers={"Prefer": prefer}
        ).json()[0]

    def _update(self, table: str, row_id: str | int, changes: dict) -> dict:
        rows = self._send(
            "PATCH",
            f"/rest/v1/{table}",
            params={"id": f"eq.{row_id}"},
            json=changes,
            headers={"Prefer": "return=representation"},
        ).json()
        if not rows:
            raise DatabaseError(f"{table} {row_id} not found")
        return rows[0]

    # Candidates and resumes
    def create_candidate(self, name: str, email: str, role: str) -> dict:
        return self._insert("candidates", {"name": name, "email": email, "role": role})

    def get_candidate(self, candidate_id: str) -> dict | None:
        return self._one("candidates", id=f"eq.{candidate_id}")

    def update_candidate(self, candidate_id: str, changes: dict) -> dict:
        return self._update("candidates", candidate_id, changes)

    def list_candidates(self) -> list[dict]:
        """Every candidate with their interview, flags and recommendation, for the dashboard."""
        return self._select(
            "candidates",
            select="*,interviews(*,flags(*),scorecards(recommendation,data))",
            order="created_at.desc",
        )

    def delete_candidate(self, candidate_id: str) -> None:
        self._send("DELETE", "/rest/v1/candidates", params={"id": f"eq.{candidate_id}"})

    def delete_files(self, candidate_id: str, interview_id: str | None) -> None:
        """Removes what is kept in storage, which deleting the rows leaves behind."""
        self._remove(RESUME_BUCKET, [f"{candidate_id}.pdf"])
        if not interview_id:
            return
        self._remove(PHOTO_BUCKET, [f"{interview_id}.jpg"])
        # Listed rather than read from the messages: a recording can be saved without one.
        while True:
            found = self._send(
                "POST",
                f"/storage/v1/object/list/{RECORDING_BUCKET}",
                json={"prefix": interview_id, "limit": 1000},
            ).json()
            if not found:
                return
            self._remove(RECORDING_BUCKET, [f"{interview_id}/{f['name']}" for f in found])

    def _remove(self, bucket: str, paths: list[str]) -> None:
        """A path that does not exist is not an error."""
        self._send("DELETE", f"/storage/v1/object/{bucket}", json={"prefixes": paths})

    def upload_resume(self, candidate_id: str, pdf: bytes) -> str:
        path = f"{candidate_id}.pdf"
        self._send(
            "POST",
            f"/storage/v1/object/{RESUME_BUCKET}/{path}",
            content=pdf,
            headers={"Content-Type": "application/pdf", "x-upsert": "true"},
        )
        return path

    def download_resume(self, path: str) -> bytes:
        return self._send("GET", f"/storage/v1/object/{RESUME_BUCKET}/{path}").content

    def delete_resume(self, path: str) -> None:
        self._send("DELETE", f"/storage/v1/object/{RESUME_BUCKET}/{path}")

    def upload_recording(self, interview_id: str, wav: bytes) -> str:
        path = f"{interview_id}/{secrets.token_hex(8)}.wav"
        self._send(
            "POST",
            f"/storage/v1/object/{RECORDING_BUCKET}/{path}",
            content=wav,
            headers={"Content-Type": "audio/wav"},
        )
        return path

    def upload_photo(self, interview_id: str, jpeg: bytes) -> None:
        """One photo per interview; a retake replaces it."""
        self._send(
            "POST",
            f"/storage/v1/object/{PHOTO_BUCKET}/{interview_id}.jpg",
            content=jpeg,
            headers={"Content-Type": "image/jpeg", "x-upsert": "true"},
        )

    def download_photo(self, interview_id: str) -> bytes:
        return self._send("GET", f"/storage/v1/object/{PHOTO_BUCKET}/{interview_id}.jpg").content

    def download_recording(self, path: str) -> bytes:
        return self._send("GET", f"/storage/v1/object/{RECORDING_BUCKET}/{path}").content

    # Interviews and messages
    def create_interview(self, candidate_id: str) -> dict:
        """The token is the candidate's private link, so it must be unguessable."""
        return self._insert(
            "interviews", {"candidate_id": candidate_id, "token": secrets.token_urlsafe(24)}
        )

    def get_interview(self, interview_id: str) -> dict | None:
        return self._one("interviews", id=f"eq.{interview_id}")

    def get_interview_for_candidate(self, candidate_id: str) -> dict | None:
        return self._one("interviews", candidate_id=f"eq.{candidate_id}")

    def get_interview_by_token(self, token: str) -> dict | None:
        return self._one("interviews", token=f"eq.{token}")

    def update_interview(self, interview_id: str, changes: dict) -> dict:
        return self._update("interviews", interview_id, changes)

    def list_messages(self, interview_id: str) -> list[dict]:
        return self._select("messages", interview_id=f"eq.{interview_id}", order="seq")

    def add_candidate_message(
        self,
        interview_id: str,
        content: str,
        client_msg_id: str,
        input_mode: str = "text",
        metrics: dict | None = None,
    ) -> dict:
        return self._send(
            "POST",
            "/rest/v1/rpc/add_candidate_message",
            json={
                "p_interview": interview_id,
                "p_content": content,
                "p_client_msg_id": client_msg_id,
                "p_input_mode": input_mode,
                "p_metrics": metrics,
            },
        ).json()

    def save_agent_turn(
        self,
        interview_id: str,
        *,
        reply_to: int | None,
        content: str,
        question_id: str | None,
        source: str,
        stage: str,
        status: str = "in_progress",
    ) -> dict:
        return self._send(
            "POST",
            "/rest/v1/rpc/save_agent_turn",
            json={
                "p_interview": interview_id,
                "p_reply_to": reply_to,
                "p_content": content,
                "p_question_id": question_id,
                "p_source": source,
                "p_stage": stage,
                "p_status": status,
            },
        ).json()

    def update_message(self, message_id: int, changes: dict) -> dict:
        return self._update("messages", message_id, changes)

    # HR's interview templates and the default one, per role
    def get_template_settings(self, role: str) -> dict:
        row = self._one("template_settings", role=f"eq.{role}")
        return row["data"] if row else {}

    def set_template_settings(self, role: str, data: dict) -> None:
        self._insert("template_settings", {"role": role, "data": data}, upsert=True)

    # Jobs HR added
    def list_jobs(self) -> list[dict]:
        return self._select("jobs", order="created_at")

    def save_job(self, name: str, about: str | None, bands: dict, new: bool) -> None:
        """One step in the database. A taken name is HTTP 409, a missing job 404. A job with no
        description (None) keeps no row: the built-in one."""
        self._send(
            "POST",
            "/rest/v1/rpc/save_job",
            json={"p_name": name, "p_about": about, "p_bands": bands, "p_new": new},
        )

    # Salary bands, scorecards, flags
    def get_band(self, role: str, level: str) -> dict | None:
        return self._one("salary_bands", role=f"eq.{role}", level=f"eq.{level}")

    def list_bands(self) -> list[dict]:
        return self._select("salary_bands", order="role,min_ctc")

    def save_scorecard(self, interview_id: str, data: dict, recommendation: str) -> dict:
        return self._insert(
            "scorecards",
            {"interview_id": interview_id, "data": data, "recommendation": recommendation},
            upsert=True,
        )

    def get_scorecard(self, interview_id: str) -> dict | None:
        return self._one("scorecards", interview_id=f"eq.{interview_id}")

    def add_flag(
        self, interview_id: str, type: str, evidence: str, message_id: int | None = None
    ) -> dict:
        return self._insert(
            "flags",
            {
                "interview_id": interview_id,
                "type": type,
                "evidence": evidence,
                "message_id": message_id,
            },
        )

    def list_flags(self, interview_id: str) -> list[dict]:
        return self._select("flags", interview_id=f"eq.{interview_id}", order="id")

    def update_flag(self, flag_id: int, changes: dict) -> dict:
        return self._update("flags", flag_id, changes)


@lru_cache
def get_db() -> Database:
    settings = get_settings()
    return Database(settings.value("SUPABASE_URL"), settings.value("SUPABASE_SECRET_KEY"))
