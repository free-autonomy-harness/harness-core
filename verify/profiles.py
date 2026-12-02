#!/usr/bin/env python3
"""Переиспользуемые verification profiles для target-репозиториев.

Манифест target содержит только имя профиля (и опции) — не список команд:
проверки генерируются здесь по фактическому содержимому workdir
(package.json, lockfile, scripts). Новый Node/Vite target не копирует
команды из sandbox.yml, он просто объявляет `profiles: [node-vite]`.

Fail-closed: если заявленному профилю не хватает lockfile/scripts, вместо
silent skip генерируется падающая проверка с понятным сообщением.
Профили без Node (или другой runtime) просто не применяются — target без
`profiles` работает как раньше.
"""
from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Any

from scripts.common import HarnessError

NODE_VITE = "node-vite"
LOCKFILES = ("package-lock.json", "npm-shrinkwrap.json")
DEFAULT_TIMEOUTS: dict[str, int] = {
    "npm-ci": 900,
    "typecheck": 600,
    "unit-coverage": 900,
    "build": 900,
}


def fail_check(
    name: str,
    message: str,
    *,
    timeout_seconds: int = 60,
    profile: str = "",
) -> dict[str, Any]:
    """Проверка-заглушка, которая всегда падает с понятным сообщением.

    Это не «заглушка gate»: fail-closed означает, что задекларированный
    профиль обязан упасть, если окружение неполное, а не молча пройти.
    """
    return {
        "name": name,
        "run": f"echo {shlex.quote(message)} >&2; exit 1",
        "timeout_seconds": int(timeout_seconds),
        "profile": profile,
        "fail_guard": True,
    }


def _load_package(workdir: Path) -> tuple[dict[str, Any] | None, str | None]:
    pkg_path = workdir / "package.json"
    if not pkg_path.is_file():
        return None, f"profile {NODE_VITE}: package.json not found in repo root"
    try:
        pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"profile {NODE_VITE}: invalid package.json: {exc}"
    if not isinstance(pkg, dict):
        return None, f"profile {NODE_VITE}: package.json must be a JSON object"
    return pkg, None


def node_vite_checks(workdir: Path, options: dict[str, Any]) -> list[dict[str, Any]]:
    """Сгенерировать npm ci / typecheck / unit-coverage / build по package.json.

    Ожидаемый контракт target (fail-closed, понятные ошибки):
    - lockfile (package-lock.json или npm-shrinkwrap.json) в корне — иначе npm ci;
    - vite в dependencies/devDependencies — иначе это не Vite-проект;
    - typecheck: scripts.typecheck | scripts.type-check | typescript в deps (npx tsc --noEmit);
    - coverage: scripts.test:coverage | scripts.coverage | scripts.test (+ -- --coverage);
    - build: scripts.build (production build обязателен).
    """
    timeouts = {**DEFAULT_TIMEOUTS, **dict(options.get("timeouts") or {})}
    pkg, error = _load_package(workdir)
    if error:
        return [fail_check("node-vite:package-json", error, profile=NODE_VITE)]
    deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
    scripts = pkg.get("scripts") or {}
    if not isinstance(scripts, dict):
        scripts = {}

    checks: list[dict[str, Any]] = []
    if "vite" not in deps:
        checks.append(
            fail_check(
                "node-vite:vite",
                f"profile {NODE_VITE}: 'vite' not found in dependencies/devDependencies of package.json",
                profile=NODE_VITE,
            )
        )

    lock = next((name for name in LOCKFILES if (workdir / name).is_file()), None)
    if lock:
        checks.append(
            {
                "name": "node-vite:npm-ci",
                "run": "npm ci --no-audit --no-fund",
                "timeout_seconds": int(timeouts["npm-ci"]),
                "profile": NODE_VITE,
            }
        )
    else:
        checks.append(
            fail_check(
                "node-vite:npm-ci",
                f"profile {NODE_VITE}: no lockfile ({' or '.join(LOCKFILES)}) in repo root — "
                "npm ci is impossible; commit the lockfile",
                profile=NODE_VITE,
            )
        )

    if "typecheck" in scripts:
        typecheck_cmd = "npm run typecheck"
    elif "type-check" in scripts:
        typecheck_cmd = "npm run type-check"
    elif "typescript" in deps:
        typecheck_cmd = "npx --no-install tsc --noEmit"
    else:
        typecheck_cmd = ""
    if typecheck_cmd:
        checks.append(
            {
                "name": "node-vite:typecheck",
                "run": typecheck_cmd,
                "timeout_seconds": int(timeouts["typecheck"]),
                "profile": NODE_VITE,
            }
        )
    else:
        checks.append(
            fail_check(
                "node-vite:typecheck",
                f"profile {NODE_VITE}: no typecheck — expected scripts.typecheck (or scripts.type-check) "
                "or typescript in devDependencies",
                profile=NODE_VITE,
            )
        )

    if "test:coverage" in scripts:
        coverage_cmd = "npm run test:coverage"
    elif "coverage" in scripts:
        coverage_cmd = "npm run coverage"
    elif "test" in scripts:
        coverage_cmd = "npm run test -- --coverage"
    else:
        coverage_cmd = ""
    if coverage_cmd:
        checks.append(
            {
                "name": "node-vite:unit-coverage",
                "run": coverage_cmd,
                "timeout_seconds": int(timeouts["unit-coverage"]),
                "profile": NODE_VITE,
            }
        )
    else:
        checks.append(
            fail_check(
                "node-vite:unit-coverage",
                f"profile {NODE_VITE}: no unit coverage — expected one of scripts: "
                "test:coverage, coverage, test",
                profile=NODE_VITE,
            )
        )

    if "build" in scripts:
        checks.append(
            {
                "name": "node-vite:build",
                "run": "npm run build",
                "timeout_seconds": int(timeouts["build"]),
                "profile": NODE_VITE,
            }
        )
    else:
        checks.append(
            fail_check(
                "node-vite:build",
                f"profile {NODE_VITE}: scripts.build missing in package.json — "
                "production build is required by the profile",
                profile=NODE_VITE,
            )
        )
    return checks


REGISTRY: dict[str, Any] = {NODE_VITE: node_vite_checks}


def profile_checks(workdir: Path, name: str, options: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    builder = REGISTRY.get(str(name))
    if builder is None:
        raise HarnessError(f"unknown verification profile {name!r}; known: {sorted(REGISTRY)}")
    return builder(Path(workdir), options or {})


def expand_profiles(workdir: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """Проверки профилей манифеста. Вызывается ПОСЛЕ статических verify-\n    команд: статика (no-generated-artifacts и т.п.) должна видеть дерево\n    до того, как npm ci создаст node_modules/dist в копии verify."""
    options_all = manifest.get("profile_options") or {}
    if not isinstance(options_all, dict):
        options_all = {}
    checks: list[dict[str, Any]] = []
    for name in manifest.get("profiles") or []:
        options = options_all.get(name) or {}
        try:
            checks.extend(profile_checks(workdir, str(name), options if isinstance(options, dict) else {}))
        except HarnessError as exc:
            checks.append(fail_check(f"profile:{name}", str(exc), profile=str(name)))
    return checks
