# harness-core

Диспетчер и единственный write/merge-узел harness. **Все задачи и дневник живут
в issues этого репозитория**; target-репозитории (`harness-sandbox`,
`harness-lab`, проектные) содержат код, PR и `SPEC.md`.

## Что здесь находится

- `scripts/dispatch.py` — очередь `harness:task` / `harness:continue` →
  `work/agent`; выбор target по лейблу `target:<alias>`, watchdog и доверенные
  авторы/боты.
- `scripts/daily.py` + `.github/workflows/daily.yml` — дневной автономный цикл:
  дайджест в `harness-core#15`, запуск тест-юзера по проектам из `targets/`,
  продвижение backlog с капом 1 задача/день/проект.
- `guard/` — проверка патча до PR (пути, секреты, зависимости, kernel approval).
- `verify/run.py`, `verify/profiles.py` — проверки target и профиль `node-vite`.
- `publish/` — clone/apply/guard/verify/PR/merge/post-deploy/revert.
- `deploy/scaffold.py` — доверенная доставка Pages workflow в target через PR.
- `scripts/subissues.py` — GitHub sub-issues и FSM родителя.
- `scripts/done_when_coverage.py` — таблица «пункт Done when → чем покрыто»;
  эвристика видимости, не доказательство качества.
- `scripts/failures.py` — per-issue failures: 2 ошибки блокируют только свою
  issue, глобальная пауза — на 3-й ошибке той же issue.
- `scripts/repo_new.py` — план создания репозитория для `manage / repo-new`:
  `template=vite` (по умолчанию) — target-репозиторий, первая задача создаётся
  в `harness-core`; `template=leaf` — служебный лист (public + `auto_init` +
  Pages «Deploy from a branch»), без issue, лейблов и target-манифеста.
- `scripts/ab_report.py` — сравнение режимов памяти baseline / shadow /
  playbook / retrieved по артефактам прогонов.
- `scripts/harness_edit.py` — PR-only мета-редактор harness-work: ровно один
  allow-list компонент (`prompt.md`/`playbook.md`) по уроку из
  `published.json`; merge выполняет отдельный доверенный процесс.
- `scripts/chronicle.py` + `.github/workflows/chronicle.yml` — «Хроника»
  (P4.1, живая, CV117/CV121): `day` собирает факты дня в
  `YYYY-MM/YYYY-MM-DD.md`, `site` строит единый статический `index.html`
  (без внешних зависимостей), `sync` публикует дерево в репозиторий-хронику
  через ветку+PR; автономный режим — часовой cron + `sync --merge` мержит
  свой PR без ручного review.
- `scripts/resume.py` — снять pause и вернуть failed/blocked в очередь.
- `scripts/state.py` (`core / state`) — аварийно обновить state issue; обычный
  конвейер пишет state сам.
- `targets/` — манифесты target-репозиториев. Манифест `lab.yml` подключает
  вторую песочницу `free-autonomy-harness/harness-lab` (учредительное issue #16).

Итерации больше не ограничены жёстким «N/7»: `harness:continue` — транспорт
многошаговой работы, параллельные задачи оформляются саб-ишью. После вердикта
тест-юзера `done` требования переносятся в `SPEC.md` target-репозитория, и
дальнейший надзор идёт от спецификации.

## Документация

- `docs/plan/HARNESS_RECOVERY_AND_MEMORY_PLAN.md` — **единственный источник
  истины по статусам и остатку работ**.
- `docs/plan/WORKSPACE.md` — обзор всех репозиториев (корневой README workspace).
- `docs/architecture.md`, `docs/operations.md`, `docs/security.md`.
- `docs/operator-runbook.md` — руководство оператора, incl. чек-лист «что остаётся руками» (P4.3).
- `docs/spec-flow.md` — жизненный цикл `SPEC.md` в target-репо.
- `docs/CAPABILITIES.md` — append-only реестр возможностей и живых проверок.
- `docs/bootstrap.md` — установка с нуля.
- `docs/plan/CHRONICLE.md` — детальный план хроники (P4.1).

## Локальная проверка

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/check_config.py
```

Перед push также проверяются `work`, `verify` и `manage-settings`; числа тестов
не зашиты в документацию, потому что растут с каждым регрессионным исправлением.
