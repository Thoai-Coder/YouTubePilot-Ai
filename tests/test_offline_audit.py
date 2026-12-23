import sqlite3
import subprocess
import sys

import pytest

from tools.audit_offline import CHILD, PROJECT, snapshot


@pytest.fixture
def audit_storage(tmp_path):
    storage = tmp_path / "storage"
    (storage / "research").mkdir(parents=True)
    (storage / "research" / "test.json").write_text("{}")
    database = storage / "test.db"
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE api_usage(id INTEGER PRIMARY KEY, cost_usd REAL)")
        db.execute("INSERT INTO api_usage VALUES (1, NULL)")
    return storage, database


def test_snapshot_preserves_unknown_cost_and_detects_changes(audit_storage):
    storage, database = audit_storage
    before = snapshot(storage, database)
    assert before["usage"] == [(1, None)]
    assert before == snapshot(storage, database)
    (storage / "research" / "test.json").write_text('{"changed":true}')
    assert snapshot(storage, database) != before
    with sqlite3.connect(database) as db:
        db.execute("INSERT INTO api_usage VALUES (2, NULL)")
    assert snapshot(storage, database)["counts"]["api_usage"] == 2


def test_snapshot_rejects_symlinks(audit_storage):
    storage, database = audit_storage
    (storage / "research" / "alias.json").symlink_to(storage / "research" / "test.json")
    with pytest.raises(ValueError, match="symlinks"):
        snapshot(storage, database)


def test_offline_child_denies_network_before_connect(tmp_path):
    module = tmp_path / "network_probe.py"
    # Localhost connection is denied before any actual network request is made.
    module.write_text("import socket\nsocket.socket().connect(('127.0.0.1', 9))\n")
    child = CHILD.replace("sys.path.insert(0, str(Path.cwd()))",
                          "sys.path.insert(0, " + repr(str(tmp_path)) + ")")
    result = subprocess.run([sys.executable, "-c", child, "network_probe"], cwd=PROJECT,
                            capture_output=True, text=True, timeout=20)
    assert result.returncode != 0
    assert "Offline audit: network access disabled" in result.stderr


def test_audit_cli_requires_explicit_research_id():
    result = subprocess.run([sys.executable, "-m", "tools.audit_offline"], cwd=PROJECT,
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 2
    assert "--research-id" in result.stderr