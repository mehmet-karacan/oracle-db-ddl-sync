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


_ASKPASS_SCRIPT = (
    "#!/bin/sh\n"
    "case \"$1\" in\n"
    "    *Username*) printf '%s\\n' \"$ORACLE_DDL_SYNC_GIT_USERNAME\" ;;\n"
    "    *Password*) printf '%s\\n' \"$ORACLE_DDL_SYNC_GIT_PASSWORD\" ;;\n"
    "esac\n"
)


def _make_askpass_script() -> Path:
    """Writes a static askpass script; the actual username/password are
    never embedded in its text (see sync()). They are instead passed
    through as environment variables at git-invocation time, which is
    exec()'d directly with no shell parsing involved.

    Interpolating a secret into single-quoted shell script text, as an
    earlier version of this function did, is a command-injection hole: any
    secret containing a single quote (') breaks out of the quoting and lets
    its remaining content run as arbitrary shell. Credential values are not
    under this tool's control, so that must never be relied on not to happen.
    """
    fd, path_str = tempfile.mkstemp(prefix="oracle-ddl-sync-askpass-")
    path = Path(path_str)
    with os.fdopen(fd, "w", newline="\n") as fh:
        fh.write(_ASKPASS_SCRIPT)
    path.chmod(stat.S_IRWXU)
    return path


def _verify_remote_matches_config(repo_root: Path, expected_url: str, env: dict[str, str]) -> None:
    """Refuses to push if repo_root's origin isn't the configured repo_url.

    Without this check, a misconfigured --repo-root (pointing at some other
    local git checkout) would silently push DDL into whatever repository
    that checkout's origin happens to be, since the push itself only ever
    references the "origin" remote name, never git_config.repo_url directly.
    """
    result = _run(["git", "remote", "get-url", "origin"], repo_root, env)
    actual_url = result.stdout.strip()
    if actual_url != expected_url:
        raise GitSyncError(
            f"repo_root's origin ({actual_url!r}) does not match the configured "
            f"repo_url ({expected_url!r}); refusing to push DDL into what may be "
            "the wrong repository"
        )


# Report files written into repo_root, mirroring the reporting files the
# original DB Sync Jenkinsfile wrote into its own workspace, so a Jenkinsfile
# post{} block can build the same kind of change-summary email without
# reimplementing git diff parsing. Namespaced so they can never collide with
# the original job's own .db_sync_*.tsv files if both ever share a workspace.
STATUS_FILE = ".oracle_ddl_sync_status.tsv"
NUMSTAT_FILE = ".oracle_ddl_sync_numstat.tsv"
PUSH_STATUS_FILE = ".oracle_ddl_sync_push_status.txt"
COMMIT_FILE = ".oracle_ddl_sync_commit.txt"


def sync(repo_root: Path, git_config: GitConfig, scoped_paths: list[str]) -> str:
    """Stage scoped_paths, commit if there is a diff, and push.

    Returns "NO_CHANGE" or "PUSHED". Raises GitSyncError on failure.
    Caller must have already made repo_root a checkout of git_config.repo_url
    on git_config.branch, with scoped_paths already existing on disk (even
    if empty of tracked content) -- see writer.write_objects.

    As a side effect, writes STATUS_FILE/NUMSTAT_FILE/PUSH_STATUS_FILE/
    COMMIT_FILE into repo_root (never inside scoped_paths, so they are never
    committed) for a caller (e.g. a Jenkinsfile post{} block) to build a
    change-summary report from, without shelling back out to git itself.
    """
    if not git_config.enabled:
        raise GitSyncError("git sync requested but repo_url/username/password not configured")

    askpass = _make_askpass_script()
    env = {
        **os.environ,
        "GIT_ASKPASS": str(askpass),
        "GIT_TERMINAL_PROMPT": "0",
        "ORACLE_DDL_SYNC_GIT_USERNAME": git_config.username,
        "ORACLE_DDL_SYNC_GIT_PASSWORD": git_config.password,
    }
    try:
        _verify_remote_matches_config(repo_root, git_config.repo_url, env)
        # "--" stops git from ever interpreting a scoped_paths entry as an
        # option (e.g. a stray "output_dir" starting with "-" in config).
        _run(["git", "add", "-A", "--", *scoped_paths], repo_root, env)

        diff = subprocess.run(
            ["git", "diff", "--cached", "--quiet"],
            cwd=repo_root,
            env=env,
        )
        if diff.returncode == 0:
            (repo_root / STATUS_FILE).write_text("", encoding="utf-8")
            (repo_root / NUMSTAT_FILE).write_text("", encoding="utf-8")
            (repo_root / PUSH_STATUS_FILE).write_text("NO_CHANGE\n", encoding="utf-8")
            head = _run(["git", "rev-parse", "HEAD"], repo_root, env).stdout
            (repo_root / COMMIT_FILE).write_text(head, encoding="utf-8")
            return "NO_CHANGE"

        status = _run(
            ["git", "diff", "--cached", "--no-renames", "--name-status"], repo_root, env
        )
        (repo_root / STATUS_FILE).write_text(status.stdout, encoding="utf-8")
        numstat = _run(["git", "diff", "--cached", "--no-renames", "--numstat"], repo_root, env)
        (repo_root / NUMSTAT_FILE).write_text(numstat.stdout, encoding="utf-8")

        _run(["git", "commit", "-m", git_config.commit_message], repo_root, env)
        commit_hash = _run(["git", "rev-parse", "HEAD"], repo_root, env).stdout
        (repo_root / COMMIT_FILE).write_text(commit_hash, encoding="utf-8")

        try:
            _run(
                ["git", "-c", "credential.helper=", "push", "origin",
                 f"HEAD:refs/heads/{git_config.branch}"],
                repo_root,
                env,
            )
        except GitSyncError:
            (repo_root / PUSH_STATUS_FILE).write_text("FAILURE\n", encoding="utf-8")
            raise
        (repo_root / PUSH_STATUS_FILE).write_text("SUCCESS\n", encoding="utf-8")
        return "PUSHED"
    finally:
        askpass.unlink(missing_ok=True)
