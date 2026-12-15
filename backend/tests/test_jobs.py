import pytest
from test_candidate_flow import PASS, PDF
from test_interview import Chat, ChatDatabase, FakeAI

from app import jobs, scorecard
from app.content import get_content
from app.db import DatabaseError
from app.main import app
from app.voice import prepare, vocabulary

BANDS = {level: {"min_ctc": 500_000, "max_ctc": 900_000} for level in jobs.LEVELS}
NAME = "Full Stack Engineer"
FACT = "You would build web apps with React and Node."
JOB = {"name": NAME, "about": FACT, "bands": BANDS}


class JobsDatabase(ChatDatabase):
    def __init__(self):
        super().__init__()
        self.jobs = {}
        self.saved_templates = {}
        self.jobs_down = None  # the error list_jobs raises

    def list_jobs(self):
        if self.jobs_down:
            raise self.jobs_down
        return list(self.jobs.values())

    def save_job(self, name, about, bands, new):
        """Like the database function: all or nothing."""
        if new and name.lower() in {n.lower() for n in self.jobs}:
            raise DatabaseError("duplicate key", 409)
        if not new and about is not None and name not in self.jobs:
            raise DatabaseError("job not found", 404)
        if about is not None:
            self.jobs[name] = {"name": name, "about": about}
        for level, band in bands.items():
            self.bands[(name, level)] = {"role": name, "level": level, **band}

    def list_bands(self):
        return list(self.bands.values())

    def get_template_settings(self, role):
        return self.saved_templates.get(role, {})

    def set_template_settings(self, role, data):
        self.saved_templates[role] = data


@pytest.fixture
def chat(monkeypatch):
    monkeypatch.setattr(prepare, "job", lambda role, facts: None)  # no voice in tests
    monkeypatch.setattr(vocabulary, "prepare", lambda *args: None)
    chat = Chat(JobsDatabase(), FakeAI())
    from app.config import Settings, get_settings

    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, hr_passcode="letmein")
    yield chat
    app.dependency_overrides.clear()


def add(chat, job=JOB):
    return chat.client.post("/api/hr/jobs", json=job, headers=PASS)


def test_hr_adds_a_job_with_its_bands(chat):
    assert add(chat).status_code == 201
    listed = chat.client.get("/api/hr/jobs", headers=PASS).json()["jobs"]
    assert [j["name"] for j in listed] == [get_content().company.role, NAME]
    assert listed[1]["bands"]["2-4"] == BANDS["2-4"] and not listed[1]["builtin"]


@pytest.mark.parametrize(
    "change, status",
    [
        ({"name": "ai engineer"}, 409),  # taken, whatever the capitals
        ({"name": "x"}, 422),
        ({"name": "Developer, senior"}, 422),
        ({"about": "Best for unmarried people."}, 422),
        ({"bands": {"fresher": BANDS["fresher"]}}, 422),
        ({"bands": BANDS | {"0-2": {"min_ctc": 900_000, "max_ctc": 500_000}}}, 422),
    ],
)
def test_a_job_that_cannot_be_saved(chat, change, status):
    assert add(chat, JOB | change).status_code == status
    assert chat.db.jobs == {}


def test_only_the_bands_of_the_built_in_job_change(chat):
    name = get_content().company.role
    changed = chat.client.put("/api/hr/jobs", json=JOB | {"name": name}, headers=PASS)
    assert changed.status_code == 200 and chat.db.jobs == {}
    assert chat.db.bands[(name, "fresher")]["max_ctc"] == 900_000


def test_a_candidate_is_added_for_a_job_that_exists(chat):
    def upload(job):
        return chat.client.post(
            "/api/hr/candidates",
            headers=PASS,
            data={"name": "Ravi K", "email": "ravi@example.com", "job": job},
            files={"resume": ("cv.pdf", PDF, "application/pdf")},
        )

    assert upload(NAME).status_code == 422
    add(chat)
    assert upload(NAME).status_code == 201 and chat.db.candidate["role"] == NAME


def test_a_failed_job_list_is_an_error_not_a_missing_job(chat):
    add(chat)
    chat.db.jobs_down = DatabaseError("timed out", 504)
    again = add(chat, JOB | {"about": "Something else.", "bands": {**BANDS}})
    assert again.status_code == 502
    assert chat.client.get("/api/hr/jobs", headers=PASS).status_code == 502
    assert chat.db.jobs[NAME]["about"] == FACT


def test_an_old_database_still_runs_the_built_in_job(chat):
    chat.db.jobs_down = DatabaseError("PGRST205 no table", 404)
    assert jobs.added(chat.db) == []
    assert add(chat).status_code == 503


def test_a_name_taken_meanwhile_is_refused_by_the_database(chat):
    add(chat)
    taken = jobs.Saved(**JOB | {"about": "Other."})
    with pytest.raises(DatabaseError):
        jobs.save(chat.db, taken, new=True)
    assert chat.db.jobs[NAME]["about"] == FACT


def test_the_interview_goes_on_if_the_job_cannot_be_read(chat):
    add(chat)
    chat.db.candidate["role"] = NAME
    chat.start()
    chat.db.jobs_down = DatabaseError("timed out", 504)
    assert chat.say().status_code == 200


def test_the_built_in_job_may_break_the_form_rules():
    from app.content import Company

    company = get_content().company
    try:
        get_content.cache_clear()
        odd = Company(**company.model_dump() | {"role": "Engineer, AI", "role_facts": ["x" * 1500]})
        get_content().company = odd
        assert jobs.builtin().name == "Engineer, AI"
    finally:
        get_content.cache_clear()


def test_the_company_word_list_has_no_built_in_job_facts():
    for fact in get_content().company.role_facts:
        assert fact not in vocabulary._company_text()


def test_the_interview_and_scoring_are_about_the_job(chat):
    add(chat)
    chat.db.candidate["role"] = NAME
    greeting = chat.start()["messages"][0]["content"]
    assert f"for the {NAME} role" in greeting
    chat.say()
    prompt = chat.ai.calls[-1]
    assert NAME in prompt and FACT in prompt and "AI engineering team" not in prompt
    assert jobs.work(chat.db, NAME) == FACT
    sub = get_content().competencies[0].subcriteria[0]
    scoring = scorecard._system_prompt(scorecard._Part(sub), False, NAME, FACT)
    assert f"The role is {NAME}" in scoring and FACT in scoring


def test_the_built_in_job_keeps_its_own_facts_and_terms(chat):
    name = get_content().company.role
    assert any("AI engineering team" in fact for fact in jobs.facts(chat.db, name))
    assert "LangGraph" in vocabulary.every_term([], name)
    assert vocabulary.every_term(["React"], NAME)[0] == "React"


def test_each_job_has_its_own_templates(chat):
    add(chat)
    url = "/api/hr/templates"
    saved = chat.client.put(url, params={"job": NAME}, json={"default": "quick"}, headers=PASS)
    assert saved.status_code == 200 and list(chat.db.saved_templates) == [NAME]
    assert chat.client.get(url, params={"job": NAME}, headers=PASS).json()["role"] == NAME
    assert chat.client.get(url, params={"job": "Pilot"}, headers=PASS).status_code == 422
