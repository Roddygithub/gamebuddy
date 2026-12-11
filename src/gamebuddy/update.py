"""Self-update: check GitHub releases, pull the tagged source and re-run install.sh.

Policy lives in `general.auto_update`:
  off    — never check
  notify — check once a day, show a bubble in the widget (default)
  auto   — the daily systemd timer installs new releases by itself
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

from gamebuddy import __version__
from gamebuddy.paths import cache_dir, data_dir

REPO = "Roddygithub/gamebuddy"
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases/latest"
TAGS_API = f"https://api.github.com/repos/{REPO}/tags"
GIT_REF_API = f"https://api.github.com/repos/{REPO}/git/ref/tags"
GIT_TAG_API = f"https://api.github.com/repos/{REPO}/git/tags"
GIT_URL = f"https://github.com/{REPO}.git"
CHECK_INTERVAL_S = 24 * 3600
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


class UpdateError(RuntimeError):
    pass


def parse_version(text: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", text or "")
    return tuple(int(n) for n in nums[:3]) or (0,)


def fetch_latest(timeout: float = 6.0) -> dict:
    """Return {'tag', 'version', 'url', 'notes', 'commit'} for the latest release.

    ``commit`` is the immutable SHA the tag resolves to at check time. The
    updater fetches and checks out that commit, so moving or replacing a tag
    cannot swap the code that gets installed.
    """
    headers = {"Accept": "application/vnd.github+json", "User-Agent": f"gamebuddy/{__version__}"}
    resp = httpx.get(RELEASES_API, headers=headers, timeout=timeout, follow_redirects=True)
    if resp.status_code == 404:  # no release yet → fall back to tags
        tags_resp = httpx.get(TAGS_API, headers=headers, timeout=timeout, follow_redirects=True)
        tags_resp.raise_for_status()
        tags = tags_resp.json()
        if not tags:
            raise UpdateError("no releases or tags")
        tag = tags[0]["name"]
        commit = (tags[0].get("commit") or {}).get("sha", "")
        return {
            "tag": tag,
            "version": tag.lstrip("v"),
            "url": f"https://github.com/{REPO}",
            "notes": "",
            "commit": commit,
        }
    resp.raise_for_status()
    data = resp.json()
    tag = data["tag_name"]
    return {
        "tag": tag,
        "version": tag.lstrip("v"),
        "url": data.get("html_url", f"https://github.com/{REPO}/releases"),
        "notes": data.get("body") or "",
        "commit": _resolve_commit(tag, headers, timeout),
    }


def _resolve_commit(tag: str, headers: dict, timeout: float) -> str:
    """Peel a tag down to its commit SHA (annotated tags included).

    Returns "" when the API cannot answer; ``run_update`` then refuses to
    install anything rather than fall back to the mutable tag name.
    """
    try:
        ref = httpx.get(f"{GIT_REF_API}/{tag}", headers=headers, timeout=timeout, follow_redirects=True)
        ref.raise_for_status()
        obj = ref.json().get("object") or {}
        if obj.get("type") == "commit" and obj.get("sha"):
            return str(obj["sha"])
        if obj.get("type") == "tag" and obj.get("sha"):
            peeled = httpx.get(
                f"{GIT_TAG_API}/{obj['sha']}", headers=headers, timeout=timeout, follow_redirects=True
            )
            peeled.raise_for_status()
            target = peeled.json().get("object") or {}
            if target.get("type") == "commit" and target.get("sha"):
                return str(target["sha"])
    except (httpx.HTTPError, ValueError):
        return ""
    return ""


def _cache_file() -> Path:
    return cache_dir() / "update-check.json"


def check_for_update(force: bool = False, fetch=None) -> dict:
    """Cached daily check. Returns {'installed', 'latest', 'available', 'url', 'checked_at'}."""
    fetch = fetch or fetch_latest
    cache = _cache_file()
    now = time.time()
    if not force and cache.is_file():
        try:
            cached = json.loads(cache.read_text())
            if (
                now - cached.get("checked_at", 0) < CHECK_INTERVAL_S
                and cached.get("installed") == __version__
            ):
                return cached
        except (OSError, ValueError):
            pass
    latest = fetch()
    result = {
        "installed": __version__,
        "latest": latest["version"],
        "tag": latest["tag"],
        "commit": latest.get("commit", ""),
        "url": latest["url"],
        "available": parse_version(latest["version"]) > parse_version(__version__),
        "checked_at": now,
    }
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(result))
    except OSError:
        pass
    return result


def source_dir() -> Path:
    """Where install.sh was run from (recorded by install.sh), else a clone we manage."""
    marker = data_dir() / "source_dir"
    if marker.is_file():
        recorded = Path(marker.read_text().strip())
        if (recorded / "install.sh").is_file():
            return recorded
    return data_dir() / "src"


def _git(*args: str, cwd: Path) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise UpdateError(f"git {args[0]} failed: {proc.stderr.strip()[-300:]}")
    return proc.stdout


def _fresh_checkout(src: Path, commit: str) -> Path:
    """Materialize the exact commit in a throwaway worktree.

    A detached checkout in the working tree keeps uncommitted modifications, so
    the installer could run bytes that are not part of the authenticated commit.
    Building a worktree from the object itself avoids that: local edits cannot
    reach ``install.sh`` or its build inputs.
    """
    root = Path(tempfile.mkdtemp(prefix="gamebuddy-update-"))
    worktree = root / "src"
    try:
        _git("worktree", "add", "--quiet", "--detach", str(worktree), commit, cwd=src)
    except UpdateError:
        shutil.rmtree(root, ignore_errors=True)
        raise
    return worktree


def _discard_checkout(src: Path, worktree: Path) -> None:
    """Remove the throwaway worktree, or just its files if git cannot."""
    root = worktree.parent
    try:
        _git("worktree", "remove", "--force", str(worktree), cwd=src)
    except UpdateError:
        subprocess.run(["git", "worktree", "prune"], cwd=src, capture_output=True, check=False)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def run_update(only_if_available: bool = False, quiet: bool = False, log=print) -> int:
    """Install the release's authenticated commit, re-run install.sh, restart the widget.

    The update is bound to the commit SHA resolved from the release at check
    time, never to a mutable tag name. The installer and its build inputs come
    from a fresh throwaway worktree of that exact object, never the working
    tree, so uncommitted local edits cannot be executed.
    """
    if not shutil.which("git"):
        raise UpdateError("git is required for updates (pacman -S git)")
    info = check_for_update(force=True)
    if not info["available"]:
        if not quiet:
            log(f"gamebuddy {info['installed']} is up to date")
        if only_if_available:
            return 0
    tag = info["tag"]
    commit = info.get("commit", "")
    if not COMMIT_RE.match(commit):
        raise UpdateError(f"cannot verify an immutable commit for {tag}; refusing an unauthenticated update")
    src = source_dir()
    if not (src / ".git").exists():  # .git is a file in a linked worktree
        src.parent.mkdir(parents=True, exist_ok=True)
        if src.exists() and (not src.is_dir() or any(src.iterdir())):
            raise UpdateError(f"refusing to replace non-git source directory: {src}")
        log(f"cloning {GIT_URL} → {src}")
        _git("clone", "--quiet", GIT_URL, str(src), cwd=src.parent)
    log(f"fetching {tag} ({commit[:12]})")
    try:
        # Fetch the exact object, so a moved tag cannot redirect the update.
        _git("fetch", "--quiet", "--force", "origin", commit, cwd=src)
    except UpdateError:
        # Some servers refuse direct SHA fetches; take the tags, then still
        # verify the authenticated commit below.
        _git("fetch", "--quiet", "--tags", "--force", "origin", cwd=src)

    # A detached checkout keeps uncommitted working-tree changes, so install
    # from a throwaway worktree materialized from the verified object instead.
    worktree = _fresh_checkout(src, commit)
    try:
        head = _git("rev-parse", "HEAD", cwd=worktree).strip()
        if head != commit:
            raise UpdateError(f"checkout mismatch for {tag}: HEAD {head[:12]} != {commit[:12]}")
        log("running install.sh")
        env = {**os.environ, "GAMEBUDDY_UPDATING": "1"}
        proc = subprocess.run(["bash", str(worktree / "install.sh")], cwd=worktree, env=env, check=False)
        if proc.returncode != 0:
            raise UpdateError(f"install.sh exited with {proc.returncode}")
    finally:
        _discard_checkout(src, worktree)
    # install.sh records the directory it ran from, which is thrown away with
    # the worktree; keep the canonical checkout as the next fetch source.
    try:
        marker = data_dir() / "source_dir"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(f"{src}\n")
    except OSError:
        pass
    _restart_widget(log)
    log(f"updated to {tag} ({commit[:12]})")
    return 0


def _restart_widget(log=print) -> None:
    from gamebuddy.ipc import is_running, send_command

    unit_active = (
        subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet", "gamebuddy.service"], check=False
        ).returncode
        == 0
        if shutil.which("systemctl")
        else False
    )
    if unit_active:
        subprocess.run(["systemctl", "--user", "restart", "gamebuddy.service"], check=False)
        log("restarted gamebuddy.service")
        return
    if is_running():
        try:
            send_command({"cmd": "quit"})
        except OSError:
            pass
        time.sleep(1.0)
        exe = shutil.which("gamebuddy") or sys.argv[0]
        subprocess.Popen([exe], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log("restarted the widget")
