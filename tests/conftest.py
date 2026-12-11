import os
import tempfile
from pathlib import Path
import pytest

_workspace = tempfile.TemporaryDirectory()
os.environ.update(ATLAS_DB=str(Path(_workspace.name)/"tests.sqlite3"), AI_BACKEND="test", ATLAS_AUTO_OUTBOX="0")

@pytest.fixture(autouse=True)
def isolate(tmp_path,monkeypatch):
    from app import db
    monkeypatch.setenv("ATLAS_DB",str(tmp_path/"test.sqlite3"))
    db.initialize()
