import json

import pytest
from test_interview import KEY, URL, Chat, ChatDatabase

from app import photo
from app.config import Settings, get_settings
from app.llm import LLMError, Reply
from app.main import app

JPEG = b"\xff\xd8\xff" + b"0" * 100
SEND = {"Content-Type": "image/jpeg"}
CANDIDATE = "11111111-1111-1111-1111-111111111111"
HR = {"X-HR-Passcode": "letmein"}


class PhotoDatabase(ChatDatabase):
    def __init__(self):
        super().__init__()
        self.interview["photo_check"] = True
        self.photos = {}

    def upload_photo(self, interview_id, jpeg):
        self.photos[interview_id] = jpeg

    def download_photo(self, interview_id):
        return self.photos[interview_id]

    def get_interview_for_candidate(self, candidate_id):
        return self.interview


class Eye:
    """An AI that sees what it is told to."""

    def __init__(self):
        self.seen = {"people": 1, "dress_suitable": True, "setting_suitable": True, "note": ""}
        self.down, self.images = False, []

    def generate(self, system, messages, **kwargs):
        if self.down:
            raise LLMError("down")
        self.images.append(messages[0].image)
        return Reply(text=json.dumps(self.seen))


@pytest.fixture
def chat():
    yield Chat(PhotoDatabase(), Eye())
    app.dependency_overrides.clear()


def send(chat, data=JPEG):
    return chat.client.post(f"{URL}/photo", content=data, headers=SEND)


def start(chat):
    return chat.client.post(f"{URL}/start", json={"session_key": KEY})


def test_no_start_without_the_photo_when_hr_asks_for_it(chat):
    state = chat.client.get(URL).json()
    assert state["photo_required"] is True and state["photo_taken"] is False
    assert state["consent"]["points"][-1].startswith("One photo")
    assert start(chat).status_code == 409
    assert send(chat).json() == {"tips": [], "retakes_left": 2}
    assert chat.ai.images == [JPEG] and chat.db.photos["i1"] == JPEG
    assert chat.db.interview["environment_check"]["people"] == 1
    assert start(chat).status_code == 200


def test_nothing_changes_when_the_check_is_off(chat):
    chat.db.interview["photo_check"] = False
    assert not chat.client.get(URL).json()["consent"]["points"][-1].startswith("One photo")
    assert send(chat).status_code == 409
    assert start(chat).status_code == 200


def test_tips_and_a_limit_on_retakes_but_never_a_block(chat):
    chat.ai.seen |= {"people": 2, "dress_suitable": False, "note": "A second person is behind."}
    for left in (2, 1, 0):
        reply = send(chat).json()
        assert len(reply["tips"]) == 2 and reply["retakes_left"] == left
        assert "behind" not in str(reply)  # HR's note is not shown to the candidate
    assert send(chat).status_code == 429
    assert start(chat).status_code == 200


def test_the_interview_goes_ahead_when_the_ai_cannot_look(chat):
    chat.ai.down = True
    assert send(chat).json()["tips"] == []
    assert chat.db.interview["environment_check"]["checked"] is False
    assert start(chat).status_code == 200


def test_only_a_jpeg_is_taken(chat):
    assert send(chat, b"not a photo").status_code == 422
    assert chat.db.photos == {}


def test_a_note_on_a_protected_topic_is_dropped():
    eye = Eye()
    eye.seen["note"] = "Appears to be married."
    assert photo.check(eye, JPEG)["note"] == ""


def test_hr_switches_it_and_sees_the_photo(chat):
    send(chat)
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, hr_passcode="letmein")
    url = f"/api/hr/candidates/{CANDIDATE}"
    assert chat.client.get(f"{url}/photo").status_code == 401
    assert chat.client.get(f"{url}/photo", headers=HR).content == JPEG
    off = chat.client.post(f"{url}/photo-check", json={"required": False}, headers=HR)
    assert off.status_code == 200 and chat.db.interview["photo_check"] is False
