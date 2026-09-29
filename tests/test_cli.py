"""CLI orchestration tests.

Oracle extraction and git plumbing are each already exercised by their own
test modules (test_oracle_client.py, test_git_sync.py); here the connection
and git_sync entry points are stubbed out so these tests isolate exactly
what cli.run()/main() are responsible for: wiring schemas to output dirs,
never leaking a connection on error, and only calling git_sync when it's
actually configured.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from oracle_ddl_sync import cli
from oracle_ddl_sync.oracle_client import DdlObject

FULL_CONFIG_TOML = """
[oracle]
dsn_env = "TEST_ORACLE_DSN"

[[oracle.schemas]]
name = "GPU_USER"
output_dir = "gpu_user"
user_env = "TEST_GPU_USER_USER"
password_env = "TEST_GPU_USER_PASSWORD"

[[oracle.schemas]]
name = "INNOVA_ODI"
output_dir = "innova_odi"
user_env = "TEST_INNOVA_ODI_USER"
password_env = "TEST_INNOVA_ODI_PASSWORD"

[git]
repo_url_env = "TEST_GIT_REPO_URL"
branch = "master"
username_env = "TEST_GIT_USERNAME"
password_env = "TEST_GIT_PASSWORD"
commit_message = "DDL sync"
"""


class _FakeConnection:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


def _write_config(tmp_path: Path) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(FULL_CONFIG_TOML, encoding="utf-8")
    return path


def _set_oracle_env(monkeypatch):
    monkeypatch.setenv("TEST_ORACLE_DSN", "10.10.10.31:1521/CT_GPU_TESTDB")
    monkeypatch.setenv("TEST_GPU_USER_USER", "GPU_USER")
    monkeypatch.setenv("TEST_GPU_USER_PASSWORD", "GPU_USER")
    monkeypatch.setenv("TEST_INNOVA_ODI_USER", "INNOVA_ODI")
    monkeypatch.setenv("TEST_INNOVA_ODI_PASSWORD", "INNOVA_ODI")


def _set_git_env(monkeypatch):
    monkeypatch.setenv("TEST_GIT_REPO_URL", "https://example.invalid/gpu-db.git")
    monkeypatch.setenv("TEST_GIT_USERNAME", "svc-account")
    monkeypatch.setenv("TEST_GIT_PASSWORD", "token-value")


def test_run_extracts_and_writes_every_configured_schema_then_pushes(tmp_path, monkeypatch):
    _set_oracle_env(monkeypatch)
    _set_git_env(monkeypatch)
    config_path = _write_config(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    connections: list[tuple[str, str, str, _FakeConnection]] = []

    def fake_connect(dsn, user, password):
        conn = _FakeConnection()
        connections.append((dsn, user, password, conn))
        return conn

    def fake_extract(connection, schema):
        return [DdlObject(schema, "TABLE", "T", f"CREATE TABLE T (X NUMBER); -- {schema}")]

    sync_calls = []

    def fake_sync(root, git_config, scoped_paths):
        sync_calls.append((root, git_config, list(scoped_paths)))
        return "PUSHED"

    monkeypatch.setattr(cli.oracle_client, "connect", fake_connect)
    monkeypatch.setattr(cli.oracle_client, "extract_schema_ddl", fake_extract)
    monkeypatch.setattr(cli.git_sync, "sync", fake_sync)

    exit_code = cli.run(str(config_path), str(repo_root))

    assert exit_code == 0
    assert (repo_root / "gpu_user" / "Tables" / "T.sql").exists()
    assert (repo_root / "innova_odi" / "Tables" / "T.sql").exists()

    # Each schema must connect with ITS OWN credentials, not the other's.
    users_by_dsn = {user for _, user, _, _ in connections}
    assert users_by_dsn == {"GPU_USER", "INNOVA_ODI"}
    assert all(conn.closed for *_rest, conn in connections)

    assert len(sync_calls) == 1
    _, _, scoped_paths = sync_calls[0]
    assert set(scoped_paths) == {"gpu_user", "innova_odi"}


def test_run_skips_git_sync_entirely_when_git_is_not_configured(tmp_path, monkeypatch):
    _set_oracle_env(monkeypatch)
    # Deliberately no git env vars set -> config.git.enabled is False.
    config_path = _write_config(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    monkeypatch.setattr(cli.oracle_client, "connect", lambda dsn, user, password: _FakeConnection())
    monkeypatch.setattr(
        cli.oracle_client, "extract_schema_ddl",
        lambda connection, schema: [DdlObject(schema, "TABLE", "T", "CREATE TABLE T (X NUMBER);")],
    )

    def must_not_be_called(*args, **kwargs):
        raise AssertionError("git_sync.sync must not run when git is not configured")

    monkeypatch.setattr(cli.git_sync, "sync", must_not_be_called)

    exit_code = cli.run(str(config_path), str(repo_root))

    assert exit_code == 0
    assert (repo_root / "gpu_user" / "Tables" / "T.sql").exists()


def test_connection_is_closed_even_when_extraction_raises(tmp_path, monkeypatch):
    _set_oracle_env(monkeypatch)
    config_path = _write_config(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    conn = _FakeConnection()
    monkeypatch.setattr(cli.oracle_client, "connect", lambda dsn, user, password: conn)

    def failing_extract(connection, schema):
        raise RuntimeError("simulated ORA-12541: TNS:no listener")

    monkeypatch.setattr(cli.oracle_client, "extract_schema_ddl", failing_extract)

    with pytest.raises(RuntimeError, match="ORA-12541"):
        cli.run(str(config_path), str(repo_root))

    assert conn.closed is True


def test_second_schemas_connection_is_still_closed_if_the_first_schema_fails(tmp_path, monkeypatch):
    _set_oracle_env(monkeypatch)
    config_path = _write_config(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    connections: list[_FakeConnection] = []

    def fake_connect(dsn, user, password):
        conn = _FakeConnection()
        connections.append(conn)
        return conn

    call_count = {"n": 0}

    def extract_fails_on_first_schema_only(connection, schema):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise RuntimeError("simulated failure on first schema")
        return [DdlObject(schema, "TABLE", "T", "CREATE TABLE T (X NUMBER);")]

    monkeypatch.setattr(cli.oracle_client, "connect", fake_connect)
    monkeypatch.setattr(cli.oracle_client, "extract_schema_ddl", extract_fails_on_first_schema_only)

    with pytest.raises(RuntimeError, match="simulated failure on first schema"):
        cli.run(str(config_path), str(repo_root))

    # run() does not catch per-schema errors and continue -- it stops at the
    # first failure. Only the one connection actually opened must be closed;
    # the second schema is never reached.
    assert len(connections) == 1
    assert connections[0].closed is True


def test_main_prints_a_clean_error_and_returns_1_instead_of_a_traceback(tmp_path, capsys):
    missing_config = tmp_path / "does-not-exist.toml"

    exit_code = cli.main(["--config", str(missing_config), "--repo-root", str(tmp_path)])

    assert exit_code == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("error:")
    assert "Traceback" not in captured.err


def test_main_returns_0_on_success(tmp_path, monkeypatch):
    _set_oracle_env(monkeypatch)
    config_path = _write_config(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    monkeypatch.setattr(cli.oracle_client, "connect", lambda dsn, user, password: _FakeConnection())
    monkeypatch.setattr(cli.oracle_client, "extract_schema_ddl", lambda connection, schema: [])

    exit_code = cli.main(["--config", str(config_path), "--repo-root", str(repo_root)])

    assert exit_code == 0


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--config", "x.toml"],
        ["--repo-root", "/tmp/x"],
    ],
)
def test_main_requires_both_config_and_repo_root(argv):
    with pytest.raises(SystemExit):
        cli.main(argv)
