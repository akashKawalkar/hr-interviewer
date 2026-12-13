"""All configuration comes from backend/.env. Nothing else reads the environment."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

REQUIRED = ("GEMINI_API_KEY", "SUPABASE_URL", "SUPABASE_SECRET_KEY", "HR_PASSCODE")


class Settings(BaseSettings):
    """Keys default to empty so the app can start and say which ones are missing."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE, extra="ignore", str_strip_whitespace=True
    )

    gemini_api_key: SecretStr = SecretStr("")
    supabase_url: str = ""
    supabase_secret_key: SecretStr = SecretStr("")
    hr_passcode: SecretStr = SecretStr("")
    groq_api_key: SecretStr = SecretStr("")

    def value(self, name: str) -> str:
        field = getattr(self, name.lower())
        raw = field.get_secret_value() if isinstance(field, SecretStr) else field
        return raw.strip()

    def missing_keys(self) -> list[str]:
        return [name for name in REQUIRED if not self.value(name)]

    @property
    def voice_enabled(self) -> bool:
        return bool(self.value("GROQ_API_KEY"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
