#!/usr/bin/env python3
"""A3 groundwork: дневной дайджест автономного цикла harness.

Скрипт только собирает факты из GitHub и рендерит их в короткий
markdown-дайджест для оператора (никаких решений он не принимает):

- Очередь: открытые issue с меткой ``harness:backlog`` (количество + titles до 10);
- Активные: открытые issue с ``harness:task`` или ``harness:continue``
  (issue с обеими метками попадает в список один раз);
- Провалы: открытые issue с ``harness:failed``;
- Последние прогоны: workflow runs target-репозитория (до 10).

Модуль самодостаточен: только stdlib (urllib), без scripts.common.

CLI::

    python scripts/daily.py --issue-repo o/core --target-repo o/sandbox \
        --comment-issue N [--out file.md]

Дайджест печатается в stdout, при ``--out`` дополнительно записывается в
файл, при ``--comment-issue`` публикуется комментарием в указанный issue
репозитория ``--issue-repo``.
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

API_URL = "https://api.github.com"
USER_AGENT = "free-autonomy-harness"
API_VERSION = "2022-11-28"
ACCEPT = "application/vnd.github+json"
REQUEST_TIMEOUT = 30

BACKLOG_LABEL = "harness:backlog"
ACTIVE_LABELS = ("harness:task", "harness:continue")
FAILED_LABEL = "harness:failed"
BACKLOG_TITLES_LIMIT = 10
RUNS_LIMIT = 10
# Маркер сводок тестирующего юзера в дневнике (A3).
TEST_USER_MARKER = "<!-- test-user:verdict -->"
TEST_USER_LIMIT = 10


class GitHubError(RuntimeError):
    """Ошибка GitHub API (статус и URL), безопасная для показа в логах."""


class GitHub:
    """Минимальный клиент GitHub REST API на stdlib urllib.

    Заголовки каждого запроса: Bearer-токен (если есть), Accept
    ``application/vnd.github+json``, User-Agent ``free-autonomy-harness``,
    ``X-GitHub-Api-Version: 2022-11-28``.
    """

    def __init__(self, token: str | None = None, api: str = API_URL) -> None:
        self.token = (
            token
            or os.environ.get("GH_TOKEN")
            or os.environ.get("GITHUB_TOKEN")
            or ""
        ).strip()
        self.api = api.rstrip("/")

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        data: Any = None,
    ) -> Any:
        """Один HTTP-запрос; вернуть разобранный JSON (None для пустого тела)."""
        url = path if path.startswith("http") else self.api + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {
            "Accept": ACCEPT,
            "User-Agent": USER_AGENT,
            "X-GitHub-Api-Version": API_VERSION,
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        body = None
        if data is not None:
            body = json.dumps(data).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                payload = response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            raise GitHubError(f"GitHub API {exc.code} for {url}: {detail[:500]}") from exc
        except urllib.error.URLError as exc:
            raise GitHubError(f"network error for {url}: {exc.reason}") from exc
        if not payload:
            return None
        return json.loads(payload)

    # ------------------------------------------------------------------ issues
    def get_issue(self, repo: str, number: int) -> dict[str, Any]:
        """Одно issue: GET /repos/{repo}/issues/{number}."""
        return self._request("GET", f"/repos/{repo}/issues/{number}")

    def list_issues(
        self,
        repo: str,
        labels: list[str] | None = None,
        state: str = "open",
    ) -> list[dict[str, Any]]:
        """Список issue; метки передаются одной строкой через запятую.

        GitHub отдаёт issue, у которых есть ВСЕ перечисленные метки, поэтому
        разнородные группы (task/continue) запрашиваются по одной метке.
        Pull request'ы (тот же эндпоинт) отфильтровываются по ключу pull_request.
        """
        params = {"state": state, "per_page": "100"}
        if labels:
            params["labels"] = ",".join(labels)
        raw = self._request("GET", f"/repos/{repo}/issues", params=params) or []
        return [item for item in raw if "pull_request" not in item]

    def comment(self, repo: str, number: int, body: str) -> dict[str, Any]:
        """Комментарий в issue: POST /repos/{repo}/issues/{number}/comments."""
        return self._request(
            "POST", f"/repos/{repo}/issues/{number}/comments", data={"body": body}
        )

    def issue_comments(self, repo: str, number: int, per_page: int = 100) -> list[dict[str, Any]]:
        """Комментарии issue: GET /repos/{repo}/issues/{number}/comments."""
        raw = self._request(
            "GET",
            f"/repos/{repo}/issues/{number}/comments",
            params={"per_page": str(int(per_page))},
        ) or []
        return [item for item in raw if isinstance(item, dict)]

    # ----------------------------------------------------------------- actions
    def list_workflow_runs(self, repo: str, per_page: int = 30) -> dict[str, Any]:
        """Последние прогоны Actions: GET /repos/{repo}/actions/runs."""
        return self._request(
            "GET",
            f"/repos/{repo}/actions/runs",
            params={"per_page": str(int(per_page))},
        ) or {}


# Ключи полей в сводке тест-юзера (русские подписи -> технические ключи).
TEST_USER_FIELDS = {
    "Проект": "project",
    "Вердикт": "verdict",
    "Дата": "date",
    "Расхождений": "mismatches",
    "Новых задач": "tasks",
    "Живой URL": "live_url",
    "Ишью": "issue_url",
}


def parse_test_user_fields(body: str) -> dict[str, str]:
    """Разобрать сводку тест-юзера в словарь полей.

    Формат (пишет `work/scripts/test_user.py`):

        <!-- test-user:verdict -->
        - Проект: sandbox
        - Вердикт: done ✅
        - Расхождений: 0

    Неизвестные подписи игнорируются, числа-«слова» остаются строками —
    парсер не должен падать из-за формата.
    """
    fields: dict[str, str] = {}
    for line in body.splitlines():
        text = line.strip()
        if not text.startswith("-"):
            continue
        text = text.lstrip("-").strip()
        if ":" not in text:
            continue
        label, value = text.split(":", 1)
        key = TEST_USER_FIELDS.get(label.strip())
        if key:
            fields[key] = value.strip()
    return fields


def collect_test_user_verdicts(
    gh: GitHub,
    issue_repo: str,
    diary_issue: int | None,
    *,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Последние вердикты тестирующего юзера из дневника.

    Тест-юзер пишет в дневник короткую сводку с маркером
    `<!-- test-user:verdict -->` — отсюда дневной дайджест знает, что
    произошло с живыми проектами (A3: интеграция test-user в diary).
    """
    if not diary_issue:
        return []
    try:
        comments = gh.issue_comments(issue_repo, int(diary_issue))
    except GitHubError:
        return []
    out: list[dict[str, Any]] = []
    for comment in reversed(comments):
        body = str(comment.get("body") or "")
        if TEST_USER_MARKER not in body:
            continue
        fields = parse_test_user_fields(body)
        out.append({
            "at": str(comment.get("created_at") or ""),
            "url": str(comment.get("html_url") or ""),
            "summary": ", ".join(
                f"{key}={value}" for key, value in fields.items() if value
            ),
            **fields,
        })
        if len(out) >= limit:
            break
    return out


def _title(issue: dict[str, Any]) -> str:
    """Безопасно достать заголовок issue (API может вернуть null)."""
    return str(issue.get("title") or "")


def collect_digest(
    gh: GitHub,
    issue_repo: str,
    target_repo: str,
    diary_issue: int | None = None,
    run_sources: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Собрать факты для дневного дайджеста (без интерпретации).

    Возвращает словарь вида::

        {
            "issue_repo": "o/core",
            "target_repo": "o/sandbox",
            "backlog": {"count": 3, "titles": ["...", ...]},  # titles: до 10
            "active": ["задача A", "продолжение B"],  # task/continue, без дублей
            "failed": ["упавшая C"],
            "runs": [{"id": ..., "name": ..., "status": ...,
                      "conclusion": ..., "created_at": ...,
                      "project": "sandbox"}, ...],  # до 10
            "test_user": [{"project": ..., "verdict": ..., ...}, ...],
        }

    Активные запрашиваются двумя вызовами (по одной метке) и схлопываются
    по номеру issue: иначе issue с метками task+continue дублировалось бы
    в списке. `run_sources` — список ``{"alias": ..., "repo": ...}`` живых
    проектов: прогоны сливаются со всех репозиториев, сортируются по времени
    (свежие сверху) и обрезаются до RUNS_LIMIT. Живой баг мульти-target:
    раньше брали только первый проект из `targets/*.yml` — с появлением
    второй песочницы (`lab`) прогоны sandbox пропадали из дайджеста.
    Без `run_sources` используется один `target_repo` (совместимость,
    project = короткое имя репо). `diary_issue` — issue-дневник со сводками
    тестирующего юзера (A3); отсутствие дневника не ломает дайджест.
    """
    backlog_issues = gh.list_issues(issue_repo, labels=[BACKLOG_LABEL], state="open")
    active_issues: dict[int, str] = {}
    for label in ACTIVE_LABELS:
        for issue in gh.list_issues(issue_repo, labels=[label], state="open"):
            number = int(issue.get("number") or 0)
            if number and number not in active_issues:
                active_issues[number] = _title(issue)
    failed_issues = gh.list_issues(issue_repo, labels=[FAILED_LABEL], state="open")
    sources = run_sources if run_sources else [
        {"alias": str(target_repo).rsplit("/", 1)[-1], "repo": target_repo},
    ]
    merged_runs: list[dict[str, Any]] = []
    seen_run_ids: set[Any] = set()
    for source in sources:
        alias = str(source.get("alias") or "").strip()
        repo = str(source.get("repo") or "").strip()
        if not repo:
            continue
        payload = gh.list_workflow_runs(repo)
        for run in (payload or {}).get("workflow_runs") or []:
            run_id = run.get("id")
            if run_id in seen_run_ids:
                continue
            seen_run_ids.add(run_id)
            merged_runs.append(
                {
                    "id": run_id,
                    "name": run.get("name"),
                    "status": run.get("status"),
                    "conclusion": run.get("conclusion"),
                    "created_at": run.get("created_at"),
                    "project": alias or repo,
                }
            )
    merged_runs.sort(
        key=lambda run: str(run.get("created_at") or ""), reverse=True
    )
    runs = merged_runs[:RUNS_LIMIT]
    test_user = collect_test_user_verdicts(gh, issue_repo, diary_issue)
    return {
        "issue_repo": issue_repo,
        "target_repo": target_repo,
        "backlog": {
            "count": len(backlog_issues),
            "titles": [
                _title(issue) for issue in backlog_issues[:BACKLOG_TITLES_LIMIT]
            ],
        },
        "active": list(active_issues.values()),
        "failed": [_title(issue) for issue in failed_issues],
        "runs": runs,
        "test_user": test_user,
    }


def _cell(value: Any) -> str:
    """Значение ячейки markdown-таблицы: None/пустое → «—», '|' экранируем."""
    text = "" if value is None else str(value).strip()
    text = text.replace("|", "\\|")
    return text or "—"


def render_digest(digest: dict[str, Any], *, date_iso: str) -> str:
    """Собрать markdown дайджеста; пустые секции помечаются «—».

    date_iso (например ``2026-12-03``) подставляется в заголовок и передаётся
    отдельно, чтобы рендер оставался чистой функцией от данных и даты.
    """
    lines: list[str] = [f"# Дневной дайджест {date_iso}"]

    backlog = digest.get("backlog") or {}
    backlog_titles = [str(title) for title in (backlog.get("titles") or [])]
    count = int(backlog.get("count") or 0)
    lines += ["", "## Очередь"]
    if count or backlog_titles:
        lines.append(f"Всего в очереди: {count}")
        lines.extend(f"- {title}" for title in backlog_titles)
    else:
        lines.append("—")

    for section, key in (("Активные", "active"), ("Провалы", "failed")):
        items = [str(item) for item in (digest.get(key) or [])]
        lines += ["", f"## {section}"]
        if items:
            lines.extend(f"- {item}" for item in items)
        else:
            lines.append("—")

    runs = digest.get("runs") or []
    lines += ["", "## Последние прогоны"]
    if runs:
        lines += [
            "| проект | id | workflow | status | conclusion | created_at |",
            "|---|---|---|---|---|---|",
        ]
        for run in runs:
            lines.append(
                f"| {_cell(run.get('project'))} | {_cell(run.get('id'))} "
                f"| {_cell(run.get('name'))} | {_cell(run.get('status'))} "
                f"| {_cell(run.get('conclusion'))} | {_cell(run.get('created_at'))} |"
            )
    else:
        lines.append("—")

    verdicts = digest.get("test_user") or []
    lines += ["", "## Тестирующий юзер"]
    if verdicts:
        lines += [
            "| проект | вердикт | расхождений | задач | дата |",
            "|---|---|---|---|---|",
        ]
        for item in verdicts:
            lines.append(
                f"| {_cell(item.get('project'))} | {_cell(item.get('verdict'))} "
                f"| {_cell(item.get('mismatches'))} | {_cell(item.get('tasks'))} "
                f"| {_cell(item.get('date'))} |"
            )
    else:
        lines.append("—")

    return "\n".join(lines) + "\n"


def enumerate_projects(targets_dir: Path) -> list[dict[str, Any]]:
    """Живые проекты из core/targets/*.yml: alias, repo, live_url, founding_issue.

    Источник истины — манифесты; тестирующий юзер получает ровно эти данные.
    Проект без deployment.url в daily не попадает (нечего показывать глазами).
    """
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - PyYAML в requirements.txt
        raise GitHubError(f"PyYAML required for targets scan: {exc}") from exc
    projects: list[dict[str, Any]] = []
    for path in sorted(Path(targets_dir).glob("*.yml")):
        try:
            manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            raise GitHubError(f"cannot parse {path}: {exc}") from exc
        if not isinstance(manifest, dict):
            continue
        deployment = manifest.get("deployment") or {}
        url = str(deployment.get("url") or "").strip()
        if not url:
            continue
        projects.append(
            {
                "alias": str(manifest.get("alias") or path.stem),
                "repo": str(manifest.get("repo") or ""),
                "live_url": url,
                "founding_issue": manifest.get("founding_issue"),
            }
        )
    return projects


def main(argv: list[str] | None = None) -> int:
    """CLI: собрать дайджест, напечатать, записать файл, прокомментировать issue."""
    parser = argparse.ArgumentParser(
        description="Дневной дайджест автономного цикла harness (A3 groundwork)"
    )
    parser.add_argument("--issue-repo", required=True,
                        help="репозиторий с issue (owner/name)")
    parser.add_argument("--target-repo", required=True,
                        help="target-репозиторий, по которому берутся workflow runs (owner/name)")
    parser.add_argument("--comment-issue", type=int, default=None,
                        help="номер issue, в который опубликовать дайджест комментарием")
    parser.add_argument("--diary-issue", type=int, default=None,
                        help="issue-дневник: откуда берутся сводки тестирующего юзера")
    parser.add_argument("--out", type=Path, default=None,
                        help="файл для записи markdown дайджеста")
    parser.add_argument("--list-projects", action="store_true",
                        help="перечислить живые проекты из core/targets (для daily workflow)")
    parser.add_argument("--targets-dir", type=Path, default=None,
                        help="каталог манифестов (по умолчанию core/targets рядом с модулем)")
    args = parser.parse_args(argv)

    if args.list_projects:
        targets_dir = args.targets_dir or (Path(__file__).resolve().parents[1] / "targets")
        print(json.dumps(enumerate_projects(targets_dir), ensure_ascii=False, indent=2))
        return 0

    gh = GitHub()
    digest = collect_digest(
        gh, args.issue_repo, args.target_repo, diary_issue=args.diary_issue
    )
    date_iso = datetime.now(timezone.utc).date().isoformat()
    markdown = render_digest(digest, date_iso=date_iso)

    print(markdown, end="")
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(markdown, encoding="utf-8")
    if args.comment_issue is not None:
        gh.comment(args.issue_repo, args.comment_issue, markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
