import hashlib
import tempfile
from pathlib import Path

import pytest

from database import db

REAL_DB_PATH = db.DB_PATH


def _real_db_hash():
    """Return a hash of the real database file, or None if it does not exist."""
    if not REAL_DB_PATH.exists():
        return None
    return hashlib.sha256(REAL_DB_PATH.read_bytes()).hexdigest()


REAL_DB_HASH = _real_db_hash()

# Importing app creates and seeds a database, so DB_PATH must change first.
_import_dir = tempfile.TemporaryDirectory()
db.DB_PATH = Path(_import_dir.name) / "import.db"

from app import app as flask_app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def real_db_untouched():
    """Fail the run if any test changed the real database."""
    yield
    assert _real_db_hash() == REAL_DB_HASH, f"Tests modified {REAL_DB_PATH}"


@pytest.fixture
def app(tmp_path, monkeypatch):
    """The Flask app, using a fresh seeded database for each test."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    db.seed_db()
    flask_app.config["TESTING"] = True
    return flask_app
