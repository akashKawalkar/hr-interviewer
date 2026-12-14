"""Speech in and out. The model files are downloaded once by get_models.py."""

from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
MODELS_DIR = BACKEND / "models"
# A recording here (see tts.line_file) is played instead of the generated voice.
RECORDED_DIR = BACKEND / "voice_lines"
# Generated audio of the fixed lines, made when the server starts. Safe to delete.
CACHE_DIR = BACKEND / "voice_cache"
