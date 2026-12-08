#!/usr/bin/env python3
"""Переиспользуемые verification profiles для target-репозиториев.

Манифест target содержит только имя профиля (и опции) — не список команд:
проверки генерируются здесь по фактическому содержимому workdir
(package.json, lockfile, scripts, HTML). Словарь профилей общий с внешним
verifier'ом (`harness-verify/scripts/profiles.py`):

- `static-site` — статический сайт: структура HTML и локальные ссылки.
  `npm ci` не требуется: node-зависимостей у такого сайта нет.
- `node-app` — Node-приложение: полный node-vite набор (`npm ci`, typecheck,
  unit-coverage, production build). Историческое имя `node-vite` остаётся
  синонимом `node-app` (манифесты и проверки живых target'ов не ломаются).

Fail-closed: если заявленному профилю не хватает lockfile/scripts, вместо
silent skip генерируется падающая проверка с понятным сообщением; неизвестное
имя профиля — ошибка, а не «всё зелёное».
"""
from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Any

from scripts.common import HarnessError
from verify.site_checks import entry_pages

STATIC_SITE = "static-site"
NODE_APP = "node-app"
# Историческое имя профиля: остаётся валидным синонимом `node-app`.
NODE_VITE = "node-vite"
ALIASES: dict[str, str] = {NODE_VITE: NODE_APP}
KNOWN_PROFILES: tuple[str, ...] = (STATIC_SITE, NODE_APP)
LOCKFILES = ("package-lock.json", "npm-shrinkwrap.json")
VITE_CONFIGS = (
    "vite.config.ts",
    "vite.config.js",
    "vite.config.mts",
    "vite.config.mjs",
)
DEFAULT_TIMEOUTS: dict[str, int] = {
    "npm-ci": 900,
    "typecheck": 600,
    "unit-coverage": 900,
    "build": 900,
    "structure": 120,
    "links": 120,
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


def normalize_profile(name: str) -> str:
    """Каноническое имя профиля; неизвестное имя — ошибка (fail-closed)."""
    key = str(name or "").strip()
    key = ALIASES.get(key, key)
    if key not in KNOWN_PROFILES:
        raise HarnessError(
            f"unknown verification profile {name!r}; known: {list(KNOWN_PROFILES)}"
        )
    return key


def _load_package(workdir: Path) -> tuple[dict[str, Any] | None, str | None]:
    pkg_path = workdir / "package.json"
    if not pkg_path.is_file():
        return None, f"profile {NODE_APP}: package.json not found in repo root"
    try:
        pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"profile {NODE_APP}: invalid package.json: {exc}"
    if not isinstance(pkg, dict):
        return None, f"profile {NODE_APP}: package.json must be a JSON object"
    return pkg, None


def detect_profile(workdir: Path) -> str:
    """Auto-detect профиля по содержимому checkout'а.

    Node-приложение — проект с vite (зависимость `vite` или `vite.config.*`):
    именно такие target'ы гоняют полный node-vite набор. Статический сайт может
    держать `package.json` ради сборки на чистом node (как `harness-fain`:
    скрипты `node --check`/`node --test`, без deps) — такой репозиторий
    остаётся `static-site`.
    """
    if not (Path(workdir) / "package.json").is_file():
        return STATIC_SITE
    pkg, error = _load_package(Path(workdir))
    if error:
        # package.json есть, но нечитаемый: профиль определить нельзя —
        # auto-detect не должен молча уводить в «сайт».
        raise HarnessError(error)
    dependencies = {
        **(pkg.get("dependencies") or {}),
        **(pkg.get("devDependencies") or {}),
    }
    has_vite_config = any((Path(workdir) / name).exists() for name in VITE_CONFIGS)
    if "vite" in dependencies or has_vite_config:
        return NODE_APP
    return STATIC_SITE


def profile_conflict(workdir: Path, profile: str) -> str:
    """Конфликт явного профиля и содержимого checkout'а ('' — конфликта нет).

    Явный `static-site` на Node/Vite-проекте тихо выключил бы `npm ci`,
    typecheck и unit-тесты — это fail-closed ошибка, а не «уточнение».
    """
    if normalize_profile(profile) != STATIC_SITE:
        return ""
    if detect_profile(workdir) == NODE_APP:
        return (
            "profile static-site is declared, but the checkout looks like a Node/Vite app "
            "(vite in dependencies/devDependencies or vite.config.*) — declare profile node-app"
        )
    return ""


def static_site_checks(workdir: Path, options: dict[str, Any]) -> list[dict[str, Any]]:
    """Проверки статического сайта: структура HTML и локальные ссылки.

    `npm ci` здесь нет и не нужен: профиль `static-site` проверяет сайт без
    node-зависимостей. В авто-режиме репозиторий без HTML — не сайт, проверки
    не добавляются; при явном профиле отсутствие входной страницы — ошибка.
    """
    timeouts = {**DEFAULT_TIMEOUTS, **dict(options.get("timeouts") or {})}
    if not options.get("strict") and not entry_pages(Path(workdir)):
        # Репозиторий без HTML — не сайт: набор проверок пустой.
        return []
    helper = shlex.quote(str(Path(__file__).resolve().with_name("site_checks.py")))
    root = shlex.quote(str(workdir))
    strict_flag = " --strict" if options.get("strict") else ""
    return [
        {
            "name": "static-site:structure",
            "run": f"python3 {helper} --workdir {root} --check structure{strict_flag}",
            "timeout_seconds": int(timeouts["structure"]),
            "profile": STATIC_SITE,
        },
        {
            "name": "static-site:links",
            "run": f"python3 {helper} --workdir {root} --check links",
            "timeout_seconds": int(timeouts["links"]),
            "profile": STATIC_SITE,
        },
    ]


def node_app_checks(workdir: Path, options: dict[str, Any]) -> list[dict[str, Any]]:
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
        return [fail_check("node-app:package-json", error, profile=NODE_APP)]
    deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
    scripts = pkg.get("scripts") or {}
    if not isinstance(scripts, dict):
        scripts = {}

    checks: list[dict[str, Any]] = []
    if "vite" not in deps:
        checks.append(
            fail_check(
                "node-app:vite",
                f"profile {NODE_APP}: 'vite' not found in dependencies/devDependencies of package.json",
                profile=NODE_APP,
            )
        )

    lock = next((name for name in LOCKFILES if (workdir / name).is_file()), None)
    if lock:
        checks.append(
            {
                "name": "node-app:npm-ci",
                "run": "npm ci --no-audit --no-fund",
                "timeout_seconds": int(timeouts["npm-ci"]),
                "profile": NODE_APP,
            }
        )
    else:
        checks.append(
            fail_check(
                "node-app:npm-ci",
                f"profile {NODE_APP}: no lockfile ({' or '.join(LOCKFILES)}) in repo root — "
                "npm ci is impossible; commit the lockfile",
                profile=NODE_APP,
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
                "name": "node-app:typecheck",
                "run": typecheck_cmd,
                "timeout_seconds": int(timeouts["typecheck"]),
                "profile": NODE_APP,
            }
        )
    else:
        checks.append(
            fail_check(
                "node-app:typecheck",
                f"profile {NODE_APP}: no typecheck — expected scripts.typecheck (or scripts.type-check) "
                "or typescript in devDependencies",
                profile=NODE_APP,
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
                "name": "node-app:unit-coverage",
                "run": coverage_cmd,
                "timeout_seconds": int(timeouts["unit-coverage"]),
                "profile": NODE_APP,
            }
        )
    else:
        checks.append(
            fail_check(
                "node-app:unit-coverage",
                f"profile {NODE_APP}: no unit coverage — expected one of scripts: "
                "test:coverage, coverage, test",
                profile=NODE_APP,
            )
        )

    if "build" in scripts:
        checks.append(
            {
                "name": "node-app:build",
                "run": "npm run build",
                "timeout_seconds": int(timeouts["build"]),
                "profile": NODE_APP,
            }
        )
    else:
        checks.append(
            fail_check(
                "node-app:build",
                f"profile {NODE_APP}: scripts.build missing in package.json — "
                "production build is required by the profile",
                profile=NODE_APP,
            )
        )
    return checks


# Историческое имя функции: манифесты и внешние скрипты могли её импортировать.
node_vite_checks = node_app_checks

REGISTRY: dict[str, Any] = {
    STATIC_SITE: static_site_checks,
    NODE_APP: node_app_checks,
    NODE_VITE: node_app_checks,
}


def profile_checks(workdir: Path, name: str, options: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    builder = REGISTRY.get(str(name))
    if builder is None:
        raise HarnessError(f"unknown verification profile {name!r}; known: {sorted(REGISTRY)}")
    return builder(Path(workdir), options or {})


def manifest_profiles(manifest: dict[str, Any]) -> list[str]:
    """Профили, объявленные манифестом (как есть, без канонизации).

    `profile:` — скалярное поле с профилем target'а (`static-site|node-app`),
    `profiles:` — исторический список (в нём допустим синоним `node-vite`).
    Пустой список означает «профиль не объявлен» — тогда профиль определяется
    по содержимому checkout'а (auto-detect).
    """
    names: list[str] = []
    declared = str(manifest.get("profile") or "").strip()
    if declared:
        names.append(declared)
    for item in manifest.get("profiles") or []:
        name = str(item).strip()
        if name and name not in names:
            names.append(name)
    return names


def expand_profiles(workdir: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """Проверки профилей манифеста. Вызывается ПОСЛЕ статических verify-\
    команд: статика (no-generated-artifacts и т.п.) должна видеть дерево
    до того, как npm ci создаст node_modules/dist в копии verify."""
    options_all = manifest.get("profile_options") or {}
    if not isinstance(options_all, dict):
        options_all = {}
    names = manifest_profiles(manifest)
    explicit = bool(names)
    if not names:
        # Профиль не объявлен — определяем по содержимому checkout'а.
        try:
            names = [detect_profile(workdir)]
        except HarnessError as exc:
            return [fail_check("profile:auto-detect", str(exc))]
    checks: list[dict[str, Any]] = []
    for name in names:
        options = options_all.get(name) or {}
        if not isinstance(options, dict):
            options = {}
        else:
            options = dict(options)
        # Явный профиль — строгий (отсутствие сайта = ошибка); авто-режим —
        # терпимый (репозиторий без HTML просто не сайт).
        options["strict"] = explicit
        try:
            if explicit:
                conflict = profile_conflict(workdir, name)
                if conflict:
                    checks.append(fail_check(f"profile:{name}", conflict, profile=str(name)))
                    continue
            checks.extend(profile_checks(workdir, name, options))
        except HarnessError as exc:
            checks.append(fail_check(f"profile:{name}", str(exc), profile=str(name)))
    return checks
