# Справочник агента: fah-core

Компактный рабочий справочник для агента и субагента, который работает в
`fah-core` — диспетчере и единственном write/merge-узле харнеса. Актуальные
имена инфраструктуры — `fah-*`; на GitHub часть репо ещё под старыми `harness-*`
(переименование CV156, выполняется вне активных agent/publish прогонов).

## Имена репо (fah-*)

| Назначение | Новое имя | На GitHub сейчас | Роль |
|---|---|---|---|
| Диспетчер / очередь / publish | `fah-core` | `harness-core` | этот репо: issues = задачи, dispatch, guard/verify, PR, merge, deploy |
| Воркер / агент | `fah-work` | `harness-work` | модель в Docker, патч артефактом |
| Внешний проверяющий | `fah-verify` | `fah-verify` | `external/verify`, meta-review (AI-ревьюер) |
| Настройки GitHub | `fah-manage-settings` | `fah-manage-settings` | protection, Pages, trusted merge, repo-new |
| Веб-консоль | `fah-console` | `harness-console` | дашборд владельца |
| Шина модулей | `fah-connection` | `fah-connection` | модули через `modules.json`, без правок ядра |
| Хроника | `fah-chronicle` | `fah-chronicle` | публичная хроника на Pages |
| Пользовательский проект | `fain` | `fain` | **не переименовывается** |

`fain` — пользовательский проект, не править руками. `sandbox`/`lab` — удалены
2026-12-09; манифесты `targets/sandbox.yml`/`targets/lab.yml` остались
архивными (`enabled: false`) только как фикстуры тестов.

## Манифесты и workflow (где что лежит)

- `core/targets/<alias>.yml` — манифест целевого проекта (`fain.yml`,
  `console.yml` в проде; `sandbox.yml`/`lab.yml` архивные).
- `core/guard/rules.yml` — правила проверки патча (запрещённые пути, секреты,
  лимиты, `allow-tests`/`allow-deps`/`allow-assets`).
- `core/scripts/dispatch.py` — `core / dispatch`: очередь `harness:task`,
  triage target, запуск `work/agent`, watchdog.
- `core/publish/run.py` — `core / publish`: prepare → clone → apply → guard →
  verify → PR → проверки → merge → deploy.
- `core/scripts/daily.py` — `core / daily`: дневной цикл, дайджест, тест-юзер,
  backlog → task (кап 1/день/проект).
- `core/scripts/resume.py` — `core / resume`: снять паузу, вернуть failed/blocked в очередь.
- `core/.github/workflows/` — dispatch.yml, publish.yml, daily.yml, health.yml, lessons.yml.

## Лейблы и FSM

| Лейбл | Значение |
|---|---|
| `harness:task` | в очереди, ждёт dispatch |
| `harness:active` | взята в работу; повторный агент не запустится |
| `harness:continue` | следующая итерация многошаговой задачи |
| `harness:failed` | пайплайн остановлен, ничего не смерджено; `/harness retry` |
| `harness:blocked` | 2 ошибки подряд в этой issue; разбор + `core / resume` |
| `harness:backlog` | идея, не в работе (продвигается 1/день/проект) |
| `harness:done` | закрыта после merge; финал «Сделано / Проверено / Осталось» |
| `harness:dry-run` | PR без merge (`HARNESS_DRY_RUN=true`) |
| `harness:needs-approval` | kernel PR ждёт approve (fallback; обычно авто-merge контуром) |
| `harness:needs-labels` | guard ждёт `allow-deps` / `allow-tests` |
| `harness:publish` | повтор publish для существующего PR |
| `target:<alias>` | целевой проект (ручной override авто-triage) |

FSM: `task` → `active` → (publish/done) или `failed` → `blocked` (2 ошибки) →
`resume` возвращает в `task`. `continue` — для итераций. Ручной retry снимает
`failed`. Глобальная пауза `HARNESS_PAUSED=true` останавливает dispatch.

## Dry-run / live

- `HARNESS_DRY_RUN=true` — publish создаёт PR, ставит `harness:dry-run`, merge
  пропускается. Для одного осознанного merge — `core / publish` с
  `force_merge=true`. `core / resume` сбрасывает в `false` глобально.
- Живой прогон: merge → deploy → `verify-live` (`external/verify` на `live_url`)
  → `harness:done`.
- `HARNESS_DRY_RUN=true` только на время A/B-эксперимента, сразу вернуть `false`.
  Dry-run PR не считается выполненной задачей.

## A/B памяти (P1.3 / P1.4)

- 3 пары held-out issue 18–23 (`<!-- ab-pair:pairN -->`), базовый SHA `fa49ca0`,
  режимы `baseline` / `retrieved`, dry-run; все 6 прогонов success,
  PR `sandbox#17–#22` без merge.
- `pair11` (pair11=46:47) **ещё не завершён** — ждёт свободный слот.
- 50 пар **не достигнуты**; retrieved по умолчанию выключен до ≥10 пар и вердикта
  владельца (P1.4).
- `work / agent` input `memory_mode=baseline|shadow|playbook|retrieved`;
  обычная очередь — `shadow` (prompt без изменений).

## Guard / безопасность

- Guard проверяет патч до PR: запрещённые пути (`.env`, ключи, workflows в
  target, `node_modules`/`dist`/build и т.п.), клиентские секреты в добавленных
  строках, лимиты (300 файлов / 2 МБ патча / 20k строк / 1 МБ файл),
  `allow-tests`/`allow-deps` для тестов/зависимостей, `allow-assets` для ассетов.
- Kernel-пути core (`guard/`, `publish/`, `verify/`, `.github/`, `targets/`,
  `scripts/common.py`) → `requires_approval`. Ручной merge не норма: авто-merge
  заменён контуром независимого AI-review (`verify / meta-review`) + trusted
  merge (`manage / kernel-merge`).
- Imмунные пути: `manage-settings/` и `verify/` — агент не может трогать.
- Серверный OAuth и event-store в target **ещё в работе** (не готовы).
- Gemini заменён на одну `NVIDIA_API_KEY` (CV148).

## Kernel auto-merge

- `core/publish` при `requires_approval` dispatch'ит `meta-review` (fah-verify)
  и `manage / kernel-merge` (manage-settings).
- Гейты: `meta-review` = `success` на head SHA; `harness/verify` +
  `external/verify` + нативный `test` = success; без immune-путей; kill
  switches `HARNESS_META_EDIT_PAUSE` / `HARNESS_PAUSED` выключены; multi-file PR
  разрешён.
- Контур недоступен → `harness:needs-approval` (ручной merge как fallback).

## Команды тестов (core)

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/check_config.py    # манифесты, guard rules, workflowы
python scripts/check_docs.py      # битые ссылки, нумерация CVxx
python3 -m unittest tests.test_check_docs tests.test_report_consistency -q
```

## Запреты агента

- Не писать уроки, не править target-репо (sandbox/lab/fain) и контент-репо
  (хроника) руками, не закрывать/чистить issue напрямую, не подменять цикл
  ручными диспетчами.
- Не трогать `docs/plan/*` и `AGENTS.md` (внутренние документы сессии).
- Не делать `manage / repo-new`, не создавать `targets/*.yml` вручную — если
  можно выразить ишью, пишите ишью; triage/create_repo сделают сами.
