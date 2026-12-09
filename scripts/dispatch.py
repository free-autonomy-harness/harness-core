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
    DEFAULT_BOT_LOGIN,
    GitHub,
    GitHubError,
    HarnessError,
    auto_grant_labels,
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
# Доверенные боты харнеса. Тестирующий юзер и Manage App создают задачи
# своими же токенами: у таких issue author_association=NONE (бот не участник
# org), хотя автор доверенный. Без этого автономный цикл упирается в свой же
# guard: тест-юзер кладёт находку в backlog -> daily продвигает её в task ->
# dispatch отклоняет как «недоверенного автора» и вешает harness:failed.
# Список расширяется env HARNESS_TRUSTED_BOTS (через запятую).
TRUSTED_BOT_AUTHORS = frozenset(
    {
        "free-autonomy-harness-bot[bot]",
        "free-autonomy-harness-settings[bot]",
    }
)


def trusted_bot(login: str) -> bool:
    """Логин доверенного бота харнеса."""
    name = str(login or "").strip().lower()
    if not name:
        return False
    extra = {
        item.strip().lower()
        for item in (os.environ.get("HARNESS_TRUSTED_BOTS") or "").split(",")
        if item.strip()
    }
    return name in TRUSTED_BOT_AUTHORS or name in extra


def author_allowed(association: str, login: str = "") -> bool:
    """Может ли автор запускать агента: участник org/владелец или доверенный бот."""
    if str(association or "").upper() in ALLOWED_TASK_AUTHORS:
        return True
    return trusted_bot(login)
# Пять маршрутов дают 415 мин только на preflight+model calls. Notify должен
# завершить active и при принудительной остановке work/job (hard limit 360 мин);
# watchdog 450 мин — резерв на потерянный notify с запасом на setup/verify.
DEFAULT_WATCHDOG_MINUTES = 450
COMMENT_COMMANDS = {
    "/harness run": "harness:task",
    "/harness start": "harness:task",
    "/harness retry": "harness:task",
    "/harness continue": "harness:continue",
    "/harness publish": "harness:publish",
}
QUEUE_LABELS = ("harness:task", "harness:continue")
# A/B-эксперимент (живые issues 18–23): publish в dry-run ставит
# `harness:dry-run` (PR создан, merge ждёт решения оператора) и НЕ снимает
# `harness:task`, часто рядом остаётся и `harness:failed`. Без отдельной
# обработки dispatch после снятия HARNESS_PAUSED гнал бы по ним обычный
# shadow-прогон (task+failed выглядит как ручной retry) и ломал эксперимент.
# Лейблы при скипе не трогаем: задача остаётся видна в watchdog/health, а
# снятие `harness:dry-run` (оператором или `core / resume`) возвращает её
# в обычную очередь.
DRY_RUN_LABEL = "harness:dry-run"
DRY_RUN_PENDING_DETAIL = "dry-run: PR ждёт решения оператора"


# P5.1: сколько прогонов разрешено одновременно (= числу ключей).
# Worker'ы получают ключ по issue % N (см. work/scripts/key_slots.py);
# здесь только лимит и тот же слот для передачи в work/agent.
def key_slots_limit() -> int:
    raw = (os.environ.get("HARNESS_KEY_SLOTS") or "1").strip()
    try:
        slots = int(raw)
    except ValueError:
        log(f"HARNESS_KEY_SLOTS={raw!r} — не число, используем 1 слот")
        return 1
    if slots < 1:
        log(f"HARNESS_KEY_SLOTS={slots} < 1 — используем 1 слот")
        return 1
    return slots


def key_slot(issue: int, slots: int) -> int:
    """Слот ключа для issue: issue % N, где 0 → N (как в work/scripts/key_slots.py)."""
    if slots < 1:
        return 1
    return issue % slots or slots


def log(message: str) -> None:
    print(f"[dispatch] {message}", flush=True)


def verify_payload(manifest: dict[str, Any]) -> str:
    """JSON для work/agent: явные проверки манифеста + заявленные профили.

    Профили нужны агенту ЗАРАНЕЕ: core-профиль node-app гоняет unit-тесты с
    --coverage (нужен vitest coverage provider), а внешний verifier требует
    @playwright/test и trusted browser smoke. Живой баг lab issue-16
    (run 47394058130): агент сделал корректное приложение по манифестным
    проверкам, но publish упал на node-app:unit-coverage — в промпте этих
    требований не было.

    Профиль берётся из поля `profile:` (static-site|node-app) и/или списка
    `profiles:`; если не объявлен — профиль определится по содержимому
    checkout'а, и подсказки по нему заранее неизвестны.
    """
    from verify.profiles import manifest_profiles  # noqa: E402

    return json.dumps(
        {
            "checks": manifest.get("verify", []),
            "profiles": manifest_profiles(manifest),
        }
    )


def comment_label(event: dict[str, Any]) -> str | None:
    """Разобрать доверенную issue-command; bot/PR/обычные комментарии игнорировать."""
    issue = event.get("issue") or {}
    comment = event.get("comment") or {}
    if not isinstance(issue, dict) or not isinstance(comment, dict) or issue.get("pull_request"):
        return None
    author = comment.get("user") or {}
    login = str(author.get("login") or "")
    if (
        str(author.get("type") or "").lower() == "bot"
        or login.lower() == DEFAULT_BOT_LOGIN.lower()
        or login.lower().endswith("[bot]")
    ):
        return None
    association = str(comment.get("author_association") or "").upper()
    if association not in ALLOWED_TASK_AUTHORS:
        return None
    first_line = next(
        (line.strip().lower() for line in str(comment.get("body") or "").splitlines() if line.strip()),
        "",
    )
    return COMMENT_COMMANDS.get(first_line)


def apply_comment_command(api: GitHub, repo: str, event: dict[str, Any]) -> bool:
    """Применить `/harness …` до обычного прохода очереди в этом же workflow."""
    label = comment_label(event)
    if label is None:
        return False
    number = int((event.get("issue") or {})["number"])
    issue = api.get_issue(repo, number)
    labels = set(issue_labels(issue))
    if label in QUEUE_LABELS and DRY_RUN_LABEL in labels:
        # dry-run задача A/B-эксперимента: команда не должна ни ретраить её
        # (снимать harness:failed), ни ставить queued=running. Возврат в
        # очередь — только снятием harness:dry-run оператором или core / resume.
        upsert_progress(
            api,
            repo,
            number,
            queued={"state": "pending", "detail": DRY_RUN_PENDING_DETAIL},
        )
        log(f"issue #{number}: {label} command ignored in dry-run state")
        return True
    if label in QUEUE_LABELS and (
        "harness:blocked" in labels or "harness:active" in labels or "harness:done" in labels
    ):
        upsert_progress(
            api,
            repo,
            number,
            queued={
                "state": "pending",
                "detail": "active/terminal state не изменён; используйте resume или дождитесь publish",
            },
        )
        log(f"issue #{number}: {label} command ignored in current state")
        return True

    if label in QUEUE_LABELS:
        # Старый failure снимаем ДО queue-label: событие issues:labeled не
        # должно попасть в промежуточное task+failed.
        for stale in ("harness:task", "harness:continue", "harness:failed"):
            if stale != label:
                api.remove_label(repo, number, stale)
    api.add_labels(repo, number, [label])
    detail = "publish запрошен комментарием" if label == "harness:publish" else "запуск запрошен комментарием"
    upsert_progress(api, repo, number, queued={"state": "running", "detail": detail})
    log(f"issue #{number}: comment command -> {label}")
    return True


def fail_issue(api: GitHub, repo: str, number: int, reason: str, *, stage: str = "dispatch") -> None:
    """Перейти в failed без одновременно живого queue-label."""
    for label in ("harness:active", "harness:task", "harness:continue"):
        api.remove_label(repo, number, label)
    api.add_labels(repo, number, ["harness:failed"])
    upsert_progress(
        api,
        repo,
        number,
        **{
            stage: {"state": "failed", "detail": reason[:160]},
            "done": {"state": "failed", "detail": "нужен retry или core / resume"},
        },
    )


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


def acknowledge_manual_retry(
    api: GitHub, repo: str, issue: int, labels: list[str]
) -> list[str]:
    """Явный `harness:task` снимает terminal failed и возвращает issue в очередь.

    `harness:blocked` по-прежнему обрабатывается отдельно и не обходится retry.
    """
    if "harness:failed" not in labels or "harness:task" not in labels:
        return labels
    api.remove_label(repo, issue, "harness:failed")
    upsert_progress(
        api,
        repo,
        issue,
        queued={"state": "running", "detail": "ручной retry по `harness:task`"},
        done={"state": "pending"},
    )
    log(f"issue #{issue}: manual retry clears harness:failed")
    return [name for name in labels if name != "harness:failed"]


def watchdog(api: GitHub, repo: str, active: list[dict]) -> bool:
    """Снять застрявшие active, если прогон не завершился за отведённое время.

    С P5.1 активных может быть несколько (по числу слотов) — проверяем все.
    Возвращает True, если хотя бы один active был снят.
    """
    # Должен быть позже принудительного завершения всей цепочки work + notify.
    limit = float(env("WATCHDOG_MINUTES", str(DEFAULT_WATCHDOG_MINUTES)))
    bot = env("HARNESS_BOT_LOGIN") or "free-autonomy-harness-bot[bot]"
    reset = False
    for issue in active:
        number = int(issue["number"])
        progress = load_progress(api.issue_comments(repo, number), bot)
        minutes = run_age_minutes(issue, progress)
        if minutes < limit:
            continue
        for label in ("harness:active", "harness:task", "harness:continue"):
            api.remove_label(repo, number, label)
        api.add_labels(repo, number, ["harness:failed"])
        upsert_progress(
            api,
            repo,
            number,
            agent={"state": "failed", "detail": "watchdog остановил ожидание work/agent"},
            done={
                "state": "failed",
                "detail": f"watchdog: активность {minutes:.0f} мин, лимит {limit:.0f} мин",
            },
            run_ended_at=utcnow(),
        )
        api.comment(
            repo,
            number,
            f"## Watchdog\n\n`harness:active` висел {minutes:.0f} мин (лимит {limit:.0f}). "
            "Задача помечена `harness:failed` и не будет перезапущена автоматически: "
            "проверьте `work / agent`, затем верните `harness:task` вручную.",
        )
        log(f"watchdog: reset stale active #{number} ({minutes:.0f}m)")
        reset = True
    return reset


def resume_publish(api: GitHub, core_repo: str, work_repo: str) -> int:
    """По лейблу harness:publish повторить publish для уже созданного PR."""
    resumed = 0
    for issue in api.list_issues(core_repo, labels="harness:publish"):
        number = int(issue["number"])
        # Повтор publish с force_merge — тоже запись в main: тот же gate.
        association = str(issue.get("author_association") or "").upper()
        if not author_allowed(association, (issue.get("user") or {}).get("login", "")):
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
        upsert_progress(
            api,
            core_repo,
            number,
            verify={"state": "running", "detail": f"publish повторён для run `{run_id}`"},
            done={"state": "running", "detail": "ожидаем core / publish"},
        )
        api.comment(core_repo, number, f"Publish перезапущен по лейблу (run `{run_id}`).")
        log(f"resumed publish #{number} target={target} run={run_id}")
        resumed += 1
    return resumed


def promote_subissues(api: GitHub, repo: str) -> list[int]:
    """P4.8: саб-ишью тест-юзера — немедленно в task (не ждут daily).

    Маркер саб-ишью — строка ``Родитель: owner/repo#N`` в теле (её пишет
    ``work/scripts/test_user.py:task_body``). Дневной кап 1/день/проект
    остаётся только для новых идей из daily; находки тест-юзера идут в
    работу сразу, по порядку (выбор далее — от старейшей по created_at).
    """
    promoted: list[int] = []
    for issue in api.list_issues(repo, labels="harness:backlog"):
        body = str(issue.get("body") or "")
        if "Родитель: " not in body:
            continue
        number = int(issue["number"])
        api.post(f"/repos/{repo}/issues/{number}/labels", {"labels": ["harness:task"]})
        log(f"promote subissue #{number}: backlog -> task (test-user)")
        promoted.append(number)
    return promoted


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

    if env("GITHUB_EVENT_NAME") == "issue_comment":
        event_path = env("GITHUB_EVENT_PATH", required=True)
        event = json.loads(Path(event_path).read_text(encoding="utf-8"))
        apply_comment_command(api, core_repo, event)

    paused = truthy(api.get_variable(core_repo, "HARNESS_PAUSED"))
    promote_subissues(api, core_repo)
    issues = api.list_issues(core_repo, labels="harness:task")
    continuing = api.list_issues(core_repo, labels="harness:continue")
    merged = {int(i["number"]): i for i in issues + continuing}
    # Heartbeat/summary меняют updated_at; очередь от этого не должна перескакивать.
    issues = sorted(merged.values(), key=lambda i: (str(i.get("created_at") or ""), int(i["number"])))
    for queued in issues:
        number = int(queued["number"])
        labels = issue_labels(queued)
        if DRY_RUN_LABEL in labels:
            # dry-run — это не «готов к retry» и не «ожидает dispatch»:
            # PR уже создан, решение за оператором. Проверка стоит ПЕРЕД
            # веткой failed, иначе dry-run+failed выглядел бы как задача,
            # ждущая retry.
            upsert_progress(
                api,
                core_repo,
                number,
                queued={"state": "pending", "detail": DRY_RUN_PENDING_DETAIL},
            )
            continue
        if "harness:blocked" in labels:
            detail = "ожидает core / resume: harness:blocked"
            state = "pending"
        elif "harness:failed" in labels and "harness:task" not in labels:
            detail = "continue после failed требует retry или core / resume"
            state = "pending"
        else:
            detail = "HARNESS_PAUSED=true" if paused else "ожидает свободный dispatch"
            state = "pending" if paused else "running"
        upsert_progress(
            api,
            core_repo,
            number,
            queued={"state": state, "detail": detail},
        )

    if paused:
        log("HARNESS_PAUSED=true, skip")
        return 0

    resumed = resume_publish(api, core_repo, work_repo)
    if resumed:
        log(f"resumed {resumed} publish(es)")

    slots = key_slots_limit()
    active = api.list_issues(core_repo, labels="harness:active")
    if active and watchdog(api, core_repo, active):
        # Часть active могла быть снята watchdog'ом — перечитываем,
        # чтобы освободившиеся слоты сразу занялись.
        active = api.list_issues(core_repo, labels="harness:active")
    # P5.1: свободный слот = слот, который не занят active-прогоном.
    # Два issue с одним слотом в одном прогоне не диспетчеризуем: вторая
    # попала бы в ту же concurrency-группу GitHub, и pending-прогон был бы
    # молча отменён в пользу более нового.
    used_by_active = {key_slot(int(i["number"]), slots) for i in active}
    free_slots = set(range(1, slots + 1)) - used_by_active
    if not free_slots:
        log(f"already {len(active)} active issue(s), slots busy: {sorted(used_by_active)} of {slots} — skip")
        return 0

    if not issues:
        log("no harness:task/continue issues")
        return 0

    work_ref = api.default_branch(work_repo)
    dispatched = 0
    for issue in issues:
        number = int(issue["number"])
        labels = issue_labels(issue)
        if DRY_RUN_LABEL in labels:
            # Задача A/B-эксперимента: PR существует, обычный прогон создал бы
            # второй PR и сломал бенчмарк. Скип ДО любых мутаций: автора не
            # проверяем fail_issue'ем, а task+failed НЕ считаем ручным retry
            # (acknowledge_manual_retry не вызывается, harness:failed не
            # снимается) — в health такие issue остаются в группах failed/task.
            log(f"issue #{number}: harness:dry-run — PR ждёт решения оператора, skip")
            continue
        # Только доверенные авторы могут запускать агента. crowd-issues
        # с лейблом harness:task от посторонних не допускаем.
        association = str(issue.get("author_association") or "").upper()
        if not author_allowed(association, (issue.get("user") or {}).get("login", "")):
            fail_issue(api, core_repo, number, f"author_association={association}")
            api.comment(
                core_repo,
                number,
                f"Задача отклонена: author_association=`{association}`. "
                "Запускать агента могут только владелец, участники организации, "
                "коллабораторы и доверенные боты харнеса.",
            )
            log(f"issue #{number}: author {association} is not allowed, skipped")
            continue
        if "harness:blocked" in labels:
            continue
        # Повторное добавление task — явный ручной retry. Раньше одновременные
        # task+failed беззвучно отбрасывались (такую пару ставил и exception path).
        labels = acknowledge_manual_retry(api, core_repo, number, labels)
        if "harness:failed" in labels:
            continue
        target = target_alias(labels)
        if not target:
            match = re.match(r"\s*\[([a-z0-9_-]+)\]", str(issue.get("title") or ""), re.IGNORECASE)
            if match:
                target = match.group(1)
                api.add_labels(core_repo, number, [f"target:{target}"])
        if not target:
            fail_issue(api, core_repo, number, "нет target:<alias>")
            api.comment(core_repo, number, "Нет label `target:<alias>` и префикса `[alias]` в title.")
            continue

        try:
            manifest = load_target(target)
        except HarnessError as exc:
            fail_issue(api, core_repo, number, str(exc))
            api.comment(core_repo, number, f"Неизвестный target: {exc}")
            continue

        # Авто-выдача allow-deps по телу задачи (явное намерение оператора) —
        # publish не встанет в needs-labels на легитимных правках package.json.
        granted = auto_grant_labels(str(issue.get("body") or ""), set(labels))
        if granted:
            api.add_labels(core_repo, number, granted)
            labels = labels + granted
            log(f"issue #{number}: auto-granted {granted} по телу задачи")

        # Слот нужен только здесь — все проверки пройдены, issue точно
        # будет dispatch'нут. Слот занят active-прогоном или уже выдан
        # другому issue в этом прогоне — откладываем, следующий dispatch подхватит.
        slot = key_slot(number, slots)
        if slot not in free_slots:
            log(f"issue #{number}: slot {slot} busy, deferred to a later dispatch")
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
            deploy={"state": "pending" if manifest.get("deployment") else "skipped"},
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
                    "verify_json": verify_payload(manifest),
                    # P5.1: слот ключа — work/agent берёт ключ NVIDIA_API_KEY_<slot>.
                    "key_slot": str(slot),
                },
            )
        except (GitHubError, HarnessError) as exc:
            # Ошибка dispatch — terminal failed до явного retry лейблом task.
            # Не оставляем task+failed: такая комбинация раньше навсегда молчала.
            fail_issue(api, core_repo, number, str(exc))
            api.comment(core_repo, number, f"Не удалось запустить `work/agent`: {exc}")
            return 1

        upsert_progress(
            api, core_repo, number,
            dispatch={"state": "done", "detail": "work/agent dispatch'ован"},
            agent={"state": "running", "detail": "ожидаем запуск контейнера"},
        )
        dispatched += 1
        free_slots.discard(slot)
        log(f"dispatched #{number} target={target} base={base_sha[:12]} slot={slot} -> {work_repo}")

    if dispatched == 0:
        log("no runnable issues")
    else:
        log(f"dispatched {dispatched} issue(s) this run (slots={slots})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
