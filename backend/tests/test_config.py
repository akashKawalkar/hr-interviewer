import pytest

from app.config import Settings


@pytest.mark.parametrize("suffix", ["", "/", "/rest/v1", "/rest/v1/"])
def test_supabase_url_is_reduced_to_its_base(suffix):
    settings = Settings(_env_file=None, supabase_url=f"https://abc.supabase.co{suffix}")
    assert settings.supabase_url == "https://abc.supabase.co"


@pytest.mark.parametrize("raw, expected", [("", "gemini"), (" Claude ", "claude")])
def test_provider_name_is_forgiving(raw, expected):
    assert Settings(_env_file=None, llm_provider=raw).llm_provider == expected
