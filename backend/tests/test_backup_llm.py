import json

import httpx
import pytest

from app import engine
from app.llm import GroqLLM, LLMError, Message, Tool

HELLO = [Message(role="user", text="Hi")]
SCHEMA = {"type": "object", "properties": {}}


def groq(handle):
    client = httpx.Client(transport=httpx.MockTransport(handle), base_url="http://test")
    return GroqLLM("key", "model", client)


def test_the_backup_returns_json_text():
    def handle(request):
        body = json.loads(request.content)
        assert [m["role"] for m in body["messages"]] == ["system", "user"]
        choice = {"message": {"content": '{"a": 1}'}, "finish_reason": "stop"}
        return httpx.Response(200, json={"choices": [choice]})

    assert groq(handle).generate("sys", HELLO, json_schema=SCHEMA).text == '{"a": 1}'


@pytest.mark.parametrize("response", [httpx.Response(429), httpx.Response(200, json={})])
def test_a_backup_failure_is_an_llm_error(response):
    with pytest.raises(LLMError):
        groq(lambda request: response).generate("sys", HELLO, json_schema=SCHEMA)


def test_the_backup_is_not_used_for_scoring():
    tool = Tool(name="t", description="d", parameters=SCHEMA)
    with pytest.raises(LLMError):
        groq(lambda request: pytest.fail("called")).generate("sys", HELLO, tools=[tool])


def test_a_live_reply_moves_on_to_the_backup():
    asked = []

    class Down:
        def generate(self, *args, **kwargs):
            asked.append("main")
            raise LLMError("down")

    class Up:
        def generate(self, *args, **kwargs):
            asked.append("backup")
            raise LLMError("also down")

    main = Down()
    main.live = (Down(), Up())
    for model in getattr(main, "live", (main, main)):
        assert engine._ask_ai(model, "sys", [], attempts=1) is None
    assert asked == ["main", "backup"]
