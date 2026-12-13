import json

import anthropic
import httpx2
import pytest

from app.config import Settings
from app.engine import Turn
from app.llm import ClaudeLLM, LLMError, Message, Tool

GREETING_THEN_ANSWER = [
    Message(role="assistant", text="Hello"),
    Message(role="user", text="Hi"),
]


def make(model, content, stop_reason="end_turn"):
    sent = []

    def handle(request):
        sent.append(json.loads(request.content))
        return httpx2.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": model,
                "content": content,
                "stop_reason": stop_reason,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )

    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handle))
    client = anthropic.Anthropic(api_key="test", http_client=http)
    return ClaudeLLM("test", model, client), sent


def test_haiku_has_thinking_off_and_history_starts_with_the_user():
    llm, sent = make("claude-haiku-5-5", [{"type": "text", "text": "ok"}])
    assert llm.generate("sys", GREETING_THEN_ANSWER).text == "ok"
    assert sent[0]["thinking"] == {"type": "disabled"}
    assert [m["role"] for m in sent[0]["messages"]] == ["user", "assistant", "user"]


def test_opus_uses_low_effort_and_a_refusal_fallback():
    llm, sent = make("claude-opus-5-5", [{"type": "text", "text": "ok"}])
    schema = {"type": "object", "properties": {"reply": {"type": "string"}}}
    llm.generate("sys", GREETING_THEN_ANSWER, json_schema=schema)
    assert "thinking" not in sent[0]
    assert sent[0]["output_config"]["effort"] == "low"
    assert sent[0]["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert sent[0]["fallbacks"] == "default"


def test_tool_call_is_read_and_a_missing_one_is_an_error():
    tool = Tool(name="save", description="Save", parameters={"type": "object"})
    block = {"type": "tool_use", "id": "t1", "name": "save", "input": {"score": 3}}
    llm, sent = make("claude-opus-5-5", [block], stop_reason="tool_use")
    assert llm.generate("sys", GREETING_THEN_ANSWER, tools=[tool]).tool_calls[0].arguments == {"score": 3}
    assert "tool_choice" not in sent[0]

    llm, _ = make("claude-opus-5-5", [{"type": "text", "text": "no thanks"}])
    with pytest.raises(LLMError):
        llm.generate("sys", GREETING_THEN_ANSWER, tools=[tool])


def test_refusal_is_an_error():
    llm, _ = make("claude-opus-5-5", [], stop_reason="refusal")
    with pytest.raises(LLMError):
        llm.generate("sys", GREETING_THEN_ANSWER)


def test_claude_provider_asks_for_the_anthropic_key():
    missing = Settings(_env_file=None, llm_provider="claude").missing_keys()
    assert "ANTHROPIC_API_KEY" in missing
    assert "GEMINI_API_KEY" not in missing


@pytest.mark.parametrize("name", ["claude-haiku-4-5", "claude-sonnet-4-5"])
def test_older_models_get_no_effort_or_fallbacks(name):
    llm, sent = make(name, [{"type": "text", "text": "ok"}])
    llm.generate("sys", GREETING_THEN_ANSWER)
    assert "output_config" not in sent[0]
    assert "fallbacks" not in sent[0]


def test_history_never_ends_on_the_interviewer():
    llm, sent = make("claude-opus-5-5", [{"type": "text", "text": "ok"}])
    llm.generate("sys", [*GREETING_THEN_ANSWER, Message(role="assistant", text="Bye")])
    assert sent[0]["messages"][-1]["role"] == "user"


@pytest.mark.parametrize(
    "field",
    [{}, {"type": "object", "additionalProperties": {"type": "integer"}}],
)
def test_unusable_schema_is_an_llm_error(field):
    llm, sent = make("claude-opus-5-5", [{"type": "text", "text": "{}"}])
    schema = {"type": "object", "properties": {"scores": field}}
    with pytest.raises(LLMError):
        llm.generate("sys", GREETING_THEN_ANSWER, json_schema=schema)
    assert not sent


def test_the_interview_schema_is_accepted():
    llm, sent = make("claude-opus-5-5", [{"type": "text", "text": "{}"}])
    llm.generate("sys", GREETING_THEN_ANSWER, json_schema=Turn.model_json_schema())
    assert sent[0]["output_config"]["format"]["type"] == "json_schema"
