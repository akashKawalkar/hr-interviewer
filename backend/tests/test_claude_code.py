import json
import subprocess
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.llm import LLMError, Message, Tool
from app.llm_claude_code import ClaudeCodeLLM

SCHEMA = {"type": "object", "properties": {"score": {"type": "integer"}}}


class FakeRun:
    def __init__(self, *outputs):
        self.outputs, self.calls = list(outputs), []

    def __call__(self, command, **kwargs):
        with open(f"{kwargs['cwd']}/system.txt", encoding="utf-8") as file:
            self.calls.append(kwargs | {"command": command, "system": file.read()})
        output = self.outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        return SimpleNamespace(stdout=json.dumps(output), stderr="", returncode=0)


def ask(run, **kwargs):
    llm = ClaudeCodeLLM("claude-haiku-5-5", program="claude", run=run)
    return llm.generate("Be brief.", [Message(role="user", text="Hi")], **kwargs)


def test_it_sends_the_prompt_and_reads_structured_output(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    run = FakeRun({"structured_output": {"score": 2}, "result": ""})
    assert json.loads(ask(run, json_schema=SCHEMA).text) == {"score": 2}
    call = run.calls[0]
    assert call["system"] == "Be brief." and call["input"] == "Hi"
    assert "ANTHROPIC_API_KEY" not in call["env"]  # the subscription pays, not the API
    assert call["command"][call["command"].index("--tools") + 1] == ""


def test_a_tool_comes_back_as_a_tool_call():
    run = FakeRun({"structured_output": {"score": 4}})
    tool = Tool(name="record", description="Saves it.", parameters=SCHEMA)
    reply = ask(run, tools=[tool])
    assert reply.tool_calls[0].name == "record" and reply.tool_calls[0].arguments == {"score": 4}


def test_a_longer_conversation_is_sent_as_data():
    run = FakeRun({"result": "Fine."})
    llm = ClaudeCodeLLM("claude-haiku-5-5", program="claude", run=run)
    history = [Message(role="assistant", text="Why?"), Message(role="user", text="Because.")]
    assert llm.generate("s", history).text == "Fine."
    assert '{"from": "you", "text": "Why?"}' in run.calls[0]["input"]


def test_a_failure_is_retried_then_reported():
    slow = subprocess.TimeoutExpired("claude", 50)
    assert ask(FakeRun(slow, {"result": "ok"})).text == "ok"
    with pytest.raises(LLMError, match="usage limit"):
        ask(FakeRun(slow, {"is_error": True, "result": "usage limit"}))


def test_no_ai_key_is_needed():
    settings = Settings(_env_file=None, llm_provider="claude_code")
    assert not {"GEMINI_API_KEY", "ANTHROPIC_API_KEY"} & set(settings.missing_keys())
