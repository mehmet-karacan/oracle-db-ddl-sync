"""Commit and push extracted DDL to the gpu-db repo, if credentials are configured.

Mirrors the safety practice of the original Jenkinsfile: credentials never
touch argv or the remote URL, they are handed to git via GIT_ASKPASS.
"""
from __future__ import annotations

import os
import stat
import subprocess
import tempfile
from pathlib import Path

from .config import GitConfig


class GitSyncError(RuntimeError):
    pass


def _run(cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess:
    result = subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        raise GitSyncError(
            f"git command failed: {' '.join(cmd)}\nstdout: {result.stdout}\nstderr: {result.stderr}"
        )
    return result


def _make_askpass_script(username: str, password: str) -> Path:
    fd, path_str = tempfile.mkstemp(prefix="oracle-ddl-sync-askpass-")
    path = Path(path_str)
    script = (
        "#!/bin/sh\n"
        "case \"$1\" in\n"
        f"    *Username*) printf '%s\\n' '{username}' ;;\n"
        f"    *Password*) printf '%s\\n' '{password}' ;;\n"
        "esac\n"
    )
    with os.fdopen(fd, "w", newline="\n") as fh:
        fh.write(script)
    path.chmod(stat.S_IRWXU)
    return path


def sync(repo_root: Path, git_config: GitConfig, scoped_paths: list[str]) -> str:
    """Stage scoped_paths, commit if there is a diff, and push.

    Returns "NO_CHANGE" or "PUSHED". Raises GitSyncError on failure.
    Caller must have already made repo_root a checkout of git_config.repo_url
    on git_config.branch.
    """
    if not git_config.enabled:
        raise GitSyncError("git sync requested but repo_url/username/password not configured")

    askpass = _make_askpass_script(git_config.username, git_config.password)
    env = {
        **os.environ,
        "GIT_ASKPASS": str(askpass),
        "GIT_TERMINAL_PROMPT": "0",
    }
    try:
        _run(["git", "add", "-A", *scoped_paths], repo_root, env)

        diff = subprocess.run(
            ["git", "diff", "--cached", "--quiet"],
            cwd=repo_root,
            env=env,
        )
        if diff.returncode == 0:
            return "NO_CHANGE"

        _run(["git", "commit", "-m", git_config.commit_message], repo_root, env)
        _run(
            ["git", "-c", "credential.helper=", "push", "origin",
             f"HEAD:refs/heads/{git_config.branch}"],
            repo_root,
            env,
        )
        return "PUSHED"
    finally:
        askpass.unlink(missing_ok=True)
