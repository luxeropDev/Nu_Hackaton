import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect


def test_migrations_create_real_schema(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path}/migrated.db"}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend,
        env=env,
        check=True,
        capture_output=True,
    )
    inspector = inspect(create_engine(env["DATABASE_URL"]))
    tables = set(inspector.get_table_names())
    assert {
        "users",
        "meetings",
        "protocols",
        "sessions",
        "transcript_segments",
        "processing_jobs",
        "audit_logs",
        "action_items",
    } <= tables
    assert "generation" in {
        x["name"] for x in inspector.get_columns("transcript_segments")
    }
    subprocess.run(
        [sys.executable, "-m", "alembic", "check"],
        cwd=backend,
        env=env,
        check=True,
        capture_output=True,
    )
