import json

import httpx
import pytest
from pydantic import BaseModel

from app import llm
from app.llm import GeminiLLM, LLMError, Message


def answer(*parts):
    return httpx.Response(200, json={"candidates": [{"content": {"parts": list(parts)}}]})


def make(responses, monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda _: None)
    calls = []

    def handle(request):
        calls.append(request)
        return responses[len(calls) - 1]

    client = httpx.Client(transport=httpx.MockTransport(handle), base_url="http://test")
    return GeminiLLM("key", "model", client), calls


HELLO = [Message(role="user", text="hi")]


def test_rate_limit_is_retried(monkeypatch):
    model, calls = make([httpx.Response(429), answer({"text": "ok"})], monkeypatch)
    assert model.generate("sys", HELLO).text == "ok"
    assert len(calls) == 2


def test_bad_key_is_not_retried(monkeypatch):
    model, calls = make([httpx.Response(403)], monkeypatch)
    with pytest.raises(LLMError):
        model.generate("sys", HELLO)
    assert len(calls) == 1


def test_thinking_is_hidden_and_tool_calls_are_read(monkeypatch):
    parts = [
        {"text": "secret reasoning", "thought": True},
        {"functionCall": {"name": "save", "args": {"score": 3}}},
    ]
    model, _ = make([answer(*parts)], monkeypatch)
    reply = model.generate("sys", HELLO)
    assert reply.text == ""
    assert reply.tool_calls[0].arguments == {"score": 3}


def test_wrong_shape_is_an_llm_error(monkeypatch):
    class Out(BaseModel):
        score: int

    model, _ = make([answer({"text": '{"score": "high"}'})], monkeypatch)
    with pytest.raises(LLMError):
        model.generate("sys", HELLO).parse(Out)


@pytest.mark.parametrize("status", [404, 503])
def test_backup_model_is_used_when_the_main_one_fails(status, monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda _: None)
    seen = []

    def handle(request):
        seen.append(request.url.path)
        return httpx.Response(status) if len(seen) == 1 else answer({"text": "ok"})

    client = httpx.Client(transport=httpx.MockTransport(handle), base_url="http://test")
    model = GeminiLLM("key", "main", client, backup_model="backup")
    assert model.generate("sys", HELLO).text == "ok"
    assert seen == ["/models/main:generateContent", "/models/backup:generateContent"]


@pytest.mark.parametrize(
    "name, minimal",
    [("gemini-3.5-flash-lite", True), ("gemini-3.1-pro-preview", False), ("gemini-2.5-flash", False)],
)
def test_minimal_thinking_is_only_sent_to_models_that_take_it(name, minimal):
    sent = []

    def handle(request):
        sent.append(json.loads(request.content))
        return answer({"text": "ok"})

    client = httpx.Client(transport=httpx.MockTransport(handle), base_url="http://test")
    GeminiLLM("key", name, client).generate("sys", HELLO)
    assert ("thinkingConfig" in sent[0]["generationConfig"]) is minimal


def test_unreadable_answer_is_retried_then_an_llm_error(monkeypatch):
    page = httpx.Response(200, text="<html>sign in</html>")
    model, calls = make([page, page], monkeypatch)
    with pytest.raises(LLMError):
        model.generate("sys", HELLO)
    assert len(calls) == 2


@pytest.mark.parametrize("reason", ["MAX_TOKENS", "SAFETY"])
def test_unfinished_answer_is_an_llm_error(reason, monkeypatch):
    cut = {"finishReason": reason, "content": {"parts": [{"text": "Tell me ab"}]}}
    model, _ = make([httpx.Response(200, json={"candidates": [cut]})], monkeypatch)
    with pytest.raises(LLMError):
        model.generate("sys", HELLO)
