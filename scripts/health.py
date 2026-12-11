#!/usr/bin/env python3
"""core / health: сводка состояния харнеса для Actions summary и логов."""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.common import (  # noqa: E402
    GitHub,
    HarnessError,
    env,
    issue_labels,
    load_progress,
    parse_state_comment,
    upsert_progress,
)

# P4.3: валидатор «отчёт противоречит сам себе». Импорт fail-soft: если
# модуль не импортируется, health продолжает работать без этой проверки.
try:
    from scripts import progress_check  # noqa: E402
except Exception as _progress_check_error:  # noqa: BLE001 — см. fail-soft выше
    progress_check = None  # type: ignore[assignment]
    print(
        f"[health] progress_check unavailable: {_progress_check_error}",
        file=sys.stderr,
    )


def progress_check_line(
    api: GitHub,
    repo: str,
    issue: dict,
    comments: list[dict],
    bot: str,
) -> str:
    """Fail-soft проверка противоречий отчёта одной issue (P4.3).

    Противоречия публикуются одним комментарием с маркером (anti-spam:
    повторный прогон с тем же телом ничего не пишет). Любая ошибка —
    строка в сводке и stderr, но не падение health.
    """
    if progress_check is None:
        return ""
    number = int(issue["number"])
    try:
        contradictions = progress_check.scan_issue(
            comments, issue_labels(issue), bot=bot
        )
        action = progress_check.sync_comment(
            api,
            repo,
            number,
            contradictions,
            bot=bot,
            comments=comments,
        )
    except Exception as exc:  # noqa: BLE001 — проверка не роняет health
        print(f"[progress-check] issue #{number}: fail-soft: {exc}", file=sys.stderr)
        return f"- issue #{number}: проверка противоречий недоступна (fail-soft): {exc}"
    if not contradictions:
        return ""
    print(
        f"[progress-check] issue #{number}: {len(contradictions)} contradiction(s): "
        + "; ".join(contradictions),
        file=sys.stderr,
    )
    return f"- issue #{number}: ОТЧЁТ ПРОТИВОРЕЧИТ СЕБЕ: {len(contradictions)} ({action})"


def heartbeat(api: GitHub, repo: str, issues: list[dict]) -> None:
    """Обновить деталь этапа «агент», чтобы сводка не висела без пояснения."""
    bot = env("HARNESS_BOT_LOGIN") or "free-autonomy-harness-bot[bot]"
    now = datetime.now(timezone.utc)
    for issue in issues:
        number = int(issue["number"])
        comments = api.issue_comments(repo, number)
        for comment in comments:
            if "<!-- harness-run-ledger v1 -->" in str(comment.get("body") or ""):
                try:
                    api.delete_comment(repo, int(comment["id"]))
                except HarnessError:
                    pass
        progress = load_progress(comments, bot)
        agent = progress.get("agent") or {}
        if str(agent.get("state")) != "running":
            continue
        # heartbeat сам обновляет issue.updated_at; длительность считаем от
        # фактического dispatch, как и watchdog.
        raw = str(progress.get("run_started_at") or issue.get("updated_at") or "")
        try:
            started = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            minutes = max(0, int((now - started).total_seconds() // 60))
        except ValueError:
            minutes = 0
        upsert_progress(
            api,
            repo,
            number,
            agent={
                "state": "running",
                "detail": f"агент выполняется ~{minutes} мин, ждём work / notify",
                # Не затираем ссылку на work/agent, поставленную воркером.
                "url": str(agent.get("url") or os.environ.get("WORK_RUN_URL") or ""),
            },
        )


def main() -> int:
    repo = env("GITHUB_REPOSITORY", required=True)
    api = GitHub()

    paused = (api.get_variable(repo, "HARNESS_PAUSED") or "").lower() in {"1", "true", "yes", "on"}
    failures = api.get_variable(repo, "HARNESS_FAILURES") or "0"
    dry_run = (api.get_variable(repo, "HARNESS_DRY_RUN") or "").lower() in {"1", "true", "yes", "on"}

    labels = {
        "blocked": api.list_issues(repo, labels="harness:blocked"),
        "active": api.list_issues(repo, labels="harness:active"),
        "continue": api.list_issues(repo, labels="harness:continue"),
        "task": api.list_issues(repo, labels="harness:task"),
        # dry-run (A/B-эксперимент): dispatch их не запускает, но оператор
        # должен видеть их в обзоре, пока PR ждёт merge-решения.
        "dry-run": api.list_issues(repo, labels="harness:dry-run"),
        # Ниже failed входит в state/plan report: ключ обязан существовать.
        "failed": api.list_issues(repo, labels="harness:failed"),
    }

    lines = [
        "# Harness health",
        f"- paused: **{paused}**",
        f"- failures (агрегат с последнего resume): {failures}",
        f"- dry-run: {dry_run}",
    ]
    for name, issues in labels.items():
        lines.append(f"- {name}: {len(issues)} " + ", ".join(f"#{i['number']}" for i in issues))

    heartbeat(api, repo, labels["active"])

    bot = env("HARNESS_BOT_LOGIN") or "free-autonomy-harness-bot[bot]"
    # State и план должны быть видны и для активной задачи: в issue #10 их не
    #было именно потому, что state создавался только после успешного publish.
    for group in ("active", "continue", "failed", "blocked", "dry-run"):
        for issue in labels[group]:
            number = int(issue["number"])
            state = None
            # Комментарии скачиваются один раз и для state, и для
            # проверки противоречий ниже — лишних GET нет.
            comments = api.issue_comments(repo, number)
            for comment in reversed(comments):
                author = str((comment.get("user") or {}).get("login") or "")
                if bot and author != bot:
                    continue
                parsed = parse_state_comment(str(comment.get("body") or ""))
                if parsed:
                    state = parsed
                    break
            if state:
                plan = state.get("plan")
                steps = len(plan) if isinstance(plan, list) else 0
                try:
                    failures = int(state.get("failures") or 0)
                except (TypeError, ValueError):
                    failures = 0
                lines.append(
                    f"- issue #{number}: iteration {state.get('iteration')}, "
                    f"finished={state.get('finished')}, plan_steps={steps}, "
                    f"failures={failures}, "
                    f"next={str(state.get('next') or '')[:120]}"
                )
            else:
                lines.append(f"- issue #{number}: state-комментарий отсутствует, план не записан")
            # P4.3: отчёт не должен противоречить сам себе. Fail-soft:
            # противоречия — комментарий в issue и лог, не падение цикла.
            check_line = progress_check_line(api, repo, issue, comments, bot)
            if check_line:
                lines.append(check_line)

    if paused or labels["blocked"]:
        lines.insert(1, "## ALERT: harness остановлен или есть заблокированные задачи")

    print("\n".join(lines))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
