#!/usr/bin/env python3
"""Переиспользуемые verification profiles для target-репозиториев.

Манифест target содержит только имя профиля (и опции) — не список команд:
проверки генерируются здесь по фактическому содержимому workdir
(package.json, lockfile, scripts, HTML). Словарь профилей общий с внешним
verifier'ом (`fah-verify/scripts/profiles.py`):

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
import re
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

# P4.5-v2: универсальные режимы verify. `mode:` — новый контракт, `profile:`
# остаётся обратной совместимостью и маппится на режим (static-site -> site,
# node-app/node-vite -> app). Названия проверок внутри site/app сохраняем,
# чтобы живые манифесты/отчёты не менялись без необходимости.
SITE = "site"
APP = "app"
PYTHON = "python"
BOT = "bot"
PROFILE_TO_MODE = {STATIC_SITE: SITE, NODE_APP: APP, NODE_VITE: APP}
KNOWN_MODES: tuple[str, ...] = (SITE, APP, PYTHON, BOT)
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
    "compile": 120,
    "tests": 300,
    "artefacts": 60,
    "secrets": 60,
}

# Маркеры bot-репозитория (серверный бот, например Telegram FAH-инфлюенсер).
BOT_FILES = ("bot.py", "run_bot.py")
BOT_DIRS = ("bot", "telegram", "discord")
BOT_ENV_RE = re.compile(
    r"(TELEGRAM|BOT|DISCORD)_.*_(TOKEN|KEY|SECRET)"
)

# Режим -> генератор проверок (заполняется после объявления всехビルдеров:
# site/app переиспользуют текущие проверки, python/bot получают свои).
MODE_REGISTRY: dict[str, Any] = {}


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
    держать `package.json` ради сборки на чистом node (как `fain`:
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


def normalize_mode(name: str) -> str:
    """Канонический режим (site|app|python|bot); неизвестное — ошибка (fail-closed).

    Принимает как режим напрямую, так и историческое имя профиля
    (static-site|node-app|node-vite), маппируя их через PROFILE_TO_MODE.
    """
    key = str(name or "").strip()
    # Имя профиля -> режим (static-site -> site, node-app/node-vite -> app).
    if key in PROFILE_TO_MODE:
        return PROFILE_TO_MODE[key]
    if key not in KNOWN_MODES:
        raise HarnessError(
            f"unknown verification mode {name!r}; known: {list(KNOWN_MODES)}"
        )
    return key


def _has_html(workdir: Path) -> bool:
    return any(workdir.rglob("*.html"))


def _has_node_vite(workdir: Path) -> bool:
    pkg_path = workdir / "package.json"
    if not pkg_path.is_file():
        return False
    pkg, error = _load_package(workdir)
    if error:
        return False
    dependencies = {
        **(pkg.get("dependencies") or {}),
        **(pkg.get("devDependencies") or {}),
    }
    if "vite" in dependencies:
        return True
    return any((workdir / name).exists() for name in VITE_CONFIGS)


def _has_python(workdir: Path) -> bool:
    return any(
        (workdir / name).is_file()
        for name in ("pyproject.toml", "requirements.txt", "requirements.in", "setup.py")
    )


def _has_bot_markers(workdir: Path) -> bool:
    for name in BOT_FILES:
        if (workdir / name).is_file():
            return True
    for d in BOT_DIRS:
        if (workdir / d).is_dir():
            return True
    # Ссылки на bot-секреты в коде (без чтения значений — только паттерн).
    try:
        for path in workdir.rglob("*"):
            if not path.is_file() or path.is_symlink():
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except (OSError, UnicodeDecodeError):
                continue
            if BOT_ENV_RE.search(text):
                return True
    except OSError:
        pass
    return False


def detect_mode(workdir: Path) -> str:
    """Автодетект режима по содержимому checkout'а.

    Приоритет: bot > python > app > site. Если ничего не подошло — site
    (как и раньше: без HTML в нестрогом режиме набор проверок пуст).
    """
    if _has_bot_markers(workdir):
        return BOT
    if _has_python(workdir):
        return PYTHON
    if _has_node_vite(workdir):
        return APP
    if _has_html(workdir):
        return SITE
    return SITE


def _py_sources(workdir: Path) -> list[Path]:
    """Python-файлы для проверки компиляции (без артефактов)."""
    skip_dirs = {".git", "__pycache__", ".pytest_cache", "node_modules", "dist", "build", ".next", ".turbo"}
    sources: list[Path] = []
    for path in workdir.rglob("*.py"):
        if any(part in skip_dirs for part in path.parts):
            continue
        sources.append(path)
    return sources


def python_checks(workdir: Path, options: dict[str, Any]) -> list[dict[str, Any]]:
    """Проверки для режима python: компиляция, тесты, артефакты, секреты.

    Без выдуманных внешних сервисов — только stdlib и содержимое репо.
    """
    timeouts = {**DEFAULT_TIMEOUTS, **dict(options.get("timeouts") or {})}
    sources = _py_sources(workdir)
    checks: list[dict[str, Any]] = []

    if sources:
        src_list = " ".join(shlex.quote(str(p)) for p in sources)
        checks.append(
            {
                "name": "python:compile",
                "run": f"python3 -m py_compile {src_list}",
                "timeout_seconds": int(timeouts["compile"]),
                "profile": PYTHON,
            }
        )
    else:
        checks.append(
            fail_check(
                "python:compile",
                f"mode {PYTHON}: нет Python-источников (*.py) для компиляции",
                profile=PYTHON,
            )
        )

    tests_dir = workdir / "tests"
    if tests_dir.is_dir():
        checks.append(
            {
                "name": "python:tests",
                "run": "python3 -m unittest discover -s tests -q",
                "timeout_seconds": int(timeouts["tests"]),
                "profile": PYTHON,
            }
        )
    else:
        checks.append(
            fail_check(
                "python:tests",
                f"mode {PYTHON}: нет каталога tests/ — fail-closed, unittest не найден",
                profile=PYTHON,
            )
        )

    checks.append(
        {
            "name": "python:artefacts",
            "run": (
                "test ! -d __pycache__ && "
                "test ! -d tests/__pycache__ && "
                "test ! -d .pytest_cache && "
                "test ! -d dist && "
                "test ! -d build"
            ),
            "timeout_seconds": int(timeouts["artefacts"]),
            "profile": PYTHON,
        }
    )

    checks.append(
        {
            "name": "python:secrets",
            "run": (
                "if grep -RInE '(TELEGRAM|NVIDIA|OPENAI|ANTHROPIC)_[A-Z_]*(KEY|TOKEN|SECRET)[[:space:]]*[:=][[:space:]]*[\"'][A-Za-z0-9_-]{16,}[\"'] "
                "--exclude-dir=.git --exclude-dir=__pycache__ --exclude-dir=.pytest_cache . ; then "
                "echo \"hardcoded secret found\"; exit 1; fi"
            ),
            "timeout_seconds": int(timeouts["secrets"]),
            "profile": PYTHON,
        }
    )
    return checks


def bot_checks(workdir: Path, options: dict[str, Any]) -> list[dict[str, Any]]:
    """Проверки для режима bot: компиляция, тесты, артефакты, безопасные секреты.

    Бот — серверный Python-проект; клиентских секретов/токенов в коде быть не
    должно. Без внешних сервисов.
    """
    timeouts = {**DEFAULT_TIMEOUTS, **dict(options.get("timeouts") or {})}
    sources = _py_sources(workdir)
    checks: list[dict[str, Any]] = []

    if sources:
        src_list = " ".join(shlex.quote(str(p)) for p in sources)
        checks.append(
            {
                "name": "bot:compile",
                "run": f"python3 -m py_compile {src_list}",
                "timeout_seconds": int(timeouts["compile"]),
                "profile": BOT,
            }
        )
    else:
        checks.append(
            fail_check(
                "bot:compile",
                f"mode {BOT}: нет Python-источников (*.py) для компиляции",
                profile=BOT,
            )
        )

    tests_dir = workdir / "tests"
    if tests_dir.is_dir():
        checks.append(
            {
                "name": "bot:tests",
                "run": "python3 -m unittest discover -s tests -q",
                "timeout_seconds": int(timeouts["tests"]),
                "profile": BOT,
            }
        )
    else:
        checks.append(
            fail_check(
                "bot:tests",
                f"mode {BOT}: нет каталога tests/ — fail-closed, unittest не найден",
                profile=BOT,
            )
        )

    checks.append(
        {
            "name": "bot:artefacts",
            "run": (
                "test ! -d __pycache__ && "
                "test ! -d tests/__pycache__ && "
                "test ! -d .pytest_cache && "
                "test ! -d dist && "
                "test ! -d build"
            ),
            "timeout_seconds": int(timeouts["artefacts"]),
            "profile": BOT,
        }
    )

    checks.append(
        {
            "name": "bot:secrets",
            "run": (
                "if grep -RInE '(TELEGRAM_BOT_TOKEN|BOT_TOKEN|DISCORD_TOKEN|NVIDIA|OPENAI|ANTHROPIC)_[A-Z_]*(KEY|TOKEN|SECRET)[[:space:]]*[:=][[:space:]]*[\"'][A-Za-z0-9_-]{16,}[\"'] "
                "--exclude-dir=.git --exclude-dir=__pycache__ --exclude-dir=.pytest_cache . ; then "
                "echo \"hardcoded secret found\"; exit 1; fi"
            ),
            "timeout_seconds": int(timeouts["secrets"]),
            "profile": BOT,
        }
    )
    return checks


MODE_REGISTRY[SITE] = static_site_checks
MODE_REGISTRY[APP] = node_app_checks
MODE_REGISTRY[PYTHON] = python_checks
MODE_REGISTRY[BOT] = bot_checks

# Реестр по именам профилей (обратная совместимость с внешним verifier'ом).
REGISTRY: dict[str, Any] = {
    STATIC_SITE: static_site_checks,
    NODE_APP: node_app_checks,
    NODE_VITE: node_app_checks,
}


def profile_checks(workdir: Path, name: str, options: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Проверки по имени профиля (static-site|node-app|node-vite).

    Профиль валидируется через normalize_profile (ошибка — "unknown verification
    profile"), затем маппится на режим и проверки строятся через MODE_REGISTRY.
    """
    canonical_profile = normalize_profile(name)  # raises "unknown verification profile"
    mode = PROFILE_TO_MODE[canonical_profile]
    builder = MODE_REGISTRY.get(mode)
    if builder is None:
        raise HarnessError(f"unknown verification profile {name!r}; known: {sorted(KNOWN_MODES)}")
    return builder(Path(workdir), options or {})


def mode_checks(workdir: Path, mode: str, options: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Проверки по режиму (site|app|python|bot); неизвестный режим — ошибка."""
    builder = MODE_REGISTRY.get(str(mode))
    if builder is None:
        raise HarnessError(f"unknown verification mode {mode!r}; known: {sorted(KNOWN_MODES)}")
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


def manifest_mode(manifest: dict[str, Any]) -> str:
    """Режим, объявленный полем `mode:` манифеста (site|app|python|bot).

    Пустая строка означает «режим не объявлен».
    """
    return str(manifest.get("mode") or "").strip()


def _modes_from_manifest(manifest: dict[str, Any]) -> list[str]:
    """Режимы манифеста: явный `mode:` приоритетен, иначе `profile:`/`profiles:`
    маппятся на режимы. Возвращает список режимов (может быть пустым)."""
    mode = manifest_mode(manifest)
    if mode:
        return [normalize_mode(mode)]
    modes: list[str] = []
    for name in manifest_profiles(manifest):
        mode = normalize_mode(name)  # normalize_mode принимает и профили
        if mode not in modes:
            modes.append(mode)
    return modes


def expand_profiles(workdir: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """Проверки профилей/режимов манифеста. Вызывается ПОСЛЕ статических\
    verify-команд: статика должна видеть дерево до npm ci.

    Явный `mode:` приоритетен. Если его нет — `profile:`/`profiles:` (алиасы
    на режимы). Если ничего не объявлен — автодетект по содержимому checkout'а.
    """
    options_all = manifest.get("profile_options") or {}
    if not isinstance(options_all, dict):
        options_all = {}
    try:
        modes = _modes_from_manifest(manifest)
    except HarnessError as exc:
        # Неизвестный mode/profile — fail-closed: одна падающая проверка.
        return [fail_check("mode:unknown", str(exc))]
    explicit = bool(modes)
    if not modes:
        # Режим не объявлен — определяем по содержимому checkout'а.
        try:
            modes = [detect_mode(workdir)]
        except HarnessError as exc:
            return [fail_check("mode:auto-detect", str(exc))]
    checks: list[dict[str, Any]] = []
    for mode in modes:
        options = options_all.get(mode) or {}
        if not isinstance(options, dict):
            options = {}
        else:
            options = dict(options)
        # Явный режим — строгий; авто-режим — терпимый.
        options["strict"] = explicit
        # Явный static-site на Node/Vite-проекте — конфликт (fail-closed),
        # не добавляем проверки сайта.
        if explicit and mode == SITE:
            conflict = profile_conflict(workdir, STATIC_SITE)
            if conflict:
                checks.append(fail_check(f"mode:{mode}", conflict, profile=str(mode)))
                continue
        try:
            checks.extend(mode_checks(workdir, mode, options))
        except HarnessError as exc:
            checks.append(fail_check(f"mode:{mode}", str(exc), profile=str(mode)))
    return checks
