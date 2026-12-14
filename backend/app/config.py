"""All configuration comes from backend/.env. Nothing else reads the environment."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

REQUIRED = ("GEMINI_API_KEY", "SUPABASE_URL", "SUPABASE_SECRET_KEY", "HR_PASSCODE")


class Settings(BaseSettings):
    """Keys default to empty so the app can start and say which ones are missing."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE, extra="ignore", str_strip_whitespace=True
    )

    llm_provider: Literal["gemini", "claude", "claude_code"] = "gemini"
    gemini_api_key: SecretStr = SecretStr("")
    anthropic_api_key: SecretStr = SecretStr("")
    claude_model: str = "claude-opus-5-5"
    claude_code_path: str = ""  # only if the program is not found by itself
    supabase_url: str = ""
    supabase_secret_key: SecretStr = SecretStr("")
    hr_passcode: SecretStr = SecretStr("")
    groq_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_backup_model: str = "gemini-3.5-flash"
    groq_model: str = "openai/gpt-oss-120b"  # stands in for live replies when Gemini fails

    @field_validator("llm_provider", mode="before")
    @classmethod
    def tidy_provider(cls, name: str) -> str:
        """Accept "Claude" as well as "claude"; a blank line means the default."""
        return name.strip().lower() or "gemini"

    @field_validator("supabase_url")
    @classmethod
    def keep_base_url(cls, url: str) -> str:
        """Supabase also shows this URL with /rest/v1/ on the end; accept both."""
        return url.strip().rstrip("/").removesuffix("/rest/v1")

    def value(self, name: str) -> str:
        field = getattr(self, name.lower())
        raw = field.get_secret_value() if isinstance(field, SecretStr) else field
        return raw.strip()

    def missing_keys(self) -> list[str]:
        required = list(REQUIRED)
        if self.llm_provider == "claude":
            required[required.index("GEMINI_API_KEY")] = "ANTHROPIC_API_KEY"
        elif self.llm_provider == "claude_code":
            required.remove("GEMINI_API_KEY")  # it uses the signed-in program
        return [name for name in required if not self.value(name)]

    @property
    def voice_enabled(self) -> bool:
        return bool(self.value("GROQ_API_KEY"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
