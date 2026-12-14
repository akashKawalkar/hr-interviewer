"""Candidate questions, silence, and things that must not be walked past."""

import pytest
from test_interview import Chat, ChatDatabase, FakeAI, ids
from test_voice import turn_reply

from app import engine
from app.content import get_content
from app.db import DatabaseError
from app.guardrails import has_prohibited_topic
from app.main import app


@pytest.fixture
def chat():
    yield Chat(ChatDatabase(), FakeAI())
    app.dependency_overrides.clear()


def last(chat):
    return chat.db.messages[-1]["content"]


def noted(chat):
    return chat.db.interview["stated"]["candidate_questions"]


def test_the_ai_must_say_whether_something_was_asked():
    assert {"asked", "facts", "concern"} <= set(engine.turn_schema()["required"])


def test_the_faq_can_be_spoken():
    for fact in get_content().faq:
        assert not has_prohibited_topic(fact), fact


def test_an_unknown_question_is_admitted_and_marked_for_hr(chat):
    chat.start()
    chat.ai.scripted_turns = [turn_reply(asked="company", facts=[999], answered=False)]
    chat.say("Who is the client?")
    assert last(chat).startswith(engine.FIXED_REPLIES["unknown"])
    assert engine.BACK_TO_QUESTION in last(chat)
    assert noted(chat)[0]["needs_reply"] is True


def test_a_clarification_waits_on_the_same_question(chat):
    chat.start()
    chat.ai.scripted_turns = [
        turn_reply(asked="clarify", answered=False, question_reply="What do you do at work?")
    ]
    chat.say("What do you mean?")
    assert last(chat) == "What do you do at work?"
    assert chat.db.interview["question_id"] == ids()[0]


def test_questions_at_the_end_are_answered_and_it_waits(chat):
    chat.start()
    chat.db.save_agent_turn(
        "i1", reply_to=None, content="q", question_id="e_close", source="script", stage="close"
    )
    chat.ai.scripted_turns = [turn_reply(asked="company", facts=[1])]
    state = chat.say("Is there a Pune office?").json()
    assert state["step"] == "interview" and state["closing"] is True
    assert last(chat).endswith(engine.ANYTHING_ELSE)
    assert chat.say("No, that is all.").json()["step"] == "closed"


def test_personal_remarks_are_declined_then_flagged(chat):
    chat.start()
    ask = turn_reply(asked="personal", answered=False, concern="misconduct")
    chat.ai.scripted_turns = [ask, ask]
    chat.say("Are you single?")
    assert last(chat).startswith(engine.FIXED_REPLIES["personal"]) and chat.db.flags == []
    chat.say("Can I get your number?")
    assert [f["type"] for f in chat.db.flags] == ["conduct"]


def test_misconduct_is_flagged_and_not_followed_up(chat):
    chat.start()
    chat.ai.scripted_turns = [
        turn_reply(concern="misconduct", move="follow_up", question="How did the fight help?")
    ]
    chat.say("We had a fist fight outside.")
    assert [f["type"] for f in chat.db.flags] == ["conduct"]
    assert last(chat).startswith(engine.KEEP_PROFESSIONAL) and "help" not in last(chat)
    assert chat.db.interview["question_id"] == ids()[1]


@pytest.mark.parametrize("ai_down", [True, False])
def test_distress_is_answered_with_help_even_without_the_ai(chat, ai_down):
    chat.ai.down = ai_down
    chat.start()
    state = chat.say("If I stay in this job I will kill myself.").json()
    assert last(chat) == engine.SUPPORT and state["no_rush"] is True
    assert [f["type"] for f in chat.db.flags] == ["distress"]
    assert chat.db.interview["question_id"] == ids()[0]
    assert chat.db.interview["stated"]["excluded"] == [2]


def test_after_the_offer_the_candidate_can_stop_or_carry_on(chat):
    chat.start()
    chat.say("I want to die.")
    chat.say("Yes, let's continue.")
    assert last(chat).startswith(engine.TAKE_YOUR_TIME)
    chat.say("I want to die.")
    state = chat.say("I would rather stop now.").json()
    assert state["step"] == "closed" and last(chat) == engine.STOPPED_GOODBYE
    assert chat.db.interview["status"] == "abandoned"


@pytest.mark.parametrize(
    "text", ["I built a suicide prevention chatbot.", "That bug was killing me."]
)
def test_work_talk_is_not_distress(text):
    assert not engine.DISTRESS.search(text)


@pytest.mark.parametrize("text", ["Skip.", "Can we move on, please?", "Okay, next question."])
def test_asking_to_skip_moves_on_without_a_follow_up(chat, text):
    chat.ai.move = "follow_up"
    chat.start()
    chat.say(text)
    assert chat.db.interview["question_id"] == ids()[1] and chat.ai.calls == []


def test_an_answer_mentioning_skip_is_still_an_answer():
    assert not engine.SKIP.fullmatch("We decided to skip the tests and it broke.")


def test_one_silence_moves_on_and_three_in_a_row_end_it(chat):
    chat.start()
    for number in (1, 2):
        chat.say("", no_answer=True)
        assert chat.db.interview["question_id"] == ids()[number]
    state = chat.say("", no_answer=True).json()
    assert state["step"] == "closed" and last(chat) == engine.SILENT_GOODBYE
    assert chat.db.interview["stated"]["ended"] == "no_response"
    assert chat.db.flags == []


def test_an_old_database_does_not_stop_the_interview(chat):
    def refuse(*args):
        raise DatabaseError("violates check constraint")

    chat.db.add_flag = refuse
    chat.start()
    assert chat.say("I want to die.").status_code == 200
    assert last(chat) == engine.SUPPORT
