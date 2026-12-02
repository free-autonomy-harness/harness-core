#!/usr/bin/env python3
"""Доверенный scaffold деплой-workflow для target-репозиториев.

Агент не может менять `.github/workflows/**` в target: guard держит этот путь в
`deny_paths` (core/guard/rules.yml), потому что workflow исполняется с
токеном репозитория. Но некоторым target'ам нужен Pages-деплой, поэтому
деплой-workflow создаёт этот доверенный процесс: шаблон лежит в core (kernel,
агент его не правит) и раскладывается в target только явным запуском.

Свойства:

- **fail-closed**: команды сборки выводятся из `package.json` target'а; если
  нет lockfile/скриптов typecheck/test/build — scaffold падает с понятным
  сообщением, а не публикует пустой или непроверяемый bundle;
- **идемпотентно**: повторный запуск не трогает файл, если он совпадает;
- **безопасно**: чужой workflow (без маркера `MANAGED_MARKER`) не
  перезаписывается — scaffold останавливается и требует ручного решения;
- **версионировано**: маркер в шапке файла показывает, какой версией шаблона
  он создан, поэтому обновление шаблона видно diff'ом.
"""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.common import GitHub, GitHubError, HarnessError  # noqa: E402

MANAGED_MARKER = "harness-managed: pages-deploy v1"
WORKFLOW_PATH = ".github/workflows/deploy.yml"
DEFAULT_WORKFLOW_NAME = "Deploy to GitHub Pages"
DEFAULT_ARTIFACT_DIR = "dist"
DEFAULT_NODE_VERSION = "22"

TEMPLATE = """# @@MARKER@@
# Этот файл создан harness (core/deploy/scaffold.py) и будет перезаписан
# следующим scaffold. Правьте шаблон в core, а не этот файл.
name: @@NAME@@
on:
  push:
    branches: [@@BRANCH@@]
  workflow_dispatch:
permissions:
  contents: read
  pages: write
  id-token: write
concurrency:
  group: pages-deploy-@@BRANCH@@
  cancel-in-progress: false
jobs:
  build:
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: "@@NODE@@"
          cache: npm
@@COMMANDS@@      - name: Check production bundle
        run: |
          test -f @@ARTIFACT@@/index.html || { echo "::error::@@ARTIFACT@@/index.html not found"; exit 1; }
          if grep -q "/src/main.tsx" @@ARTIFACT@@/index.html; then
            echo "::error::production bundle still references /src/main.tsx - deploy dist, not source"
            exit 1
          fi
@@BASECHECK@@      - uses: actions/configure-pages@v5
      - uses: actions/upload-pages-artifact@v3
        with:
          path: @@ARTIFACT@@
  deploy:
    needs: build
    runs-on: ubuntu-latest
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - id: deployment
        uses: actions/deploy-pages@v4
"""


def build_commands(package: dict[str, Any]) -> list[str]:
    """Команды сборки из package.json target'а. Fail-closed."""
    scripts = package.get("scripts") or {}
    if not isinstance(scripts, dict):
        raise HarnessError("package.json: scripts must be an object")
    commands = ["npm ci --no-audit --no-fund"]
    if scripts.get("typecheck"):
        commands.append("npm run typecheck")
    elif scripts.get("type-check"):
        commands.append("npm run type-check")
    else:
        raise HarnessError(
            "package.json: no typecheck script — scaffold refuses to deploy a bundle "
            "that was never type-checked"
        )
    if scripts.get("test:coverage"):
        commands.append("npm run test:coverage")
    elif scripts.get("test"):
        commands.append("npm run test")
    else:
        raise HarnessError(
            "package.json: no test script — scaffold refuses to deploy untested code"
        )
    if scripts.get("build"):
        commands.append("npm run build")
    else:
        raise HarnessError(
            "package.json: no build script — scaffold has nothing to publish"
        )
    return commands


def render_workflow(
    *,
    name: str = DEFAULT_WORKFLOW_NAME,
    branch: str = "main",
    commands: list[str],
    artifact_dir: str = DEFAULT_ARTIFACT_DIR,
    node_version: str = DEFAULT_NODE_VERSION,
    base_path: str = "",
) -> str:
    """Текст workflow из шаблона. Плейсхолдеры заменяются точечно, чтобы
    не ломать YAML-подстановки GitHub (${{ ... }}).

    `base_path` — путь, под которым Pages отдаёт сайт (`/<repo>/`). Если он
    задан, деплой падает, если bundle собран без этого префикса: иначе
    ассеты грузятся по абсолютным путям и приложение не стартует.
    """
    steps = "".join(f"      - run: {command}\n" for command in commands)
    base_check = ""
    if base_path and base_path != "/":
        base_check = (
            "          if ! grep -q \""
            + base_path
            + "\" "
            + artifact_dir
            + "/index.html; then\n"
            "            echo \"::error::production bundle does not use the Pages base path "
            + base_path
            + " - set base in the Vite config\"\n"
            "            exit 1\n"
            "          fi\n"
        )
    out = TEMPLATE
    for key, value in (
        ("@@MARKER@@", MANAGED_MARKER),
        ("@@NAME@@", name),
        ("@@BRANCH@@", branch),
        ("@@NODE@@", node_version),
        ("@@ARTIFACT@@", artifact_dir),
        ("@@COMMANDS@@", steps),
        ("@@BASECHECK@@", base_check),
    ):
        out = out.replace(key, value)
    return out


def _read_remote(api: GitHub, repo: str, path: str) -> tuple[str | None, str | None]:
    """(содержимое, sha) файла в target; (None, None) — файла нет."""
    try:
        data = api.get(f"/repos/{repo}/contents/{path}")
    except GitHubError as exc:
        if exc.status == 404:
            return None, None
        raise
    if not isinstance(data, dict):
        return None, None
    raw = data.get("content") or ""
    try:
        content = base64.b64decode(raw).decode("utf-8", "replace")
    except (ValueError, TypeError):
        content = ""
    return content, str(data.get("sha") or "")


def plan_scaffold(api: GitHub, repo: str, content: str) -> dict[str, str]:
    """Что scaffold сделает с WORKFLOW_PATH: create/update/unchanged/conflict."""
    existing, sha = _read_remote(api, repo, WORKFLOW_PATH)
    if existing is None:
        return {"action": "create", "sha": ""}
    if existing.strip() == content.strip():
        return {"action": "unchanged", "sha": sha}
    if MANAGED_MARKER in existing:
        return {"action": "update", "sha": sha}
    return {"action": "conflict", "sha": sha}


def _target_package(api: GitHub, repo: str) -> dict[str, Any]:
    content, _ = _read_remote(api, repo, "package.json")
    if content is None:
        raise HarnessError(f"{repo}: package.json not found — scaffold needs a Node/Vite target")
    try:
        package = json.loads(content)
    except json.JSONDecodeError as exc:
        raise HarnessError(f"{repo}: invalid package.json: {exc}") from exc
    if not isinstance(package, dict):
        raise HarnessError(f"{repo}: package.json must be an object")
    lock, _ = _read_remote(api, repo, "package-lock.json")
    if lock is None:
        raise HarnessError(
            f"{repo}: package-lock.json not found — npm ci is impossible, scaffold stops"
        )
    return package


def scaffold_target(
    api: GitHub,
    alias: str,
    manifest: dict[str, Any],
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Создать/обновить деплой-workflow в target по его манифесту."""
    deployment = manifest.get("deployment") or {}
    if not deployment:
        raise HarnessError(f"target {alias}: no deployment section — nothing to scaffold")
    if deployment.get("kind") != "github-pages":
        raise HarnessError(
            f"target {alias}: unsupported deployment kind {deployment.get('kind')!r}"
        )
    repo = str(manifest.get("repo") or "")
    if "/" not in repo:
        raise HarnessError(f"target {alias}: manifest repo must be owner/name")
    branch = str(manifest.get("branch") or "main")
    package = _target_package(api, repo)
    commands = build_commands(package)
    base_path = str(
        deployment.get("base_path")
        or "/" + repo.split("/", 1)[1].removesuffix(".git") + "/"
    )
    content = render_workflow(
        name=str(deployment.get("workflow_name") or DEFAULT_WORKFLOW_NAME),
        branch=branch,
        commands=commands,
        artifact_dir=str(deployment.get("artifact_dir") or DEFAULT_ARTIFACT_DIR),
        node_version=str(deployment.get("node_version") or DEFAULT_NODE_VERSION),
        base_path=base_path,
    )
    plan = plan_scaffold(api, repo, content)
    result: dict[str, Any] = {
        "target": alias,
        "repo": repo,
        "path": WORKFLOW_PATH,
        "action": plan["action"],
        "workflow_name": str(deployment.get("workflow_name") or DEFAULT_WORKFLOW_NAME),
        "commands": commands,
        "base_path": base_path,
        "dry_run": bool(dry_run),
    }
    if plan["action"] == "conflict":
        raise HarnessError(
            f"{repo}: {WORKFLOW_PATH} exists and is not harness-managed — "
            "resolve it manually, scaffold will not overwrite it"
        )
    if plan["action"] == "unchanged":
        return result
    if dry_run:
        return result
    api.put(
        f"/repos/{repo}/contents/{WORKFLOW_PATH}",
        {
            "message": "harness: scaffold Pages deploy workflow",
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": branch,
            **({"sha": plan["sha"]} if plan["sha"] else {}),
        },
    )
    return result


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, help="alias из core/targets")
    parser.add_argument("--repo", default="", help="переопределить repo манифеста")
    parser.add_argument("--branch", default="", help="переопределить branch манифеста")
    parser.add_argument("--dry-run", action="store_true", help="только показать план")
    args = parser.parse_args(argv)

    from scripts.common import load_target

    api = GitHub()
    if not api.token:
        print("error: GH_TOKEN is required", file=sys.stderr)
        return 1
    manifest = load_target(args.target)
    if args.repo:
        manifest["repo"] = args.repo
    if args.branch:
        manifest["branch"] = args.branch
    try:
        result = scaffold_target(api, args.target, manifest, dry_run=args.dry_run)
    except HarnessError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
