"""Config loading: TOML structure + environment variable indirection.

No secret ever lives in the TOML file itself; the file only names the
environment variable that carries the secret at run time.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SchemaConfig:
    name: str
    output_dir: str
    user: str
    password: str


@dataclass(frozen=True)
class OracleConfig:
    dsn: str
    schemas: tuple[SchemaConfig, ...]


@dataclass(frozen=True)
class GitConfig:
    repo_url: str | None
    branch: str
    username: str | None
    password: str | None
    commit_message: str

    @property
    def enabled(self) -> bool:
        return bool(self.repo_url and self.username and self.password)


@dataclass(frozen=True)
class Config:
    oracle: OracleConfig
    git: GitConfig


def _env(name: str | None) -> str | None:
    if not name:
        return None
    return os.environ.get(name)


def _require_env(name: str, purpose: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(
            f"Required environment variable '{name}' is not set ({purpose})."
        )
    return value


def load_config(path: str | Path) -> Config:
    raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))

    oracle_raw = raw["oracle"]
    schemas = tuple(
        SchemaConfig(
            name=s["name"],
            output_dir=s["output_dir"],
            user=_require_env(s["user_env"], f"Oracle user for schema {s['name']}"),
            password=_require_env(s["password_env"], f"Oracle password for schema {s['name']}"),
        )
        for s in oracle_raw.get("schemas", [])
    )
    if not schemas:
        raise RuntimeError("config: at least one [[oracle.schemas]] entry is required")

    oracle = OracleConfig(
        dsn=_require_env(oracle_raw["dsn_env"], "Oracle DSN"),
        schemas=schemas,
    )

    git_raw = raw.get("git", {})
    git = GitConfig(
        repo_url=_env(git_raw.get("repo_url_env")),
        branch=git_raw.get("branch", "master"),
        username=_env(git_raw.get("username_env")),
        password=_env(git_raw.get("password_env")),
        commit_message=git_raw.get("commit_message", "DDL sync"),
    )

    return Config(oracle=oracle, git=git)
