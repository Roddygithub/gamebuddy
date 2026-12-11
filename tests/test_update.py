"""Self-update: version compare, cached check, update flow with git/install stubbed."""

import json

import pytest

from gamebuddy import __version__, update
from gamebuddy.cli import main


def test_parse_version():
    assert update.parse_version("v0.2.1") == (0, 2, 1)
    assert update.parse_version("1.10") > update.parse_version("1.9.9")
    assert update.parse_version("") == (0,)


def _fake_latest(version):
    return lambda timeout=6.0: {
        "tag": f"v{version}",
        "version": version,
        "url": "u",
        "notes": "",
        "commit": COMMIT,
    }


COMMIT = "0123456789abcdef0123456789abcdef01234567"


def test_check_reports_newer_and_caches(monkeypatch):
    info = update.check_for_update(force=True, fetch=_fake_latest("99.0.0"))
    assert info["available"] and info["latest"] == "99.0.0" and info["installed"] == __version__
    cached = json.loads(update._cache_file().read_text())
    assert cached["latest"] == "99.0.0"

    def boom(timeout=6.0):
        raise AssertionError("network must not be hit within the cache window")

    assert update.check_for_update(fetch=boom)["latest"] == "99.0.0"


def test_check_same_version_not_available():
    info = update.check_for_update(force=True, fetch=_fake_latest(__version__))
    assert not info["available"]


def test_cli_check_exit_codes(monkeypatch, capsys):
    monkeypatch.setattr(update, "fetch_latest", _fake_latest("99.0.0"))
    assert main(["update", "--check"]) == 10
    assert "99.0.0" in capsys.readouterr().out
    monkeypatch.setattr(update, "fetch_latest", _fake_latest(__version__))
    assert main(["update", "--check"]) == 0


def test_run_update_flow(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(update, "fetch_latest", _fake_latest("99.0.0"))
    monkeypatch.setattr(update.shutil, "which", lambda name: "/usr/bin/git")
    monkeypatch.setattr(update, "source_dir", lambda: tmp_path / "src")
    monkeypatch.setattr(update, "_restart_widget", lambda log=print: calls.append("restart"))

    def fake_git(*args, cwd):
        calls.append(("git", args[0], args[-1]))
        if args[0] == "clone":
            (tmp_path / "src" / ".git").mkdir(parents=True)
        if args[0] == "rev-parse":
            return COMMIT + "\n"
        return ""

    monkeypatch.setattr(update, "_git", fake_git)

    class Proc:
        returncode = 0

    monkeypatch.setattr(
        update.subprocess, "run", lambda *a, **k: calls.append(("install", a[0][-1])) or Proc()
    )
    assert update.run_update(log=lambda *_: None) == 0
    assert ("git", "clone") in [(c[0], c[1]) for c in calls]
    assert "restart" in calls
    assert any(c[0] == "install" and c[1].endswith("install.sh") for c in calls if isinstance(c, tuple))
    # The fetched ref and the fresh worktree are pinned to the authenticated
    # commit, never the mutable tag.
    assert ("git", "fetch", COMMIT) in calls
    assert ("git", "worktree", COMMIT) in calls


def test_run_update_refuses_unverified_commit(monkeypatch, tmp_path):
    monkeypatch.setattr(
        update,
        "fetch_latest",
        lambda timeout=6.0: {"tag": "v99.0.0", "version": "99.0.0", "url": "u", "notes": "", "commit": ""},
    )
    monkeypatch.setattr(update.shutil, "which", lambda name: "/usr/bin/git")
    monkeypatch.setattr(update, "source_dir", lambda: tmp_path / "src")
    with pytest.raises(update.UpdateError, match="cannot verify an immutable commit"):
        update.run_update(log=lambda *_: None)


def test_run_update_rejects_checkout_mismatch(monkeypatch, tmp_path):
    (tmp_path / "src" / ".git").mkdir(parents=True)
    monkeypatch.setattr(update, "fetch_latest", _fake_latest("99.0.0"))
    monkeypatch.setattr(update.shutil, "which", lambda name: "/usr/bin/git")
    monkeypatch.setattr(update, "source_dir", lambda: tmp_path / "src")
    monkeypatch.setattr(update, "_git", lambda *args, cwd: "deadbeef\n" if args[0] == "rev-parse" else "")
    ran = []
    monkeypatch.setattr(update.subprocess, "run", lambda *a, **k: ran.append(a))
    with pytest.raises(update.UpdateError, match="checkout mismatch"):
        update.run_update(log=lambda *_: None)
    assert ran == []


def test_run_update_noop_when_current(monkeypatch):
    monkeypatch.setattr(update, "fetch_latest", _fake_latest(__version__))
    monkeypatch.setattr(update.shutil, "which", lambda name: "/usr/bin/git")
    assert update.run_update(only_if_available=True, log=lambda *_: None) == 0


def test_run_update_requires_git(monkeypatch):
    monkeypatch.setattr(update.shutil, "which", lambda name: None)
    with pytest.raises(update.UpdateError):
        update.run_update()


def test_update_preserves_non_git_source(monkeypatch, tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    valuable = source / "notes.txt"
    valuable.write_text("keep me")
    monkeypatch.setattr(update, "fetch_latest", _fake_latest("99.0.0"))
    monkeypatch.setattr(update.shutil, "which", lambda name: "/usr/bin/git")
    monkeypatch.setattr(update, "source_dir", lambda: source)
    with pytest.raises(update.UpdateError, match="refusing to replace"):
        update.run_update(log=lambda *_: None)
    assert valuable.read_text() == "keep me"


def test_update_recognizes_worktree(monkeypatch, tmp_path):
    (tmp_path / ".git").write_text("gitdir: /some/worktree")
    calls = []

    def fake_git(*args, **kw):
        calls.append(args)
        return COMMIT + "\n" if args[0] == "rev-parse" else ""

    monkeypatch.setattr(update, "fetch_latest", _fake_latest("99.0.0"))
    monkeypatch.setattr(update.shutil, "which", lambda name: "/usr/bin/git")
    monkeypatch.setattr(update, "source_dir", lambda: tmp_path)
    monkeypatch.setattr(update, "_git", fake_git)
    monkeypatch.setattr(update, "_restart_widget", lambda log: None)
    monkeypatch.setattr(update.subprocess, "run", lambda *a, **kw: type("Proc", (), {"returncode": 0})())
    assert update.run_update(log=lambda *_: None) == 0
    assert [c[0] for c in calls[:3]] == ["fetch", "worktree", "rev-parse"]
    assert calls[0][-1] == COMMIT
    assert calls[1][-1] == COMMIT
    # The throwaway worktree is removed once install.sh has run.
    assert calls[3][0] == "worktree" and calls[3][1] == "remove"


def test_run_update_installs_from_fresh_checkout(monkeypatch, tmp_path):
    """A dirty working tree must never reach install.sh.

    The installer and its build inputs come from a throwaway worktree of the
    exact verified commit, so uncommitted local edits cannot be executed.
    """
    source = tmp_path / "src"
    (source / ".git").mkdir(parents=True)
    (source / "install.sh").write_text("echo local edit")
    (source / "tracked.py").write_text("local edit")

    monkeypatch.setattr(update, "fetch_latest", _fake_latest("99.0.0"))
    monkeypatch.setattr(update.shutil, "which", lambda name: "/usr/bin/git")
    monkeypatch.setattr(update, "source_dir", lambda: source)
    monkeypatch.setattr(update, "_restart_widget", lambda log=print: None)

    worktrees = []

    def fake_git(*args, cwd):
        if args[0] == "worktree" and args[1] == "add":
            path = update.Path(args[-2])
            path.mkdir(parents=True)
            (path / "install.sh").write_text("#!/bin/sh\n")
            worktrees.append(path)
        if args[0] == "rev-parse":
            return COMMIT + "\n"
        return ""

    monkeypatch.setattr(update, "_git", fake_git)

    installed = []

    class Proc:
        returncode = 0

    def fake_run(argv, **kwargs):
        installed.append((update.Path(argv[-1]), update.Path(kwargs["cwd"])))
        return Proc()

    monkeypatch.setattr(update.subprocess, "run", fake_run)
    assert update.run_update(log=lambda *_: None) == 0

    assert worktrees, "the updater must materialize a fresh checkout"
    assert installed, "install.sh must run"
    for script, cwd in installed:
        assert script.name == "install.sh"
        assert cwd == worktrees[0], "the installer must run from the fresh worktree"
        assert cwd != source, "the installer must never run from the working tree"
    # install.sh records the directory it ran from; the canonical checkout is
    # restored so the next update fetches into the same clone.
    marker = update.data_dir() / "source_dir"
    assert marker.read_text().strip() == str(source)
