import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    """Copy of the real DB in tmp_path; DB_NAME is relative, so chdir there."""
    db_path = tmp_path / "nswitchex_normalized.db"
    shutil.copy(ROOT / "nswitchex_normalized.db", db_path)
    monkeypatch.chdir(tmp_path)
    return db_path
