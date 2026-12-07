import hashlib
import os
from pathlib import Path
import tempfile
import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
REAL_DB_PATH = ROOT_DIR / "aegisflow.db"


def snapshot_file_state(path: Path) -> tuple[bool, int | None, str | None]:
    if not path.exists():
        return False, None, None
    data = path.read_bytes()
    return True, len(data), hashlib.sha256(data).hexdigest()


INITIAL_REAL_DB_STATE = snapshot_file_state(REAL_DB_PATH)

_TEST_TEMP_DIR = None
if "AEGISFLOW_TEST_DATABASE_URL" in os.environ:
    os.environ["DATABASE_URL"] = os.environ["AEGISFLOW_TEST_DATABASE_URL"]
else:
    _TEST_TEMP_DIR = tempfile.TemporaryDirectory(prefix="aegisflow_pytest_")
    temp_db = Path(_TEST_TEMP_DIR.name) / "test_aegisflow.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{temp_db.as_posix()}"

os.environ["DEMO_ADMIN_KEY"] = "test-demo-admin-key-001"
os.environ["AEGIS_ALLOW_EVAL_FLAGS"] = "true"
os.environ["USE_ML_INJECTION"] = "false"

from backend.app.config import settings
from backend.app.database import engine
from backend.app.main import app


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()
    if _TEST_TEMP_DIR is not None:
        _TEST_TEMP_DIR.cleanup()


@pytest.fixture(scope="session")
def admin_headers():
    return {"X-API-Key": settings.DEMO_ADMIN_KEY}
