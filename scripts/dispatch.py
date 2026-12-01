#!/usr/bin/env python3
"""Dispatch: watchdog, выбор старейшего issue с harness:task, запуск work/agent."""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.common import (  # noqa: E402
    GitHub,
    GitHubError,
    HarnessError,
    env,
    issue_labels,
    load_progress,
    load_target,
    parse_state_comment,
    previous_run_snapshot,
    target_alias,
    truthy,
    upsert_progress,
    upsert_state,
    utcnow,
)


ALLOWED_TASK_AUTHORS = frozenset({"OWNER", "MEMBER", "COLLABORATOR", "CONTRIBUTOR"})


def log(message: str) -> None:
    print(f"[dispatch] {message}", flush=True)


def age_minutes(issue: dict) -> float:
    raw = str(issue.get("updated_at") or "")
    if not raw:
        return 0.0
    try:
        then = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    return (datetime.now(timezone.utc) - then).total_seconds() / 60.0


def run_age_minutes(issue: dict, progress: dict) -> float:
    """Возраст прогона по времени dispatch, а не по issue.updated_at.

    core / health каждые 10 минут редактирует progress-комментарий, а это
    обновляет issue.updated_at. Возраст по updated_at никогда не достигал
    порога — issue #10 висел в active сутки.
    """
    raw = str(progress.get("run_started_at") or "")
    if raw:
        try:
            started = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return max(0.0, (datetime.now(timezone.utc) - started).total_seconds() / 60.0)
        except ValueError:
            pass
    return age_minutes(issue)


def seed_state(previous_state: dict[str, Any] | None) -> dict[str, Any]:
    """Состояние, которое dispatch гарантированно оставляет в issue.

    Незавершённый state (вместе с планом нейросети) сохраняется как есть;
    пустой/завершённый заменяется заготовкой, которую агент дополнит.
    """
    if previous_state and not truthy(str(previous_state.get("finished"))):
        state = dict(previous_state)
        state.setdefault("plan", [])
        return state
    return {
        "iteration": 1,
        "finished": False,
        "plan": [],
        "summary": (
            "Заготовка создана диспетчером. Агент должен составить план "
            "по задаче и записать его в этот комментарий."
        ),
        "next": "Составить план, выполнить первый шаг и обновить состояние.",
    }


def watchdog(api: GitHub, repo: str, active: list[dict]) -> bool:
    """Снять застрявший active, если прогон не завершился за отведённое время."""
    # work/agent имеет таймаут 115 мин: watchdog не должен срабатывать раньше.
    limit = float(env("WATCHDOG_MINUTES", "130"))
    issue = active[0]
    number = int(issue["number"])
    bot = env("HARNESS_BOT_LOGIN") or "free-autonomy-harness-bot[bot]"
    progress = load_progress(api.issue_comments(repo, number), bot)
    minutes = run_age_minutes(issue, progress)
    if minutes < limit:
        return False
    api.remove_label(repo, number, "harness:active")
    api.add_labels(repo, number, ["harness:failed"])
    api.comment(
        repo,
        number,
        f"## Watchdog\n\n`harness:active` висел {minutes:.0f} мин (лимит {limit:.0f}). "
        "Задача помечена `harness:failed` и не будет перезапущена автоматически: "
        "проверьте `work / agent`, затем верните `harness:task` вручную.",
    )
    log(f"watchdog: reset stale active #{number} ({minutes:.0f}m)")
    return True


def resume_publish(api: GitHub, core_repo: str, work_repo: str) -> int:
    """По лейблу harness:publish повторить publish для уже созданного PR."""
    resumed = 0
    for issue in api.list_issues(core_repo, labels="harness:publish"):
        number = int(issue["number"])
        # Повтор publish с force_merge — тоже запись в main: тот же gate.
        association = str(issue.get("author_association") or "").upper()
        if association not in ALLOWED_TASK_AUTHORS:
            api.remove_label(core_repo, number, "harness:publish")
            api.comment(core_repo, number, "Publish отклонён: автор не доверен.")
            continue
        target = target_alias(issue_labels(issue))
        if not target:
            api.comment(core_repo, number, "Нет label `target:<alias>` для повтора publish.")
            api.remove_label(core_repo, number, "harness:publish")
            continue
        try:
            manifest = load_target(target)
        except HarnessError as exc:
            api.comment(core_repo, number, f"Неизвестный target: {exc}")
            api.remove_label(core_repo, number, "harness:publish")
            continue

        run_id = ""
        for pr in api.list_pulls(manifest["repo"], state="open"):
            head = str(pr.get("head", {}).get("ref") or "")
            match = re.fullmatch(rf"harness/issue-{number}-(\d+)", head)
            if match:
                run_id = match.group(1)
                break
        if not run_id:
            api.comment(
                core_repo,
                number,
                "Не найден открытый PR с веткой `harness/issue-<issue>-<run_id>` — нечего переопубликовывать.",
            )
            api.remove_label(core_repo, number, "harness:publish")
            continue

        api.dispatch_workflow(
            core_repo,
            "publish.yml",
            api.default_branch(core_repo),
            {
                "target": target,
                "issue": number,
                "run_id": run_id,
                "work_repo": work_repo,
                "force_merge": "true",
            },
        )
        api.remove_label(core_repo, number, "harness:publish")
        api.comment(core_repo, number, f"Publish перезапущен по лейблу (run `{run_id}`).")
        log(f"resumed publish #{number} target={target} run={run_id}")
        resumed += 1
    return resumed


def main() -> int:
    core_repo = env("GITHUB_REPOSITORY", required=True)
    owner = core_repo.split("/", 1)[0]
    work_repo = env("WORK_REPO") or f"{owner}/harness-work"
    api = GitHub()
    # Лейблы создаются сами — чтобы новый механизм не требовал ручного bootstrap.
    api.ensure_label(core_repo, "harness:publish", "0e8a16", "replay publish для открытого PR")
    api.ensure_label(core_repo, "harness:continue", "fbca04", "продолжить многошаговую задачу")
    api.ensure_label(
        core_repo, "harness:needs-labels", "fbca04", "guard ждёт allow-deps / allow-tests"
    )

    if truthy(api.get_variable(core_repo, "HARNESS_PAUSED")):
        log("HARNESS_PAUSED=true, skip")
        return 0

    resumed = resume_publish(api, core_repo, work_repo)
    if resumed:
        log(f"resumed {resumed} publish(es)")

    active = api.list_issues(core_repo, labels="harness:active")
    if active:
        if watchdog(api, core_repo, active):
            active = []
        else:
            log(f"already active: #{active[0]['number']}, skip")
            return 0

    issues = api.list_issues(core_repo, labels="harness:task")
    continuing = api.list_issues(core_repo, labels="harness:continue")
    merged = {int(i["number"]): i for i in issues + continuing}
    issues = sorted(merged.values(), key=lambda i: (str(i.get("updated_at") or ""), int(i["number"])))
    if not issues:
        log("no harness:task issues")
        return 0

    work_ref = api.default_branch(work_repo)
    for issue in issues:
        number = int(issue["number"])
        # Только доверенные авторы могут запускать агента. crowd-issues
        # с лейблом harness:task от посторонних не допускаем.
        association = str(issue.get("author_association") or "").upper()
        if association not in ALLOWED_TASK_AUTHORS:
            api.remove_label(core_repo, number, "harness:task")
            api.add_labels(core_repo, number, ["harness:failed"])
            api.comment(
                core_repo,
                number,
                f"Задача отклонена: author_association=`{association}`. "
                "Запускать агента могут только владелец, участники организации и коллабораторы.",
            )
            log(f"issue #{number}: author {association} is not allowed, skipped")
            continue
        labels = issue_labels(issue)
        if "harness:blocked" in labels or "harness:failed" in labels:
            continue
        target = target_alias(labels)
        if not target:
            match = re.match(r"\s*\[([a-z0-9_-]+)\]", str(issue.get("title") or ""), re.IGNORECASE)
            if match:
                target = match.group(1)
                api.add_labels(core_repo, number, [f"target:{target}"])
        if not target:
            api.add_labels(core_repo, number, ["harness:failed"])
            api.remove_label(core_repo, number, "harness:task")
            api.comment(core_repo, number, "Нет label `target:<alias>` и префикса `[alias]` в title.")
            continue

        try:
            manifest = load_target(target)
        except HarnessError as exc:
            api.add_labels(core_repo, number, ["harness:failed"])
            api.remove_label(core_repo, number, "harness:task")
            api.comment(core_repo, number, f"Неизвестный target: {exc}")
            continue

        target_repo = manifest["repo"]
        # Многошаговая задача продолжается с ветки предыдущего прогона,
        # чтобы патч накапливался. Первый прогон стартует с task-ветки.
        iterative = "harness:continue" in labels
        continue_branch = f"harness/issue-{number}-continue"
        task_branch = f"harness/issue-{number}"
        base_branch = manifest["branch"]
        # Ветка -continue существует только после реального многошагового
        # прогона. Используем её и без лейбла: после resume/ошибки publish
        # накопленный код не должен теряться и агент не должен начинать с main.
        candidates = [continue_branch, task_branch]
        base_sha = ""
        for candidate in candidates:
            try:
                base_sha = api.branch_sha(target_repo, candidate)
                base_branch = candidate
                log(f"using branch {candidate} as base")
                break
            except GitHubError as exc:
                if exc.status != 404:
                    raise
        if not base_sha:
            base_sha = api.branch_sha(target_repo, manifest["branch"])
        api.add_labels(core_repo, number, ["harness:active"])
        api.remove_label(core_repo, number, "harness:task")
        if iterative:
            api.remove_label(core_repo, number, "harness:continue")

        os.environ["WORK_RUN_REPO"] = work_repo
        # Архив прошлого прогона уходит в тот же комментарий, чтобы в issue
        # был один живой отчёт со ссылками, а не отдельное «старое» сообщение.
        existing_comments = api.issue_comments(core_repo, number)
        bot_login = env("HARNESS_BOT_LOGIN") or "free-autonomy-harness-bot[bot]"

        # Состояние/план обязаны существовать в issue с момента dispatch, а не
        # только после успешного publish. Иначе при падении агента в issue
        # остаётся только старый прогресс и оператору приходится писать план
        # вручную. Существующий незавершённый state (и план в нём) сохраняем.
        previous_state: dict[str, Any] | None = None
        for comment in reversed(existing_comments):
            author = str((comment.get("user") or {}).get("login") or "")
            if bot_login and author != bot_login:
                continue
            parsed = parse_state_comment(str(comment.get("body") or ""))
            if parsed is not None:
                previous_state = parsed
                break
        state_action = upsert_state(
            api, core_repo, number, seed_state(previous_state), bot_login=bot_login
        )
        log(f"issue #{number}: state {state_action} by dispatch")

        # Удаляем отдельные комментарии-архивы старой версии: теперь архив
        # лежит внутри живого progress-комментария.
        for comment in existing_comments:
            if "<!-- harness-run-ledger v1 -->" in str(comment.get("body") or ""):
                try:
                    api.delete_comment(core_repo, int(comment["id"]))
                except HarnessError as exc:
                    log(f"cannot delete legacy ledger comment: {exc}")
        previous = previous_run_snapshot(load_progress(existing_comments, bot_login))
        reset_updates: dict[str, Any] = {"previous_run": previous} if previous else {}
        upsert_progress(
            api,
            core_repo,
            number,
            **reset_updates,
            # Явное время запуска: watchdog читает его, а не issue.updated_at,
            # который обновляется каждые 10 минут heartbeat'ом health.
            run_started_at=utcnow(),
            queued={"state": "done", "detail": f"target: `{target}`"},
            dispatch={"state": "running", "detail": f"base `{base_sha[:12]}`"},
            agent={"state": "pending"},
            patch={"state": "pending"},
            verify={"state": "pending"},
            pr={"state": "pending"},
            external={"state": "pending"},
            merge={"state": "pending"},
            done={"state": "pending"},
        )

        try:
            api.dispatch_workflow(
                work_repo,
                "agent.yml",
                work_ref,
                {
                    "target": target,
                    "issue": number,
                    "base_sha": base_sha,
                    "issue_repo": core_repo,
                    "target_repo": target_repo,
                    "target_branch": base_branch,
                    # work/agent отклоняет патч, если проверки target не прошли,
                    # и пробует следующий маршрут до вызова publish.
                    "verify_json": json.dumps(manifest.get("verify", [])),
                },
            )
        except (GitHubError, HarnessError) as exc:
            api.remove_label(core_repo, number, "harness:active")
            api.add_labels(core_repo, number, ["harness:task", "harness:failed"])
            upsert_progress(
                api, core_repo, number,
                dispatch={"state": "failed", "detail": str(exc)[:160]},
            )
            api.comment(core_repo, number, f"Не удалось запустить `work/agent`: {exc}")
            return 1

        upsert_progress(
            api, core_repo, number,
            dispatch={"state": "done", "detail": "work/agent dispatch'ован"},
            agent={"state": "running", "detail": "ожидаем запуск контейнера"},
        )
        log(f"dispatched #{number} target={target} base={base_sha[:12]} -> {work_repo}")
        return 0

    log("no runnable issues")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
