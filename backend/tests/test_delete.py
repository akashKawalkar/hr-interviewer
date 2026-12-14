import json

import httpx
import pytest

from app.db import Database, get_db
from app.main import app
from test_candidate_flow import PASS, FakeDatabase, client, upload  # noqa: F401

ID = "11111111-1111-1111-1111-111111111111"


class DeletingDatabase(FakeDatabase):
    def __init__(self):
        super().__init__()
        self.files_deleted = []

    def get_interview_for_candidate(self, candidate_id):
        return self.interview

    def delete_files(self, candidate_id, interview_id):
        self.files_deleted.append((candidate_id, interview_id))


@pytest.fixture
def db():
    return DeletingDatabase()


def test_hr_deletes_a_candidate_and_their_files(client, db):  # noqa: F811
    upload(client)
    assert client.delete(f"/api/hr/candidates/{ID}", headers=PASS).status_code == 204
    assert db.candidate is None and db.files_deleted == [(ID, "i1")]
    assert client.delete(f"/api/hr/candidates/{ID}", headers=PASS).status_code == 404


def test_deleting_needs_the_passcode(client, db):  # noqa: F811
    upload(client)
    assert client.delete(f"/api/hr/candidates/{ID}").status_code == 401
    assert db.candidate and not db.files_deleted


def test_every_stored_file_is_removed():
    recordings = [{"name": "a.wav"}, {"name": "b.wav"}]
    removed = []

    def answer(request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE":
            paths = json.loads(request.content)["prefixes"]
            removed.extend(paths)
            recordings[:] = [r for r in recordings if f"i1/{r['name']}" not in paths]
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=recordings)

    http = httpx.Client(base_url="http://test", transport=httpx.MockTransport(answer))
    Database("http://test", "key", client=http).delete_files("c1", "i1")
    assert removed == ["c1.pdf", "i1.jpg", "i1/a.wav", "i1/b.wav"]
