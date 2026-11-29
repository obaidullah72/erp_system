"""Exercise the launcher as a CLI without inheriting developer credentials."""
import os
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url


BACKEND_DIR = Path(__file__).resolve().parents[1]


def run_cli(tmp_path, *args, database_url=None, secret="runner-test-signing-key-never-use-in-deployment"):
    env = {**os.environ, "ENVIRONMENT": "test", "JWT_SECRET_KEY": secret,
           "DATABASE_URL": database_url or "postgresql+psycopg://erp_test@127.0.0.1:1/erp_test"}
    return subprocess.run(
        [sys.executable, str(BACKEND_DIR / "run.py"), *args], cwd=tmp_path,
        env=env, capture_output=True, text=True, timeout=20,
    )


def test_runner_help_needs_no_configuration(tmp_path):
    result = run_cli(tmp_path, "--help", secret="")
    assert result.returncode == 0
    assert "--check-migrations" in result.stdout


def test_runner_reports_invalid_settings_without_secret(tmp_path):
    result = run_cli(tmp_path, "--check-migrations", secret="private-invalid-secret")
    assert result.returncode == 1
    assert "Invalid backend configuration" in result.stderr
    assert "private-invalid-secret" not in result.stderr


def test_runner_reports_unreachable_database_without_credentials(tmp_path):
    result = run_cli(tmp_path, "--check-migrations",
                     database_url="postgresql+psycopg://erp_test:private-db-password@127.0.0.1:1/erp_test")
    assert result.returncode == 1
    assert "Database check or migration failed" in result.stderr
    assert "private-db-password" not in result.stderr


def test_runner_migrates_only_when_requested(database, tmp_path):
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    with database.begin() as connection:
        schema = connection.scalar(text("SELECT current_schema()"))
        config.attributes["connection"] = connection
        command.downgrade(config, "base")
    url = make_url(os.environ["ERP_TEST_DATABASE_URL"]).update_query_dict(
        {"options": f"-csearch_path={schema}"}
    ).render_as_string(hide_password=False)

    result = run_cli(tmp_path, "--check-migrations", database_url=url)
    assert result.returncode == 1
    assert "uninitialized" in result.stdout
    assert "Migrations required" in result.stdout
    # Normal startup also refuses a database with pending migrations.
    result = run_cli(tmp_path, database_url=url)
    assert result.returncode == 1
    with database.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM alembic_version")) == 0

    result = run_cli(tmp_path, "--migrate", "--check-migrations", database_url=url)
    assert result.returncode == 0, result.stderr
    assert "Applying pending migrations" in result.stdout
    assert "up to date" in result.stdout
    with database.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == __import__('alembic.script', fromlist=['ScriptDirectory']).ScriptDirectory.from_config(config).get_current_head()

    result = run_cli(tmp_path, "--migrate", "--check-migrations", database_url=url)
    assert result.returncode == 0, result.stderr
    assert "Applying pending migrations" not in result.stdout

    with database.begin() as connection:
        connection.execute(text("UPDATE alembic_version SET version_num='unknown_revision'"))
    result = run_cli(tmp_path, "--migrate", "--check-migrations", database_url=url)
    assert result.returncode == 1
    assert "Cannot verify the migration chain" in result.stderr


def test_runner_serves_live_and_ready(database, tmp_path):
    with database.connect() as connection:
        schema = connection.scalar(text("SELECT current_schema()"))
    url = make_url(os.environ["ERP_TEST_DATABASE_URL"]).update_query_dict(
        {"options": f"-csearch_path={schema}"}
    ).render_as_string(hide_password=False)
    env = {**os.environ, "ENVIRONMENT": "test", "DATABASE_URL": url,
           "JWT_SECRET_KEY": "runner-test-signing-key-never-use-in-deployment"}
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with (tmp_path / "server.log").open("w+") as log:
        process = subprocess.Popen(
            [sys.executable, str(BACKEND_DIR / "run.py"), "--port", str(port)],
            cwd=tmp_path, env=env, stdout=log, stderr=log,
        )
        try:
            deadline = time.monotonic() + 15
            while True:
                try:
                    with urlopen(f"http://127.0.0.1:{port}/api/v1/health/live", timeout=1) as response:
                        assert response.status == 200
                    break
                except URLError:
                    if process.poll() is not None or time.monotonic() >= deadline:
                        log.seek(0)
                        raise AssertionError(f"Server failed to start: {log.read()}")
                    time.sleep(0.1)
            with urlopen(f"http://127.0.0.1:{port}/api/v1/health/ready", timeout=5) as response:
                assert response.status == 200
                body = json.load(response)
                assert body["status"] == "ok"
                assert body["database"] == "connected"
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
