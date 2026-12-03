#!/usr/bin/env python3
"""publish/apply: чистый clone target на base SHA, применение патча, commit, push."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.common import HarnessError, env, git, git_env, read_json, run  # noqa: E402


def clone_target(repo: str, base_sha: str, dest: Path, token: str, *, depth: int = 1) -> Path:
    """Создать чистый clone target и перейти на base SHA."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    server = env("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
    url = f"{server}/{repo}.git"
    run(["git", "clone", "--no-checkout", url, str(dest)], env=git_env(token), check=True, timeout=300)
    fetch = ["fetch"]
    if depth > 0:
        fetch.append(f"--depth={depth}")
    fetch.extend(["origin", base_sha])
    git(dest, *fetch, token=token, timeout=300)
    # FETCH_HEAD работает и для SHA, и для имени ветки.
    git(dest, "checkout", "--detach", "FETCH_HEAD", token=token, timeout=120)
    git(dest, "config", "user.name", "free-autonomy-harness-bot[bot]")
    git(dest, "config", "user.email", "361107743+free-autonomy-harness-bot[bot]@users.noreply.github.com")
    return dest


def apply_patch(repo_dir: Path, patch_path: Path, *, exclude: str = "") -> None:
    if not patch_path.exists() or patch_path.stat().st_size == 0:
        raise HarnessError("patch is missing or empty")
    args = ["apply", "--index", "--binary", "--whitespace=nowarn"]
    if exclude:
        args.append(f"--exclude={exclude}")
    proc = git(repo_dir, *args, str(patch_path), check=False)
    if proc.returncode != 0:
        raise HarnessError(f"patch does not apply: {proc.stderr[-4000:]}")


def has_staged_changes(repo_dir: Path) -> bool:
    return bool(git(repo_dir, "diff", "--cached", "--name-only").stdout.strip())


def take_state(repo_dir: Path) -> dict[str, Any] | None:
    """Взять harness-state.json из патча и убрать его из коммита/target."""
    path = repo_dir / "harness-state.json"
    if not path.exists():
        return None
    state = read_json(path)
    if not isinstance(state, dict):
        raise HarnessError("harness-state.json must be an object")
    git(repo_dir, "rm", "-f", "--cached", "harness-state.json")
    path.unlink(missing_ok=True)
    return state


def commit_all(repo_dir: Path, message: str) -> str:
    git(repo_dir, "add", "-A")
    status = git(repo_dir, "status", "--porcelain")
    if not status.stdout.strip():
        raise HarnessError("nothing to commit after applying patch")
    git(repo_dir, "commit", "-m", message)
    return git(repo_dir, "rev-parse", "HEAD").stdout.strip()


def checkout_ref(repo_dir: Path, ref: str, token: str) -> str:
    """Подтянуть ref (SHA или ветку) в существующий clone и встать на него.

    Нужен финальной state_only-итерации: клон стоит на base_sha, а накопленный
    код живёт в PR head — финальный verify обязан гоняться именно на нём,
    а не вхолостую на пустой базе.
    """
    git(repo_dir, "fetch", "origin", ref, token=token, timeout=300)
    git(repo_dir, "checkout", "--detach", "FETCH_HEAD", token=token, timeout=120)
    return head_sha(repo_dir)


def head_sha(repo_dir: Path) -> str:
    return git(repo_dir, "rev-parse", "HEAD").stdout.strip()


def push_branch(repo_dir: Path, branch: str, token: str, *, force: bool = False) -> None:
    args = ["push", "origin", f"HEAD:refs/heads/{branch}"]
    if force:
        # Повтор publish пересоздаёт коммит (новый timestamp), поэтому ветку
        # harness-*` нужно обновить, иначе push будет отклонён как non-fast-forward.
        args.append("--force")
    proc = git(repo_dir, *args, token=token, check=False, timeout=300)
    if proc.returncode != 0:
        raise HarnessError(f"git push failed: {proc.stderr[-4000:]}")


def changed_files(repo_dir: Path, base_sha: str) -> list[str]:
    proc = git(repo_dir, "diff", "--name-only", base_sha, "HEAD")
    return [line for line in proc.stdout.splitlines() if line]
