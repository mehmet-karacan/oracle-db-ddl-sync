"""git_sync tests against a real local git repo (a bare "remote" + a working
checkout), not mocked subprocess calls -- the whole point of this module is
correct git plumbing, so a fake git would just test our assumptions about
git instead of git's actual behavior.

Security-sensitive behavior (credentials never touching argv, cleanup on
failure) is verified with a thin spy around the real subprocess calls.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from oracle_ddl_sync import git_sync
from oracle_ddl_sync.config import GitConfig
from oracle_ddl_sync.git_sync import GitSyncError, sync


def _git(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    )


def _rev_parse(cwd: Path) -> str:
    return _git("rev-parse", "HEAD", cwd=cwd).stdout.strip()


@pytest.fixture
def repo_pair(tmp_path: Path) -> tuple[Path, Path, str]:
    """A bare 'remote' repo plus a working checkout with one seed commit,
    already pushed, so `sync()` always has a real HEAD/branch to work from.
    """
    remote = tmp_path / "remote.git"
    checkout = tmp_path / "checkout"
    _git("init", "--bare", str(remote), cwd=tmp_path)
    _git("clone", str(remote), str(checkout), cwd=tmp_path)
    _git("config", "user.email", "test@example.com", cwd=checkout)
    _git("config", "user.name", "Test User", cwd=checkout)

    (checkout / "README.md").write_text("seed\n", encoding="utf-8")
    _git("add", "README.md", cwd=checkout)
    _git("commit", "-m", "seed", cwd=checkout)

    branch = _git("branch", "--show-current", cwd=checkout).stdout.strip()
    _git("push", "origin", f"HEAD:refs/heads/{branch}", cwd=checkout)

    return remote, checkout, branch


def _git_config(remote: Path, branch: str, message: str = "DDL sync") -> GitConfig:
    return GitConfig(
        repo_url=str(remote),
        branch=branch,
        username="svc-account",
        password="does-not-matter-for-local-file-transport",
        commit_message=message,
    )


def test_no_change_returns_no_change_and_creates_no_new_commit(repo_pair):
    remote, checkout, branch = repo_pair
    # scoped_paths are expected to already exist (writer.write_objects
    # guarantees this in real usage, even for an empty schema).
    (checkout / "gpu_user").mkdir()
    before = _rev_parse(checkout)

    result = sync(checkout, _git_config(remote, branch), ["gpu_user"])

    assert result == "NO_CHANGE"
    assert _rev_parse(checkout) == before
    assert (checkout / git_sync.STATUS_FILE).read_text(encoding="utf-8") == ""
    assert (checkout / git_sync.NUMSTAT_FILE).read_text(encoding="utf-8") == ""
    assert (checkout / git_sync.PUSH_STATUS_FILE).read_text(encoding="utf-8").strip() == "NO_CHANGE"
    assert (checkout / git_sync.COMMIT_FILE).read_text(encoding="utf-8").strip() == before


def test_pushed_writes_status_numstat_commit_and_success_report_files(repo_pair):
    remote, checkout, branch = repo_pair
    (checkout / "gpu_user" / "Tables").mkdir(parents=True)
    (checkout / "gpu_user" / "Tables" / "T.sql").write_text(
        "CREATE TABLE T (\r\n    ID NUMBER\r\n);\r\n", encoding="utf-8"
    )

    sync(checkout, _git_config(remote, branch), ["gpu_user"])

    status_text = (checkout / git_sync.STATUS_FILE).read_text(encoding="utf-8")
    assert "A\tgpu_user/Tables/T.sql" in status_text

    numstat_text = (checkout / git_sync.NUMSTAT_FILE).read_text(encoding="utf-8")
    assert "gpu_user/Tables/T.sql" in numstat_text

    assert (checkout / git_sync.PUSH_STATUS_FILE).read_text(encoding="utf-8").strip() == "SUCCESS"

    commit_hash = (checkout / git_sync.COMMIT_FILE).read_text(encoding="utf-8").strip()
    assert commit_hash == _rev_parse(checkout)


def test_failed_push_still_writes_failure_status_before_raising(repo_pair, monkeypatch):
    remote, checkout, branch = repo_pair
    (checkout / "gpu_user").mkdir()
    (checkout / "gpu_user" / "T.sql").write_text("x\r\n", encoding="utf-8")

    real_run_fn = git_sync._run

    def push_fails(cmd, cwd, env):
        if "push" in cmd:
            raise GitSyncError("simulated push failure")
        return real_run_fn(cmd, cwd, env)

    monkeypatch.setattr(git_sync, "_run", push_fails)

    with pytest.raises(GitSyncError, match="simulated push failure"):
        sync(checkout, _git_config(remote, branch), ["gpu_user"])

    assert (checkout / git_sync.PUSH_STATUS_FILE).read_text(encoding="utf-8").strip() == "FAILURE"
    # A local commit still exists even though the push failed -- the commit
    # file must reflect that real local commit, not be left stale/missing.
    assert (checkout / git_sync.COMMIT_FILE).read_text(encoding="utf-8").strip() == _rev_parse(checkout)


def test_new_file_in_scoped_path_is_committed_and_pushed_to_the_remote(repo_pair):
    remote, checkout, branch = repo_pair
    (checkout / "gpu_user" / "Tables").mkdir(parents=True)
    (checkout / "gpu_user" / "Tables" / "T.sql").write_text(
        "CREATE TABLE T (ID NUMBER);\r\n", encoding="utf-8"
    )

    result = sync(checkout, _git_config(remote, branch, "DDL sync test message"), ["gpu_user"])

    assert result == "PUSHED"
    local_subject = _git("log", "-1", "--format=%s", cwd=checkout).stdout.strip()
    assert local_subject == "DDL sync test message"

    # The push must actually be visible on the bare remote, not just local.
    remote_subject = subprocess.run(
        ["git", f"--git-dir={remote}", "log", f"refs/heads/{branch}", "-1", "--format=%s"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert remote_subject == "DDL sync test message"


def test_only_files_under_scoped_paths_are_committed(repo_pair):
    remote, checkout, branch = repo_pair
    (checkout / "gpu_user").mkdir()
    (checkout / "gpu_user" / "T.sql").write_text("in scope\r\n", encoding="utf-8")
    (checkout / "unrelated.txt").write_text("must never be committed by this job\r\n", encoding="utf-8")

    result = sync(checkout, _git_config(remote, branch), ["gpu_user"])

    assert result == "PUSHED"
    committed_files = _git("show", "--name-only", "--format=", "HEAD", cwd=checkout).stdout
    committed_files = committed_files.replace("\\", "/")
    assert "gpu_user/T.sql" in committed_files
    assert "unrelated.txt" not in committed_files

    status = _git("status", "--porcelain", cwd=checkout).stdout
    assert "unrelated.txt" in status  # still sitting there, untouched


def test_raises_when_git_is_not_enabled_and_never_touches_the_filesystem(tmp_path):
    incomplete = GitConfig(
        repo_url="https://example.invalid/gpu-db.git",
        branch="master",
        username=None,
        password=None,
        commit_message="irrelevant",
    )

    with pytest.raises(GitSyncError, match="not configured"):
        sync(tmp_path / "this-path-does-not-even-exist", incomplete, ["gpu_user"])


def test_credentials_never_appear_in_any_git_argv(repo_pair, monkeypatch):
    remote, checkout, branch = repo_pair
    (checkout / "gpu_user").mkdir()
    (checkout / "gpu_user" / "T.sql").write_text("x\r\n", encoding="utf-8")

    recorded_argv: list[list[str]] = []
    real_run = git_sync.subprocess.run

    def spy_run(cmd, *args, **kwargs):
        recorded_argv.append(list(cmd))
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(git_sync.subprocess, "run", spy_run)

    secret_password = "S3cr3t-Token-Value-Should-Never-Leak"
    config = GitConfig(
        repo_url=str(remote), branch=branch, username="svc-account",
        password=secret_password, commit_message="msg",
    )

    sync(checkout, config, ["gpu_user"])

    assert recorded_argv, "expected at least one git invocation"
    for cmd in recorded_argv:
        assert secret_password not in cmd
        assert not any(secret_password in arg for arg in cmd)


def test_credentials_containing_a_single_quote_do_not_break_out_of_the_askpass_script(
    repo_pair, monkeypatch
):
    # Regression test for a command-injection hole: an earlier version of
    # _make_askpass_script() interpolated username/password directly into
    # single-quoted shell script text. A password containing a single quote
    # would break out of the quoting and let the remainder execute as shell.
    remote, checkout, branch = repo_pair
    (checkout / "gpu_user").mkdir()
    (checkout / "gpu_user" / "T.sql").write_text("x\r\n", encoding="utf-8")

    captured_envs: list[dict] = []
    real_run = git_sync.subprocess.run

    def spy_run(cmd, *args, **kwargs):
        if "env" in kwargs:
            captured_envs.append(kwargs["env"])
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(git_sync.subprocess, "run", spy_run)

    created_scripts: list[Path] = []
    real_make_askpass = git_sync._make_askpass_script

    def spy_make_askpass():
        path = real_make_askpass()
        created_scripts.append(path)
        return path

    monkeypatch.setattr(git_sync, "_make_askpass_script", spy_make_askpass)

    malicious_password = "innocent'; touch /tmp/pwned; echo '"
    config = GitConfig(
        repo_url=str(remote), branch=branch, username="svc-account",
        password=malicious_password, commit_message="msg",
    )

    result = sync(checkout, config, ["gpu_user"])

    assert result == "PUSHED"  # the operation itself must still succeed
    assert created_scripts
    # The script's own text must be static and never contain the secret,
    # regardless of what characters the secret contains.
    script_text = created_scripts[0].read_text(encoding="utf-8") if created_scripts[0].exists() else ""
    assert malicious_password not in script_text
    assert "touch /tmp/pwned" not in script_text
    # The credential must instead travel as an environment variable value,
    # passed straight through subprocess with no shell parsing involved.
    assert any(
        env.get("ORACLE_DDL_SYNC_GIT_PASSWORD") == malicious_password for env in captured_envs
    )


def test_askpass_script_is_removed_even_when_the_commit_step_fails(repo_pair, monkeypatch):
    remote, checkout, branch = repo_pair
    (checkout / "gpu_user").mkdir()
    (checkout / "gpu_user" / "T.sql").write_text("x\r\n", encoding="utf-8")

    created_scripts: list[Path] = []
    real_make_askpass = git_sync._make_askpass_script

    def spy_make_askpass():
        path = real_make_askpass()
        created_scripts.append(path)
        return path

    monkeypatch.setattr(git_sync, "_make_askpass_script", spy_make_askpass)

    real_run_fn = git_sync._run

    def failing_run(cmd, cwd, env):
        if cmd[:2] == ["git", "commit"]:
            raise GitSyncError("simulated commit failure")
        return real_run_fn(cmd, cwd, env)

    monkeypatch.setattr(git_sync, "_run", failing_run)

    with pytest.raises(GitSyncError, match="simulated commit failure"):
        sync(checkout, _git_config(remote, branch), ["gpu_user"])

    assert created_scripts, "askpass script was never created"
    assert not created_scripts[0].exists(), "askpass script must be cleaned up even on failure"


def test_refuses_to_push_when_origin_does_not_match_configured_repo_url(repo_pair):
    remote, checkout, branch = repo_pair
    (checkout / "gpu_user").mkdir()
    (checkout / "gpu_user" / "T.sql").write_text("x\r\n", encoding="utf-8")
    # repo_url deliberately doesn't match the checkout's real origin
    # (a stand-in for --repo-root accidentally pointing at the wrong checkout).
    mismatched_config = _git_config(Path("/completely/different/repo.git"), branch)

    with pytest.raises(GitSyncError, match="does not match the configured repo_url"):
        sync(checkout, mismatched_config, ["gpu_user"])

    # Nothing must have been staged or committed before the check failed.
    status = _git("status", "--porcelain", cwd=checkout).stdout
    assert "?? gpu_user/" in status  # still entirely untracked, never added


def test_push_rejected_by_remote_reports_real_git_stderr(repo_pair):
    remote, checkout, branch = repo_pair

    # Diverge the remote from under the checkout: clone it separately,
    # commit there, and push, so the checkout's next push is a genuine
    # non-fast-forward rejection -- real git error output, not simulated.
    other_clone = checkout.parent / "other-clone"
    _git("clone", str(remote), str(other_clone), cwd=checkout.parent)
    _git("config", "user.email", "other@example.com", cwd=other_clone)
    _git("config", "user.name", "Other", cwd=other_clone)
    (other_clone / "diverged.txt").write_text("diverged\r\n", encoding="utf-8")
    _git("add", "diverged.txt", cwd=other_clone)
    _git("commit", "-m", "diverging commit", cwd=other_clone)
    _git("push", "origin", f"HEAD:refs/heads/{branch}", cwd=other_clone)

    (checkout / "gpu_user").mkdir()
    (checkout / "gpu_user" / "T.sql").write_text("x\r\n", encoding="utf-8")

    with pytest.raises(GitSyncError) as exc_info:
        sync(checkout, _git_config(remote, branch), ["gpu_user"])

    message = str(exc_info.value)
    assert "git command failed" in message
    assert "stderr" in message
