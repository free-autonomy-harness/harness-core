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
    load_progress,
    parse_state_comment,
    upsert_progress,
)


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
            for comment in reversed(api.issue_comments(repo, number)):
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
