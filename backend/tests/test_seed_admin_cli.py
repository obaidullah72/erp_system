"""Regression checks for configuration failures before database access."""
import os
from pathlib import Path
import subprocess
import sys

import pytest


BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("command", [
    ["-m", "scripts.seed_admin"],
    ["run.py", "--check-migrations"],
])
@pytest.mark.parametrize("url", [
    "DATABASE_URL=postgresql://mac:private-password@localhost:5432/erp",
    "postgresql+psycopg://mac:private-password@localhost:invalid/erp",
    "postgresql://mac:private-password@localhost:5432/erp",
])
def test_invalid_url_has_safe_error_instead_of_traceback(command, url):
    result = subprocess.run(
        [sys.executable, *command], cwd=BACKEND_DIR,
        env={**os.environ, "ENVIRONMENT": "test", "DATABASE_URL": url,
             "JWT_SECRET_KEY": "isolated-test-signing-key-never-use-in-deployment"},
        capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 1
    assert "database_url" in result.stderr
    assert "Traceback" not in result.stderr
    assert "private-password" not in result.stdout + result.stderr


def test_seed_help_does_not_load_database_configuration():
    result = subprocess.run(
        [sys.executable, "-m", "scripts.seed_admin", "--help"], cwd=BACKEND_DIR,
        env={**os.environ, "ENVIRONMENT": "test", "DATABASE_URL": "invalid", "JWT_SECRET_KEY": ""},
        capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0
    assert "usage:" in result.stdout
