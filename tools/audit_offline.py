"""Repeatable offline regression/audit with persistent logs and data invariants."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys


PROJECT = Path(__file__).resolve().parents[1]
# A fresh child installs the guard before importing application code or pytest.
# This guards Python sockets, not arbitrary external executables.
CHILD = """
import runpy, socket, sys
from pathlib import Path
def guard(event, args):
    if event in ('socket.connect', 'socket.sendto', 'socket.sendmsg'):
        if getattr(args[0], 'family', None) in (socket.AF_INET, socket.AF_INET6):
            raise PermissionError('Offline audit: network access disabled')
sys.addaudithook(guard)
sys.path.insert(0, str(Path.cwd()))
module = sys.argv[1]
sys.argv = [module] + sys.argv[2:]
runpy.run_module(module, run_name='__main__', alter_sys=True)
"""


def snapshot(storage: Path, database: Path) -> dict:
    files = {}
    for directory in ("research", "verification", "scripts"):
        base = storage / directory
        if base.is_symlink():
            raise ValueError("Storage symlinks are not allowed")
        for path in sorted(base.rglob("*")):
            if path.is_symlink():
                raise ValueError("Storage symlinks are not allowed")
            if path.is_file():
                stat = path.stat()
                files[str(path.relative_to(storage))] = dict(
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    size=stat.st_size, mtime_ns=stat.st_mtime_ns,
                )
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as db:
        schema = db.execute("SELECT name,sql FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
        counts = {name: db.execute('SELECT COUNT(*) FROM "' + name.replace('"', '""') + '"').fetchone()[0]
                  for name, _ in schema}
        usage = db.execute("SELECT * FROM api_usage ORDER BY id").fetchall()
        integrity = db.execute("PRAGMA quick_check").fetchall()
        foreign_key_errors = db.execute("PRAGMA foreign_key_check").fetchall()
        journal_mode = db.execute("PRAGMA journal_mode").fetchone()[0]
    if integrity != [("ok",)] or foreign_key_errors:
        raise ValueError("Database integrity checks failed")
    return dict(files=files, schema=schema, counts=counts, usage=usage,
                integrity=integrity, foreign_key_errors=foreign_key_errors, journal_mode=journal_mode)


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline audit, no approvals or paid API calls")
    parser.add_argument("--research-id", required=True)
    args = parser.parse_args()
    from config.settings import settings
    from engines.verification_pipeline_models import PipelineOptions

    PipelineOptions(research_id=args.research_id)
    logs = settings.logs_dir / ("audit_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ"))
    logs.mkdir(parents=True, exist_ok=False)
    before = snapshot(settings.storage_dir, settings.database_file)
    (logs / "before.json").write_text(json.dumps(before, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    results = []
    code = 0
    try:
        paths = [PROJECT / "main.py"]
        for name in ("bot", "cli", "config", "core", "database", "engines", "prompts", "providers", "tests", "tools"):
            paths.extend(sorted((PROJECT / name).rglob("*.py")))
        for path in paths:
            compile(path.read_bytes(), str(path), "exec")
        results.append(dict(check="syntax", python_files=len(paths), exit_code=0))
        commands = [
            ("regression", "pytest", "tests/", "-q", "--tb=short"),
            ("checkpoints", "tools.check_verification_checkpoints", "--research-id", args.research_id),
            ("report", "tools.check_report_validation", "--research-id", args.research_id),
            ("cli_help", "main", "--help"),
            ("cli_dry_run", "main", "verify", "run", "--research-id", args.research_id, "--dry-run"),
        ]
        for label, module, *params in commands:
            with (logs / (label + ".log")).open("w", encoding="utf-8") as stream:
                process = subprocess.run(
                    [sys.executable, "-B", "-u", "-c", CHILD, module, *params], cwd=PROJECT,
                    stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                    timeout=600,
                )
            results.append(dict(check=label, exit_code=process.returncode))
            print(label, "PASS" if process.returncode == 0 else "FAIL", flush=True)
            if process.returncode:
                code = process.returncode
                break
    except (OSError, ValueError, SyntaxError, subprocess.TimeoutExpired) as exc:
        results.append(dict(check="audit_error", error_type=type(exc).__name__))
        code = 1
    finally:
        try:
            after = snapshot(settings.storage_dir, settings.database_file)
            (logs / "after.json").write_text(json.dumps(after, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            unchanged = before == after
            results.append(dict(check="protected_data_and_usage_unchanged", passed=unchanged))
            if not unchanged:
                code = 1
        except (OSError, ValueError, sqlite3.Error) as exc:
            results.append(dict(check="final_integrity", error_type=type(exc).__name__))
            code = 1
        (logs / "summary.json").write_text(json.dumps(dict(
            exit_code=code, results=results, content_acceptance_evaluated=False,
        ), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Audit logs:", logs)
    return code


if __name__ == "__main__":
    raise SystemExit(main())