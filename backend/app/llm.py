"""The only module that talks to an AI provider.

The rest of the app uses Message, Tool and Reply. LLM_PROVIDER in backend/.env picks
GeminiLLM, ClaudeLLM or, for local testing, ClaudeCodeLLM (in llm_claude_code.py). With Gemini
and a Groq key, GroqLLM stands in for live replies when Gemini fails.
"""

import base64
import json
import re
import time
from functools import lru_cache
from typing import Literal, Protocol

import anthropic
import httpx
from pydantic import BaseModel, ValidationError

from app.config import get_settings

RETRY_STATUSES = {429, 500, 502, 503, 504}
# Pro and 2.5 models answer 400 to the "minimal" thinking level.
MINIMAL_THINKING = re.compile(r"gemini-3(\.\d+)?-flash")
# Claude models that accept `effort`. Older ones (Sonnet 4.5, Haiku 4.5) answer 400.
EFFORT_MODELS = (
    "claude-opus-4-5",
    "claude-opus-4-6",
    "claude-opus-4-7",
    "claude-opus-4-8",
    "claude-opus-5",
    "claude-sonnet-4-6",
    "claude-sonnet-5",
    "claude-haiku-5",
    "claude-fable-",
    "claude-mythos-5",
)
# Claude models that accept server-side refusal fallbacks.
FALLBACK_MODELS = ("claude-opus-5", "claude-sonnet-5-5", "claude-fable-", "claude-mythos-5")


class LLMError(Exception):
    """The AI could not give a usable answer. Callers fall back to scripted behaviour."""


class Message(BaseModel):
    role: Literal["user", "assistant"]
    text: str
    image: bytes | None = None  # a JPEG shown with the text


class Tool(BaseModel):
    name: str
    description: str
    parameters: dict  # JSON Schema


class ToolCall(BaseModel):
    name: str
    arguments: dict


class Reply(BaseModel):
    text: str = ""
    tool_calls: list[ToolCall] = []

    def parse[T: BaseModel](self, model: type[T]) -> T:
        """Validates a JSON answer. Anything malformed is an LLMError."""
        try:
            return model.model_validate(json.loads(self.text))
        except (json.JSONDecodeError, ValidationError) as error:
            raise LLMError("the AI returned data in the wrong shape") from error


class LLM(Protocol):
    def generate(
        self,
        system: str,
        messages: list[Message],
        *,
        json_schema: dict | None = None,
        tools: list[Tool] | None = None,
        attempts: int = 2,
    ) -> Reply: ...


def _gemini_image(jpeg: bytes) -> dict:
    return {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(jpeg).decode()}}


def _claude_content(message: Message) -> str | list:
    if not message.image:
        return message.text
    source = {
        "type": "base64",
        "media_type": "image/jpeg",
        "data": base64.b64encode(message.image).decode(),
    }
    return [{"type": "image", "source": source}, {"type": "text", "text": message.text}]


class GeminiLLM:
    def __init__(
        self,
        api_key: str,
        model: str,
        client: httpx.Client | None = None,
        backup_model: str | None = None,
        timeout: float = 20,
    ):
        self._models = [model, backup_model or model]
        self._http = client or httpx.Client(
            base_url="https://generativelanguage.googleapis.com/v1beta",
            headers={"x-goog-api-key": api_key},
            timeout=timeout,
        )

    def generate(
        self,
        system: str,
        messages: list[Message],
        *,
        json_schema: dict | None = None,
        tools: list[Tool] | None = None,
        attempts: int = 2,
    ) -> Reply:
        """With `tools`, the model must call one of them."""
        body: dict = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [
                {
                    "role": "model" if m.role == "assistant" else "user",
                    "parts": [{"text": m.text}] + ([_gemini_image(m.image)] if m.image else []),
                }
                for m in messages
            ],
            "generationConfig": {},
        }
        if json_schema:
            body["generationConfig"] |= {
                "responseMimeType": "application/json",
                "responseJsonSchema": json_schema,
            }
        if tools:
            declarations = [
                {
                    "name": t.name,
                    "description": t.description,
                    "parametersJsonSchema": t.parameters,
                }
                for t in tools
            ]
            body["tools"] = [{"functionDeclarations": declarations}]
            body["toolConfig"] = {"functionCallingConfig": {"mode": "ANY"}}
        return self._parse(self._post(body, attempts))

    def _post(self, body: dict, attempts: int) -> dict:
        problem = ""
        for attempt in range(attempts):
            if attempt:
                time.sleep(2**attempt)
            # The first try uses the main model, later tries use the backup.
            model = self._models[min(attempt, 1)]
            if MINIMAL_THINKING.match(model):
                # The lowest setting. It gave zero thought tokens on both default models.
                thinking = {"thinkingConfig": {"thinkingLevel": "minimal"}}
            else:
                thinking = {}
            payload = body | {"generationConfig": body["generationConfig"] | thinking}
            try:
                response = self._http.post(f"/models/{model}:generateContent", json=payload)
            except httpx.HTTPError as error:
                problem = f"cannot reach the AI service ({type(error).__name__})"
                continue
            if response.status_code == 200:
                try:
                    return response.json()
                except ValueError:  # e.g. a proxy's HTML page
                    problem = "the AI service sent an unreadable answer"
                    continue
            problem = f"the AI service answered HTTP {response.status_code}"
            # A retired model answers 404; the backup may still work.
            retired = response.status_code == 404 and model != self._models[1]
            if response.status_code not in RETRY_STATUSES and not retired:
                break
        raise LLMError(problem)

    @staticmethod
    def _parse(data: dict) -> Reply:
        try:
            candidate = data["candidates"][0]
            reason = candidate.get("finishReason", "STOP")
            if reason != "STOP":
                raise LLMError(f"the AI did not finish its answer ({reason})")
            parts = candidate["content"]["parts"]
        except (KeyError, IndexError, TypeError, AttributeError) as error:
            raise LLMError("the AI gave no answer (it may have been blocked)") from error
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        calls = [
            ToolCall(name=p["functionCall"]["name"], arguments=p["functionCall"].get("args", {}))
            for p in parts
            if "functionCall" in p
        ]
        if not text.strip() and not calls:
            raise LLMError("the AI gave an empty answer")
        return Reply(text=text.strip(), tool_calls=calls)


class GroqLLM:
    """The stand-in for live replies. It gives JSON only: no tools and no pictures."""

    def __init__(self, api_key: str, model: str, client: httpx.Client | None = None):
        self._model = model
        self._http = client or httpx.Client(
            base_url="https://api.groq.com/openai/v1",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=10,
        )

    def generate(
        self,
        system: str,
        messages: list[Message],
        *,
        json_schema: dict | None = None,
        tools: list[Tool] | None = None,
        attempts: int = 2,
    ) -> Reply:
        if tools or not json_schema or any(m.image for m in messages):
            raise LLMError("the backup AI only writes live replies")
        body = {
            "model": self._model,
            "messages": [{"role": "system", "content": system}]
            + [{"role": m.role, "content": m.text} for m in messages],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "reply", "schema": json_schema},
            },
            "reasoning_effort": "low",
        }
        try:
            response = self._http.post("/chat/completions", json=body)
            if response.status_code != 200:
                raise LLMError(f"the backup AI answered HTTP {response.status_code}")
            choice = response.json()["choices"][0]
            if choice.get("finish_reason", "stop") != "stop":
                raise LLMError("the backup AI did not finish its answer")
            text = (choice["message"]["content"] or "").strip()
        except httpx.HTTPError as error:
            problem = f"cannot reach the backup AI ({type(error).__name__})"
            raise LLMError(problem) from error
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise LLMError("the backup AI sent an unreadable answer") from error
        if not text:
            raise LLMError("the backup AI gave an empty answer")
        return Reply(text=text)


def _has_open_object(node: object) -> bool:
    """True if a schema has a dictionary field, which Claude could only return empty."""
    if not isinstance(node, dict):
        return False
    extra = node.get("additionalProperties")
    if node.get("type") == "object":
        if extra is None and "properties" not in node:
            return True
        if extra is not None and extra is not False:
            return True
    children = [node.get("items")]
    for key in ("properties", "$defs"):
        children += node.get(key, {}).values()
    for key in ("anyOf", "oneOf", "allOf", "prefixItems"):
        children += node.get(key, [])
    return any(_has_open_object(child) for child in children)


def _claude_schema(schema: dict) -> dict:
    if _has_open_object(schema):
        raise LLMError("Claude cannot fill a dictionary field; use a list of key/value objects")
    try:
        return anthropic.transform_schema(schema)
    except ValueError as error:
        raise LLMError(f"Claude cannot use this response schema: {error}") from error


class ClaudeLLM:
    """Claude through the official Anthropic SDK."""

    def __init__(self, api_key: str, model: str, client: anthropic.Anthropic | None = None):
        self._model = model
        self._client = client or anthropic.Anthropic(api_key=api_key, timeout=30)

    def generate(
        self,
        system: str,
        messages: list[Message],
        *,
        json_schema: dict | None = None,
        tools: list[Tool] | None = None,
        attempts: int = 2,
    ) -> Reply:
        history = [{"role": m.role, "content": _claude_content(m)} for m in messages]
        if history and history[0]["role"] == "assistant":
            # Claude expects the conversation to open with the user; ours opens with a greeting.
            history.insert(0, {"role": "user", "content": "(The interview begins.)"})
        if history and history[-1]["role"] == "assistant":
            # A closing assistant turn would be a prefill, which newer models reject.
            history.append({"role": "user", "content": "(Continue.)"})

        output_config: dict = {}
        if self._model.startswith(EFFORT_MODELS):
            output_config["effort"] = "low"
        request: dict = {"model": self._model, "max_tokens": 16000, "messages": history}
        if json_schema:
            output_config["format"] = {"type": "json_schema", "schema": _claude_schema(json_schema)}
        if tools:
            # Some Claude models reject a forced tool choice, so ask for it in words.
            system += "\n\nAnswer by calling one of the provided tools."
            request["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.parameters}
                for t in tools
            ]
        if self._model.startswith("claude-haiku"):
            request["thinking"] = {"type": "disabled"}
        if self._model.startswith(FALLBACK_MODELS):
            # If Claude declines a request, let the API retry it on a fallback model.
            request["betas"] = ["server-side-fallback-2026-07-01"]
            request["fallbacks"] = "default"
        request["system"] = system
        if output_config:
            request["output_config"] = output_config

        try:
            client = self._client.with_options(max_retries=attempts - 1)
            response = client.beta.messages.create(**request)
        except anthropic.APIStatusError as error:
            raise LLMError(f"the AI service answered HTTP {error.status_code}") from error
        except anthropic.APIConnectionError as error:
            raise LLMError("cannot reach the AI service") from error

        if response.stop_reason in ("refusal", "max_tokens"):
            raise LLMError(f"the AI did not finish its answer ({response.stop_reason})")
        text = "".join(b.text for b in response.content if b.type == "text")
        calls = [
            ToolCall(name=b.name, arguments=b.input)
            for b in response.content
            if b.type == "tool_use"
        ]
        if tools and not calls:
            raise LLMError("the AI did not use the tool")
        if not text.strip() and not calls:
            raise LLMError("the AI gave an empty answer")
        return Reply(text=text.strip(), tool_calls=calls)


@lru_cache
def get_llm() -> LLM:
    settings = get_settings()
    if settings.llm_provider == "claude_code":
        from app.llm_claude_code import ClaudeCodeLLM  # it imports from this module

        return ClaudeCodeLLM(settings.claude_model, settings.value("CLAUDE_CODE_PATH"))
    if settings.llm_provider == "claude":
        return ClaudeLLM(settings.value("ANTHROPIC_API_KEY"), settings.claude_model)
    key = settings.value("GEMINI_API_KEY")
    llm = GeminiLLM(key, settings.gemini_model, backup_model=settings.gemini_backup_model)
    if settings.value("GROQ_API_KEY"):
        # What a waiting candidate is answered by, in order. Gemini gets less time here.
        llm.live = (
            GeminiLLM(key, settings.gemini_model, timeout=10),
            GroqLLM(settings.value("GROQ_API_KEY"), settings.groq_model),
        )
    return llm
