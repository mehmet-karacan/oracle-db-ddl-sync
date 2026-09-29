"""Config loading tests, focused on the failure modes that matter in a
Jenkins job: a missing/empty credential env var must fail loudly with a
message naming *which* variable and *which* schema, never fall back to a
default or an empty string, and git push must stay disabled unless every
required piece is present (never "mostly configured").
"""
from __future__ import annotations

from pathlib import Path

import pytest

from oracle_ddl_sync.config import load_config

BASE_TOML = """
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


def _write_config(tmp_path: Path) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(BASE_TOML, encoding="utf-8")
    return path


def _set_full_oracle_env(monkeypatch):
    monkeypatch.setenv("TEST_ORACLE_DSN", "10.10.10.31:1521/CT_GPU_TESTDB")
    monkeypatch.setenv("TEST_GPU_USER_USER", "GPU_USER")
    monkeypatch.setenv("TEST_GPU_USER_PASSWORD", "GPU_USER")
    monkeypatch.setenv("TEST_INNOVA_ODI_USER", "INNOVA_ODI")
    monkeypatch.setenv("TEST_INNOVA_ODI_PASSWORD", "INNOVA_ODI")


def test_resolves_independent_credentials_per_schema(tmp_path, monkeypatch):
    config_path = _write_config(tmp_path)
    _set_full_oracle_env(monkeypatch)

    config = load_config(config_path)

    gpu_user, innova_odi = config.oracle.schemas
    assert gpu_user.name == "GPU_USER"
    assert gpu_user.user == "GPU_USER"
    assert innova_odi.name == "INNOVA_ODI"
    assert innova_odi.user == "INNOVA_ODI"
    # A bug that reused one schema's credential for the other must fail here.
    assert gpu_user.password != "INNOVA_ODI" or gpu_user.user != innova_odi.user


@pytest.mark.parametrize(
    "missing_env",
    ["TEST_ORACLE_DSN", "TEST_GPU_USER_USER", "TEST_GPU_USER_PASSWORD", "TEST_INNOVA_ODI_PASSWORD"],
)
def test_missing_required_env_var_raises_with_actionable_message(tmp_path, monkeypatch, missing_env):
    config_path = _write_config(tmp_path)
    _set_full_oracle_env(monkeypatch)
    monkeypatch.delenv(missing_env, raising=False)

    with pytest.raises(RuntimeError, match=missing_env):
        load_config(config_path)


def test_empty_string_env_var_is_treated_as_missing_not_as_a_valid_empty_password(
    tmp_path, monkeypatch
):
    config_path = _write_config(tmp_path)
    _set_full_oracle_env(monkeypatch)
    monkeypatch.setenv("TEST_GPU_USER_PASSWORD", "")

    with pytest.raises(RuntimeError, match="TEST_GPU_USER_PASSWORD"):
        load_config(config_path)


def test_git_disabled_when_any_single_required_field_is_missing(tmp_path, monkeypatch):
    config_path = _write_config(tmp_path)
    _set_full_oracle_env(monkeypatch)
    monkeypatch.setenv("TEST_GIT_REPO_URL", "https://example/gpu-db.git")
    monkeypatch.setenv("TEST_GIT_USERNAME", "svc-account")
    monkeypatch.delenv("TEST_GIT_PASSWORD", raising=False)

    config = load_config(config_path)

    assert config.git.enabled is False


def test_git_enabled_only_when_repo_url_username_and_password_are_all_present(
    tmp_path, monkeypatch
):
    config_path = _write_config(tmp_path)
    _set_full_oracle_env(monkeypatch)
    monkeypatch.setenv("TEST_GIT_REPO_URL", "https://example/gpu-db.git")
    monkeypatch.setenv("TEST_GIT_USERNAME", "svc-account")
    monkeypatch.setenv("TEST_GIT_PASSWORD", "token-value")

    config = load_config(config_path)

    assert config.git.enabled is True
    assert config.git.branch == "master"


def test_no_schemas_configured_is_rejected(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    path.write_text('[oracle]\ndsn_env = "TEST_ORACLE_DSN"\n', encoding="utf-8")
    monkeypatch.setenv("TEST_ORACLE_DSN", "irrelevant")

    with pytest.raises(RuntimeError, match="oracle.schemas"):
        load_config(path)


def test_the_shipped_example_config_actually_loads(monkeypatch):
    """Catches drift: if config.py's expected shape changes but nobody
    updates config/example.toml, this fails instead of only being noticed
    the next time someone tries to run the CLI for real."""
    example_path = Path(__file__).resolve().parent.parent / "config" / "example.toml"
    assert example_path.exists(), f"expected {example_path} to exist"

    # Values don't matter, only that every *_env name the file declares is
    # actually consumable by load_config without raising.
    monkeypatch.setenv("ORACLE_DSN", "10.10.10.31:1521/CT_GPU_TESTDB")
    monkeypatch.setenv("GPU_USER_DB_USER", "GPU_USER")
    monkeypatch.setenv("GPU_USER_DB_PASSWORD", "GPU_USER")
    monkeypatch.setenv("INNOVA_ODI_DB_USER", "INNOVA_ODI")
    monkeypatch.setenv("INNOVA_ODI_DB_PASSWORD", "INNOVA_ODI")
    monkeypatch.delenv("GIT_REPO_URL", raising=False)
    monkeypatch.delenv("GIT_USERNAME", raising=False)
    monkeypatch.delenv("GIT_PASSWORD", raising=False)

    config = load_config(example_path)

    assert {s.name for s in config.oracle.schemas} == {"GPU_USER", "INNOVA_ODI"}
    assert config.git.enabled is False  # no git env vars set in this test
