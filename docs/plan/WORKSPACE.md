# free-autonomy-harness

> **Где лежит:** этот обзор версионируется в репозитории `core`
> (`core/docs/plan/WORKSPACE.md`); в корне workspace — символическая ссылка.

Автономный harness на GitHub Actions + Hermes: один issue = одна многошаговая
задача, результат — цепочка PR, состояние между прогонами хранится в issue.
Итерации «N/7» убраны: продолжение задачи — `harness:continue`, параллельная
работа — саб-ишью.

Отдельные репозитории:

| Каталог | Роль |
|---|---|
| `core/` | диспетчер, guard/verify, publish/merge/revert, дневной цикл, docs |
| `work/` | Hermes worker, model chain, patch artifact, тестирующий юзер |
| `sandbox/` | первая target-песочница (`harness-sandbox`) |
| `harness-lab` (GitHub) | вторая target-песочница; учредительная задача — `harness-core#16` |
| `manage-settings/` | настройки GitHub (ветки, protection, рабочие ветки по задачам), создание репо, **права Admin App** |
| `verify/` | внешний проверяющий `external / verify`, отдельный репозиторий |
| `harness-chronicle` | хроника по месяцам + сайт (P4.1: PR #1 смержен, файл дня `2026-12-08.md`, Pages жив) |
| `harness-integrations` (план) | коннекторы внешних сервисов — Telegram и др. (P4.2, после разморозки топологии) |

## Как это работает

1. Issue **в `harness-core`** с `harness:task` и `target:<alias>` попадает в
   очередь. Target-репозитории содержат код/PR/SPEC, но не harness-issues.
2. `core/dispatch` выбирает старейшую задачу и запускает `work/agent`; для
   продолжения берёт base из ветки `harness/issue-N-continue`.
3. Hermes работает в Docker по chain из шести маршрутов NVIDIA NIM
   (chain v2, решение владельца 2026-12-07 — по убыванию способностей
   в кодинге): `moonshotai/kimi-k3.1-pro`, затем `z-ai/glm-5.3-flash`,
   `minimaxai/minimax-m3.1-flash`, `thinkingmachines/inkling-2-small`,
   `mistralai/mistral-large-4-1t-a52b` и
   `nvidia/nemotron-3.5-super-vl-120b-a12b`. У каждого маршрута timeout
   3300 с; общий мягкий бюджет цепочки — 19800 с. Перед каждым основным вызовом
   выполняется отдельный `2+2` preflight (до 5 минут); при неудаче маршрут пропускается.
   Следующая модель получает накопленные правки и ограниченный redacted handoff.
   Сабагенты используют тот же `model_chain.json` и порядок fallback, но таймаут
   конкретного subagent-запроса. Точные ID подставляются в prompt.
4. `work/agent` прогоняет verify-команды манифеста и отдаёт artifact
   (`meta.json`, `patch.diff`, логи) без `node_modules`/`dist`.
5. `work/notify` передаёт artifact в `core/publish`; structured route diagnostics
   сохраняет реальные причины fallback (HTTP error, calls, duration), а не хвост prompt.
6. `core/publish` применяет патч в чистом clone на base SHA, гоняет guard/verify,
   создаёт PR, ставит `harness/verify`, dispatch'ит `external / verify`,
   публикует state итерации комментарием; при `finished=true` и снятом dry-run
   делает squash merge. `external / verify` автоматически обнаруживает Node/Vite
   profile: `npm ci`, typecheck, unit tests, production build и trusted Playwright
   против `vite preview`; для post-deploy поддерживается `verify-live` с `live_url`.
7. Ошибка -> revert + issue; счётчик per-issue: 2 ошибки блокируют только свою
   issue, 3-я в той же issue включает глобальную pause, снимаемую `core / resume`.

## Автономный режим (24/7)

- `core / daily` (cron 06:00 UTC, плюс ручной запуск) — без участия человека:
  дайджест в дневник (`harness-core#15`), dispatch **тестирующего юзера** по
  живым проектам из `core/targets`, продвижение одного `harness:backlog` →
  `harness:task` (кап 1/день/проект), wake dispatch. GitHub в этом org будит
  cron с задержкой 1–2 ч — норма для его планировщика.
- `work / test-user` — тестирующий юзер как **отдельный LLM-вызов**: скриншоты
  живого сайта (desktop+mobile) + изначальное ишью → вердикт
  `done/continue/new_tasks`. Находки становятся задачами (`harness:backlog` +
  саб-ишью родителя); после `done` требования переезжают в `SPEC.md` target-репо
  и надзор идёт от спецификации.
- `manage / app-permissions` (cron 05:17 UTC + ручной) — **самопроверка прав
  GitHub App**: снимает факт (JWT установки + практические пробы), сравнивает с
  файлом-источником `manage-settings/bootstrap/app-manifest.yml` и пишет отчёт
  в дневник. Новые права выдаются в UI GitHub руками, но владельца не нужно
  дёргать за каждым новым permission.
- `manage / repo-new` — создание/удаление репо под задачу (`mode=test` — смоук
  с удалением, `mode=create` — боевой, `mode=delete` — чистка сирот). Первая
  боевая задача создаётся в `harness-core` с `target:<alias>`.
- Память агента: рабочая очередь — shadow; для ручного `work / agent`
  `memory_mode=baseline|playbook|retrieved` выбирает режим A/B
  (P1.3), отчёт — `memory.json`, агрегат — `core/scripts/ab_report.py`.
- Токены App берут **все права установки** (в шагах `create-github-app-token`
  права не перечисляются) — новое выданное право подхватывается сразу, без
  правки workflow.

## Как читать статус (issue и дневник)

Один issue = одна задача; статус виден по меткам и автоматическим
комментариям. Ничего не нужно искать по логам Actions:

| Что видите | Что значит | Где итог |
|---|---|---|
| `harness:task` | в очереди, ждёт свободный dispatch | прогресс-комментарий `harness-progress v1` (этапы + ссылки на runs/PR) |
| `harness:continue` | многошаговая задача, идёт следующая итерация | state-комментарий `harness-state v1`; ветка `harness/issue-N-continue` |
| `harness:failed` | пайплайн остановлен, **ничего не смерджено** | причина + диагностика маршрутов в последнем комментарии; вернуть: снять `harness:failed`, поставить `harness:task` |
| `harness:blocked` | 2 ошибки подряд в этой задаче | разобрать лог, затем `core / resume` |
| `harness:needs-approval` | PR ждёт ручного approve (защищённый путь) | PR в target-репо |
| `harness:dry-run` | PR создан, merge выключен `HARNESS_DRY_RUN` | PR + комментарий «Dry-run» |
| `harness:done` | закрыто после merge | финальный «## Harness: готово»: **Сделано / Проверено / Осталось** |
| `harness:backlog` | идея/находка, ещё не взята в работу | тело issue |

- **Дневник `harness-core#15`** — ежедневный дайджест: очередь, активные,
  провалы, **«Итоги дня»** (закрытые issue: что сделано / что упало) и
  **«Живые проекты»** (live URL + последний прогон). Это первое место, где
  смотреть «что вообще происходит».
- **`SPEC.md` в target-репо** — снимок требований после вердикта `done`
  тестирующего юзера. Дальше надзор идёт от него: расхождение = новая задача,
  сам файл агент не редактирует.
- **Проектный отчёт в дневнике** (P2.9, `core/scripts/project_report.py`) —
  по каждому живому проекту: «что слито (PR → задача → merge sha)», последний
  вердикт тест-юзера, что в очереди. Номер задачи берётся из ветки PR
  (`harness/issue-N…` — код, `harness/spec-N` — снимок SPEC.md).

## Права GitHub App — один файл

Источник истины по правам Admin App — `manage-settings/bootstrap/app-manifest.yml`:

- `default_permissions` — что выдано App;
- `required_permissions` — без чего харнес не работает
  (`administration`, `contents`, `issues`, `variables`);
- `permission_usage` — где какое право нужно;
- `installation` — owner и доступ к репозиториям.

Права выдаются в UI GitHub руками (это нельзя сделать через API), но harness
сам снимает факт и рапортует в дневник — «не спрашивать каждый раз» обеспечено
файлом + автопроверкой, а не памятью владельца.

## Быстрый старт

Полная установка: [`docs/bootstrap.md`](../bootstrap.md).

Коротко:

1. Создать repos `harness-core`, `harness-work`, `harness-sandbox`, `harness-verify`.
2. Создать GitHub App `free-autonomy-harness-bot` и установить на все четыре.
3. Сделать `APP_ID`/`APP_PRIVATE_KEY` организационными secrets (All repositories);
   модельный ключ `NVIDIA_API_KEY` — в `harness-work`.
4. В `harness-core`: variable `HARNESS_VERIFY_REPO=OWNER/harness-verify`.
5. Создать labels (`core/scripts/bootstrap_labels.py`).
6. Настроить branch protection через `manage / settings`.
7. Запустить `work / check-models`.
8. С `HARNESS_DRY_RUN=true` создать issue `[sandbox] Add README` и запустить
   `core / dispatch`; для merge использовать `core / publish` с `force_merge=true`.

## Локальная проверка

```bash
cd core && python3 -m unittest discover -s tests -v && python3 scripts/check_config.py
cd ../work && python3 -m unittest discover -s tests -v
cd ../verify && python3 -m unittest discover -s tests -v && python3 -m py_compile scripts/*.py
cd ../manage-settings && python3 -m unittest discover -s tests -v
```

## Сделано / осталось (2026-12-08)

**Сделано:** P0.1–P0.8; P1.1–P1.2; P2.1–P2.5 (coverage-таблица вживую в
PR `harness-lab#5`/`#6`, CV84/CV96); A1–A5 (A5 закрыт 2026-12-05:
`harness-lab` — PR `lab#7`, scaffold #8/#9/#10, деплой, live URL +
verify-live `47560905043`); A3 — дневной цикл работает (оценка
наблюдения перенесена в A6); P2.6–P2.8 — отчётность для человека
(финальный merge-блок, «Итоги дня»/«Живые проекты», этот раздел);
первый живой пакет A/B P1.3 (2026-12-06/07: 6 прогонов `work / agent`
на 3 парах held-out issue 18–23, base `fa49ca0`, dry-run — PR
sandbox#17–#22 созданы без merge; отчёт `ab_report.py` снят: baseline
avg wall 964.6 с vs retrieved 910.4 с, attempts 1.33/1.33, cost 0.0;
вердикт P1.4 записан 2026-12-07 — память оставляем и улучшаем, retrieved
не включаем до ≥10 пар); P-H2.7 — security-review
ревьюер+merger отработан, hardening применён (`manage-settings@8903b1e`,
`verify@45b4907`); P3.3 — fain вживую полным циклом (CV112: PR #1 merge
`f19dcb4502` → живой сайт `harness-fain`, автообновление ленты — отдельная
задача, CV115); chain v2 (CV116) **подтверждена вживую 2026-12-08**:
preflight inkling success (check-models run `48007644063`), первые живые
прогоны агента A/B #28–#31 все success, dry-run PR sandbox#25–#28 без merge;
хроника P4.1 подтверждена вживую 2026-12-08 (PR `harness-chronicle#1` merge,
файл дня и сайт на Pages, повторный прогон run `48040270549` → PR #2 merge
`9e26cf94b4`, CV117 OK) и переведена в автономный режим (CV121: часовой cron
+ `sync --merge`); SPEC-аудит (CV118); CI-дыры закрыты (CV119 OK — CI зелёный
во всех репо); багхант 9 багов (CV120); Harness² мета-редактор вживую
(CV122: approve PR `harness-work#2` → merge + reject PR #3 → merger
fail-closed; секреты не нужны — fallback на org `NVIDIA_API_KEY`/`APP_ID`,
`HARNESS_OPERATOR=beassaf01`); leaf-режим repo-new (CV123 OK — живой прогон
`harness-leaf-test`); P4.4 homepage = Pages URL (CV124 OK, `manage / settings`
success 2026-12-08); хвост P2.6 (CV128 — состав PR против ветки-базы +
manual evidence в coverage) — код применён, PARTIAL до живого merge-прогона;
SPEC-дока `docs/spec-flow.md`; чек-лист касаний владельца P4.3 — в
`docs/operator-runbook.md` («Что остаётся руками»); реестр возможностей
CV01–CV128.

**Осталось:**

- **SPEC-жизненный цикл (CV118)** — аудит 2026-12-08 по живым данным GitHub
  нашёл три расхождения кода с фактом и починил их (ветка снимка SPEC
  пересобирается от base; комментарий о SPEC PR больше не утверждает, что
  надзор идёт от файла, которого в проекте нет; проектный отчёт связывает
  кодовые PR с задачей). Живой прогон ещё не выполнен — статус PARTIAL до
  первого живого `work / test-user` с вердиктом `done`.

- **P1.4 — расширенный A/B (≥10 пар).** Вердикт записан 2026-12-07:
  память и уроки оставляем и только улучшаем; retrieved по умолчанию
  **не включаем** до ≥10 пар; memory-пайплайн продолжает работать;
  включение `HARNESS_MEMORY_ENABLED` — отдельный шаг с rollback. Эти же
  данные — вход P-H2.1. **Прогресс 2026-12-08:** собрано 5 пар данных
  (3 пары первого пакета 2026-12-06/07 + pair4 clamp / pair5 slugify на
  chain v2, A/B #28–#31), pair6/pair7 в работе; методология (решение
  владельца 2026-12-08): **пара идёт на одной модели** — pin
  `HERMES_DISABLED_ROUTES`.
- **P-H2.1–P-H2.7** (Harness², `HARNESS2_RECURSION_PLAN.md`) — код применён
  целиком; **живой approve и reject подтверждены 2026-12-08** (CV122:
  PR `harness-work#2` approve → merge, PR #3 reject → merger fail-closed;
  P-H2.2/P-H2.5/P-H2.7 [x]); секреты не нужны — fallback на org
  `NVIDIA_API_KEY`/`APP_ID`, `HARNESS_OPERATOR=beassaf01` выставлен;
  **осталось** — P-H2.1 (расширенный A/B, ≥10 пар; собрано 5,
  pair6/pair7 в работе) и живой publish урока с контрастом (P-H2.4);
  P-H2.6 — код + variable `HARNESS_PROBE_BUDGET=50` готовы, живого
  превышения бюджета пока нет.
- **A6** — формальный 7-дневный аудит; дневник #15 заполняется автоматически,
  оценка по накопленным записям «до/после» — после Harness².
- **P4 — модульность «ядро-монолит, периферия — листья»** (решение
  владельца 2026-12-07): топология ядра заморожена до Harness²+A6;
  **P4.1** хроника — отдельный репо по месяцам + сайт **закрыт вживую
  2026-12-08** (`harness-chronicle`, PR #1 merge, `2026-12/2026-12-08.md`,
  https://free-autonomy-harness.github.io/harness-chronicle/; код —
  `core/scripts/chronicle.py` + workflow `core / chronicle`), **P4.2** `harness-integrations`
  (Telegram и др. через `repository_dispatch`) — после разморозки,
  **P4.3** инвентаризация касаний владельца: чек-лист «что остаётся руками»
  уже собран в `docs/operator-runbook.md` (раздел «Что остаётся руками»,
  пункты размечены API-невозможно/автоматизируемо); сам пункт остаётся
  `[ ]` до регрессии «отчёт противоречит сам себе» и живого автономного
  цикла без касаний владельца; **P4.4 [x]** — homepage = Pages URL
  (CV124, 2026-12-08)
  (анти-откладывание A6: если к 2026-12-21 Harness² не проверен вживую,
  A6 стартует параллельно).
- **P3.1, P3.2** — отложены до доказанной пользы BM25 (A/B даёт выигрыш).
- **P3.4** — Harness² как офлайн-лаборатория для оценки правок харнеса
  (benchmarks, не миграция; решение владельца 2026-12-06).
- **P6–P8 — финальный план FAH для пользователей** (конец плана, §9):
  админ-консоль через OAuth App → Telegram + мини-ап NYAD → «промпт → личный
  проект» в личных GitHub-аккаунтах. `[ ]`, в очередь не берём до Harness²+A6
  и P4.2; статусы PLANNED в CV125–CV127.

## Документация

- [`docs/architecture.md`](../architecture.md)
- [`docs/operations.md`](../operations.md)
- [`docs/operator-runbook.md`](../operator-runbook.md) — руководство оператора: дневник и лейблы, краны (переменные), секреты оператора, живой A/B P1.3, разбор упавшего прогона, начало дня, чек-лист «что остаётся руками» (P4.3)
- [`docs/security.md`](../security.md)
- [`docs/bootstrap.md`](../bootstrap.md)
- [`docs/spec-flow.md`](../spec-flow.md) — жизненный цикл `SPEC.md` в target-репо
- [`docs/CAPABILITIES.md`](../CAPABILITIES.md) — реестр возможностей (append-only)
- [`docs/plan/CHRONICLE.md`](CHRONICLE.md) — детальный план хроники (P4.1)
- [`AGENTS.md`](../../AGENTS.md) — правила для ИИ-агентов, работающих в этом workspace (субагенты только NVIDIA, doc-hygiene во время ожидания)
- [`manage-settings/README.md`](https://github.com/free-autonomy-harness/manage-settings/blob/main/README.md) — настройки GitHub, права App, создание репо
- [`verify/README.md`](https://github.com/free-autonomy-harness/harness-verify/blob/main/README.md)
- [`HARNESS_RECOVERY_AND_MEMORY_PLAN.md`](HARNESS_RECOVERY_AND_MEMORY_PLAN.md) — план после инцидента Loading AI Chat и критерии его выполнения
- [`HARNESS2_RECURSION_PLAN.md`](HARNESS2_RECURSION_PLAN.md) — нововведения Harness² (рекурсия улучшения харнеса): после текущего плана, до аудита A6
