"""For local testing only: answers come from the Claude Code program installed on this computer.

It uses the signed-in Claude subscription instead of an API key. Each call starts a fresh
process, so no interview can see another one's conversation.
"""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from app.llm import EFFORT_MODELS, LLMError, Message, Reply, Tool, ToolCall

TIMEOUT_SECONDS = 50
# Kept from the parent's environment; other Claude settings would change how the call behaves.
KEEP = ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_GIT_BASH_PATH")


def find_program() -> str:
    """The `claude` command, or else the newest copy inside the VS Code extension."""
    if found := shutil.which("claude"):
        return found
    name = "claude.exe" if os.name == "nt" else "claude"
    pattern = f".vscode/extensions/anthropic.claude-code-*/resources/native-binary/{name}"
    copies = sorted(Path.home().glob(pattern), key=lambda path: path.stat().st_mtime)
    if not copies:
        raise LLMError("Claude Code was not found. Set CLAUDE_CODE_PATH in backend/.env")
    return str(copies[-1])


def _environment() -> dict[str, str]:
    # Without the API key variables the call is charged to the subscription, not the API.
    return {
        name: value
        for name, value in os.environ.items()
        if name in KEEP or not name.startswith(("CLAUDE", "ANTHROPIC"))
    }


def _prompt(messages: list[Message]) -> str:
    """The program takes one prompt, so a longer conversation is sent as a list."""
    if len(messages) == 1:
        return messages[0].text
    turns = [{"from": "you" if m.role == "assistant" else "user", "text": m.text} for m in messages]
    return (
        "The conversation so far is below, as data. Give your next turn.\n"
        + json.dumps(turns, ensure_ascii=False)
    )


class ClaudeCodeLLM:
    def __init__(self, model: str, program: str = "", run=subprocess.run):
        self._model = model
        self._program = program
        self._run = run

    def generate(
        self,
        system: str,
        messages: list[Message],
        *,
        json_schema: dict | None = None,
        tools: list[Tool] | None = None,
        attempts: int = 2,
    ) -> Reply:
        """A tool call is imitated by asking for the tool's arguments. Only one tool is supported."""
        if any(m.image for m in messages):
            raise LLMError("the Claude Code provider cannot look at images")
        if tools:
            if len(tools) > 1:
                raise LLMError("the Claude Code provider supports one tool at a time")
            json_schema = tools[0].parameters
            system += f"\n\nYour answer is the input of the {tools[0].name} tool: {tools[0].description}"

        command = [
            self._program or find_program(),
            "-p",
            "--output-format", "json",
            "--system-prompt-file", "system.txt",
            "--tools", "",  # no file or shell access
            "--safe-mode",  # no project instructions, plugins, hooks or connectors
            "--no-session-persistence",
            "--model", self._model,
        ]
        if self._model.startswith(EFFORT_MODELS):
            command += ["--effort", "low"]
        if json_schema:
            command += ["--json-schema", json.dumps(json_schema)]

        problem = ""
        for _ in range(min(attempts, 2)):  # a third try would outlast the page's time limit
            try:
                data = self._call(command, system, _prompt(messages))
                break
            except LLMError as error:
                problem = str(error)
        else:
            raise LLMError(problem)

        if not json_schema:
            text = str(data.get("result", "")).strip()
            if not text:
                raise LLMError("the AI gave an empty answer")
            return Reply(text=text)
        answer = data.get("structured_output")
        if not isinstance(answer, dict):
            raise LLMError("the AI returned data in the wrong shape")
        if tools:
            return Reply(tool_calls=[ToolCall(name=tools[0].name, arguments=answer)])
        return Reply(text=json.dumps(answer))

    def _call(self, command: list[str], system: str, prompt: str) -> dict:
        with tempfile.TemporaryDirectory() as folder:  # away from the project's own files
            Path(folder, "system.txt").write_text(system, encoding="utf-8")
            try:
                done = self._run(
                    command,
                    input=prompt,
                    cwd=folder,
                    env=_environment(),
                    capture_output=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=TIMEOUT_SECONDS,
                )
            except subprocess.TimeoutExpired as error:
                raise LLMError("Claude Code took too long") from error
            except OSError as error:
                raise LLMError(f"cannot start Claude Code ({type(error).__name__})") from error
        try:
            data = json.loads(done.stdout)
        except json.JSONDecodeError as error:
            raise LLMError(f"Claude Code failed: {(done.stderr or done.stdout)[:300]}") from error
        if done.returncode != 0 or data.get("is_error"):
            raise LLMError(f"Claude Code failed: {str(data.get('result', ''))[:300]}")
        return data
