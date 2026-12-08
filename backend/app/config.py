import json
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")
PROFILES_DIR = Path(__file__).resolve().parent / "profiles"


class Settings:
    APP_NAME: str = "AegisFlow"
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL", f"sqlite:///{(ROOT_DIR / 'aegisflow.db').as_posix()}"
    )
    DEMO_ADMIN_KEY: str = os.getenv("DEMO_ADMIN_KEY", "")
    USE_ML_INJECTION: bool = os.getenv("USE_ML_INJECTION", "false").lower() == "true"
    DETECTOR: str = os.getenv("DETECTOR", "protectai_v2")
    DETECTOR_MODEL_ID: str = os.getenv("DETECTOR_MODEL_ID", "")
    # Initial ML score settings to tune on a dev split only, never on the test split.
    ML_MAX_CONTRIBUTION: int = int(os.getenv("ML_MAX_CONTRIBUTION", "60"))
    ML_MIN_RAW_SCORE: float = float(os.getenv("ML_MIN_RAW_SCORE", "0.0"))
    AEGIS_PROFILE: str = os.getenv("AEGIS_PROFILE", "")
    DEFAULT_HOLD_DELAY_SECONDS: int = int(os.getenv("DEFAULT_HOLD_DELAY_SECONDS", "60"))
    AEGIS_ALLOW_EVAL_FLAGS: bool = os.getenv("AEGIS_ALLOW_EVAL_FLAGS", "false").lower() == "true"
    ALLOWED_ORIGINS: str = os.getenv(
        "ALLOWED_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173"
    )
    MAX_PAYLOAD_BYTES: int = int(os.getenv("MAX_PAYLOAD_BYTES", "65536"))
    MAX_CONTEXT_TEXT_CHARS: int = int(os.getenv("MAX_CONTEXT_TEXT_CHARS", "32768"))
    MAX_BEFORE_STATE_BYTES: int = int(os.getenv("MAX_BEFORE_STATE_BYTES", "65536"))
    MAX_REQUEST_BODY_BYTES: int = int(os.getenv("MAX_REQUEST_BODY_BYTES", "262144"))


settings = Settings()


def parse_allowed_origins(raw: str) -> list[str]:
    """Parse comma-separated CORS origins; wildcards ('*') are never allowed."""
    origins: list[str] = []
    for part in raw.split(","):
        origin = part.strip().rstrip("/")
        if not origin or origin == "*" or "*" in origin:
            continue
        if origin not in origins:
            origins.append(origin)
    return origins


def apply_named_profile(profile_name: str) -> dict:
    """Load a named config profile (e.g. 'v1') from backend/app/profiles/<name>.json."""
    profile_path = PROFILES_DIR / f"{profile_name.strip()}.json"
    if not profile_path.exists():
        raise FileNotFoundError(f"Profile '{profile_name}' not found at {profile_path}")
    data = json.loads(profile_path.read_text(encoding="utf-8"))
    if "ml_max_contribution" in data:
        settings.ML_MAX_CONTRIBUTION = int(data["ml_max_contribution"])
    if "ml_min_raw_score" in data:
        settings.ML_MIN_RAW_SCORE = float(data["ml_min_raw_score"])
    if "detector" in data and data["detector"]:
        settings.DETECTOR = str(data["detector"])
    return data


if settings.AEGIS_PROFILE:
    profile_file = PROFILES_DIR / f"{settings.AEGIS_PROFILE.strip()}.json"
    if profile_file.exists():
        apply_named_profile(settings.AEGIS_PROFILE)
