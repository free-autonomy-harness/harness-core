# harness-core

Диспетчер и единственный write/merge-узел harness. **Все задачи и дневник живут
в issues этого репозитория**; target-репозиторий продукта — `harness-fain`
(там код, PR и `SPEC.md`). Песочницы `harness-sandbox`/`harness-lab` удалены
решением владельца 2026-12-09 — их манифесты остались архивными
(`enabled: false`) как фикстуры тестов.

## Что здесь находится

- `scripts/dispatch.py` — очередь `harness:task` / `harness:continue` →
  `work/agent`; выбор target по лейблу `target:<alias>`, watchdog и доверенные
  авторы/боты.
- `scripts/daily.py` + `.github/workflows/daily.yml` — дневной автономный цикл:
  дайджест в `harness-core#15`, запуск тест-юзера по проектам из `targets/`,
  продвижение backlog с капом 1 задача/день/проект.
- `guard/` — проверка патча до PR (пути, секреты, зависимости, kernel approval).
- `verify/run.py`, `verify/profiles.py` — проверки target и профили
  `static-site` / `node-app` (исторический синоним `node-vite`).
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
  (P4.1/P4.6, живая, CV117/CV121/CV131): `day` собирает факты дня в
  `YYYY-MM/YYYY-MM-DD.md` (v2 — группировка по репозиториям → дни, без
  фонового шума, A6-аудит в файле дня), `site` строит единый статический
  `index.html` (репозитории → дни, поиск встроен, без внешних зависимостей),
  `sync` публикует дерево в репозиторий-хронику через ветку+PR; автономный
  режим — часовой cron + `workflow_run` после `core / daily`/`core / publish`,
  `sync --merge` мержит свой PR без ручного review.
- `scripts/resume.py` — снять pause и вернуть failed/blocked в очередь.
- `scripts/state.py` (`core / state`) — аварийно обновить state issue; обычный
  конвейер пишет state сам.
- `targets/` — манифесты target-репозиториев. Прод: `fain.yml`
  (`harness-fain`, учредительное issue #25) и `console.yml`
  (`harness-console`, issue #48). `sandbox.yml`/`lab.yml` — архивные
  (`enabled: false`, репо удалены 2026-12-09): из прод-цикла `core / daily`
  исключаются, в тестах — нет.
- `scripts/issues_cleanup.py` + `.github/workflows/issues-cleanup.yml` — гигиена
  ishью: харнес сам закрывает хлам (A/B-эксперименты по возрасту от
  `created_at`, упавшие/dry-run по давности, ishью с удалённым target-репо),
  каждое закрытие — с комментарием-причиной; живой запуск 2026-12-09:
  открытых ishью 28 → 9.
- `scripts/audit_autonomy.py` — A6-аудит автономии за 7 дней (cap + kernel-push
  вне PR); живой PASS 2026-12-09 (`audit-autonomy.md`), тот же аудит
  автоматически попадает в хронику.

Итерации больше не ограничены жёстким «N/7»: `harness:continue` — транспорт
многошаговой работы, параллельные задачи оформляются саб-ишью. После вердикта
тест-юзера `done` требования переносятся в `SPEC.md` target-репозитория, и
дальнейший надзор идёт от спецификации.

## Документация

- `docs/architecture.md`, `docs/operations.md`, `docs/security.md`.
- `docs/operator-runbook.md` — руководство оператора: статусы и «краны», живой A/B,
  разбор упавшего прогона, чек-лист «что остаётся руками» (инвентарь P4.3).
- `docs/spec-flow.md` — жизненный цикл `SPEC.md` в target-репо: от вердикта
  `done` тест-юзера до надзора от спецификации.
- `docs/CAPABILITIES.md` — append-only реестр возможностей и живых проверок
  (CVxx, проверено 2026-12-09).
- `docs/bootstrap.md` — установка с нуля.

Планы workspace (`docs/plan/*.md`) — **внутренние документы OpenCode-сессии,
в публичный репо не публикуются** (в git-индексе нет, локально лежат там же).

## Локальная проверка

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/check_config.py
```

Перед push также проверяются `work`, `verify` и `manage-settings`; числа тестов
не зашиты в документацию, потому что растут с каждым регрессионным исправлением.
