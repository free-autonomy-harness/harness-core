# Оператор: что нажимать и что это значит

Руководство для владельца, который не читает код: где смотреть статус, какие
«краны» есть и что делает каждый, что нужно завести руками, чем закончился
живой A/B и что делать утром. Каждое утверждение проверяемо: файл, переменная,
workflow или план. Техническая версия тех же фактов —
[`operations.md`](operations.md).

## 1. Что где смотреть

### Дневник `harness-core#15`

Первое место, где смотреть «что вообще происходит» (заполняет `core / daily`,
cron 06:00 UTC; GitHub в этом org будит cron с задержкой 1–2 ч — норма,
не инцидент):

- **Дневной дайджест** — очередь, активные задачи, провалы;
- **«Итоги дня»** — закрытые issue: что сделано / что упало (у упавших —
  первая строка из «## Harness: ошибка»);
- **«Живые проекты»** — live URL и последний прогон каждого target;
- **вердикты тестирующего юзера** (`done / continue / new_tasks`, маркер
  `<!-- test-user:verdict -->`) и **отчёт прав App** от `manage / app-permissions`.

### Проектный отчёт «Итог:»

`core/scripts/project_report.py` собирает по каждому target-репо картину:
последний вердикт тестирующего юзера, слитые PR (PR → задача → merge sha),
свежие коммиты main, открытые и закрытые задачи. Суть — одной строкой
**«Итог:»**: сколько PR слито, подтвердил ли тест-юзер, сколько задач в
работе. С `--comment-issue N` отчёт публикуется комментарием в дневник.

### Issue задач (`harness-core`)

Одна issue = одна задача; статус виден по меткам, в логи Actions лезть не
нужно. Описания лейблов — `core/scripts/bootstrap_labels.py`, таблица —
WORKSPACE, раздел «Как читать статус»:

| Лейбл | Что значит |
|---|---|
| `harness:task` | в очереди, ждёт свободный dispatch |
| `harness:active` | взята в работу; второй агент не запустится |
| `harness:continue` | многошаговая задача, идёт следующая итерация (ветка `harness/issue-N-continue`) |
| `harness:failed` | пайплайн остановлен, **ничего не смерджено**; вернуть: `/harness retry` (или снять `failed`, поставить `task`) |
| `harness:blocked` | 2 ошибки подряд в этой задаче; лейблом task не обходится — нужен `core / resume` |
| `harness:backlog` | идея/находка, не в работе; автоматически продвигается в task по 1/день/проект |
| `harness:done` | закрыта после merge; финальный «## Harness: готово»: Сделано / Проверено / Осталось |
| `harness:dry-run` | PR создан без merge (`HARNESS_DRY_RUN`); решение за оператором |
| `harness:needs-approval` | kernel PR ждёт ручного approve |
| `harness:needs-labels` | не failure: guard ждёт `allow-deps` / `allow-tests` |
| `harness:publish` | перезапустить publish для уже созданного PR |
| `target:<alias>` | какой проект: `sandbox`, `lab`, `core` |

Прогресс внутри issue — один комментарий «Harness: что происходит»
(`<!-- harness-progress v1 -->`): этапы от «Issue в очереди» до «Итог», у
каждого состояние `pending / running / done / failed / skipped` и ссылки
на runs и PR.

### PR и check runs (в `sandbox` / `lab` / `core`)

- `harness/verify` — внутренняя проверка publish (guard/verify на патче);
- `external/verify` — внешняя проверка из `harness-verify`
  (`external / verify`): Node/Vite-профиль — `npm ci`, typecheck, unit
  tests, production build, trusted Playwright против `vite preview`;
  post-deploy — `verify-live` по `live_url`.

## 2. Краны управления

Где менять: GitHub → репо `harness-core` → **Settings → Secrets and
variables → Actions → вкладка Variables** (если не сказано иное).

| Переменная | Если включить (`true`) | Как снять |
|---|---|---|
| `HARNESS_PAUSED` | dispatch не берёт задачи: `core/scripts/dispatch.py` выходит с `HARNESS_PAUSED=true, skip`, задачи остаются в очереди. Харнес сам ставит паузу на 3-й ошибке в той же issue | `core / resume` (или руками `false`) |
| `HARNESS_DRY_RUN` | merge запрещён: `core / publish` создаёт PR, ставит `harness:dry-run`, комментарий «## Dry-run», merge skipped (`core/publish/run.py`). Обход одного PR — ручной publish с `force_merge=true` | `core / resume` ставит `false` |
| `HARNESS_META_EDIT_PAUSE` | kill switch авто-merge мета-редактора: `manage / harness-edit-merge` не сливает PR (fail-closed; merger проверяет переменную и в репо настроек, и в `harness-work`) | переменная не выставлена = выключено (по умолчанию) |
| `WATCHDOG_MINUTES` (число) | резервный watchdog: `harness:active` завис и notify потерян → после N минут снимается active/task/continue, ставится `harness:failed`. Default 450 | default менять не нужно: бюджеты маршрутов 3900 с × 5 + preflight уже меньше лимита job 360 мин |
| `HARNESS_PROBE_BUDGET` (число) | максимум probe-прогонов (playbook/retrieved) на пакет A/B; заведена = 50 (2026-12-06). `core/scripts/probe_budget.py`: превышение — exit 1, новые пробы не запускать | fail-closed: нет переменной и `--budget` — exit 2 |

Для справки: `HARNESS_FAILURES` — агрегат ошибок с последнего `core / resume`
(только для health; решение о блокировке принимает per-issue счётчик
в state-комментарии).

## 3. Секреты, которые нужно завести оператору

До живого прогона Harness² (мета-редактор) — три вещи. Всё fail-closed:
без них процесс не пройдёт, а не пройдёт «тихо».

1. **`REVIEW_API_KEY`** — секрет в `harness-verify`: модельный ключ
   независимого ревьюера (`verify / meta-review`; модель
   `moonshotai/kimi-k3.1-pro`, override — переменная `REVIEW_MODEL`).
   Нет ключа → check run `meta-review` = failure с комментарием
   «reviewer unavailable», merger не сливает.
2. **`REVIEWER_APP_ID`** — секрет в `manage-settings`: числовой ID GitHub App
   ревьюера. Merger аутентифицирует вердикт по App id (чужие и анонимные
   check runs отклоняются); должен отличаться от `MANAGE_APP_ID`.
3. **`HARNESS_OPERATOR`** — переменная репозитория или org: ваш логин.
   Actor-гейт `manage / harness-edit-merge`: запуск разрешён только вам;
   не задана или не совпала — красный шаг без merge.

Плюс **App-права**: `Pull requests: write` + `Checks: write` (записаны в
`manage-settings/bootstrap/app-manifest.yml`; выдаются только в UI GitHub
руками; `Checks: read` недостаточно — выяснено живым прогоном run
`47694129282`, токен не выдавался).

Проверка готовности: `manage / app-permissions` (cron 05:17 UTC + ручной
запуск) сам снимает факт (JWT установки + практические пробы), сравнивает
с `app-manifest.yml` и пишет отчёт в дневник `harness-core#15`. Если в
отчёте «не хватает прав» — выдать право в UI GitHub один раз; дёргать
владельца за каждым новым permission не нужно.

## 4. Живой A/B P1.3

Как устроен (факт 2026-12-06/07, план `HARNESS_RECOVERY_AND_MEMORY_PLAN.md`,
P1.3):

- 3 пары held-out issue **18–23** в `harness-core` (18/19 `truncate`,
  20/21 `formatDuration`, 22/23 `useDebouncedValue`); тела внутри пары
  идентичны, маркер `<!-- ab-pair:pairN -->`;
- каждая пара прогонялась в режимах `baseline` и `retrieved` с одного base
  SHA `fa49ca0` через `work / agent` (input `memory_mode=...`);
- сухой режим: `HARNESS_DRY_RUN=true` + `HARNESS_PAUSED=true` — merge
  запрещён; все 6 прогонов success, созданы PR `sandbox#17–#22` без merge.

Числа отчёта `core/scripts/ab_report.py` (отчёт и артефакты — внешний архив
`.harness-state/ab_live/` в workspace, вне git):

- wall-time: baseline 964.6 с vs retrieved 910.4 с (avg по 3 прогонам);
- attempts: 1.33 vs 1.33; cost 0.0 (бесплатный ключ); retrieved получал
  2 урока в промпт; baseline-промпты внутри пар побайтово идентичны.

Что решает оператор (P1.4): включать ли `HARNESS_MEMORY_ENABLED` для обычной
очереди (`work/scripts/fetch_issue.py` читает флаг; в ручном A/B его уже
выставляет `work / agent` для режима `retrieved`). Решение — по совокупности
метрик, не по одному прогону; вердикт в план пока не записан. Включение —
отдельным шагом; без флага очередь работает в shadow (prompt не меняется).

Как откатить: выключить переменную `HARNESS_MEMORY_ENABLED` — это и есть
rollback по формулировке P1.4. A/B-задачи с dry-run PR: проверить diff и
слить вручную (`core / publish`, `force_merge=true`) либо снять эксперимент
`core / resume` — он снимает лейблы `harness:dry-run` и возвращает задачи
в обычную очередь.

## 5. Разбор упавшего прогона

Упал = лейблы `harness:failed` / `harness:blocked` на issue. Алгоритм:

1. Открыть issue в `harness-core` (фильтр по лейблу).
2. Комментарий «Harness: что происходит» (`harness-progress v1`): какая
   стадия `failed` (Issue в очереди → Диспетчер → work/agent → Агент и
   модель → Патч и guard → Проверки target → Pull request → Внешняя
   проверка → Merge → Итог) + ссылки на runs и PR.
3. Run в `harness-work` (`work / agent`) → артефакт `harness-output`
   (хранится 7 дней): `route-*.log`, `route-*.jsonl`, `meta.json`,
   `patch.diff`.
4. Причина человеческим языком — в комментарии **«## Harness: ошибка»**
   (оттуда же её берёт дневной дайджест).

Типовые случаи:

| Симптом | Что это | Что делать |
|---|---|---|
| NIM 429 / таймаут | провайдер моделей, не задача: wrapper идёт по цепочке маршрутов дальше | подождать; проверить `work / check-models`; вернуть задачу лейблом `harness:task` (`/harness retry`) |
| Guard отклонил | задача нарушает правила: генераты (`node_modules` / `dist`), секрет, tests/deps без лейблов | при необходимости добавить `allow-tests` / `allow-deps` и повторить `core / publish` с тем же `run_id`; иначе переписать задачу |
| Verify красный | тест в target упал: job `external / verify` в `harness-verify` и логи в артефакте | чинить новой задачей; статус не выставлен — PR остаётся pending |
| `harness:active` завис | notify потерян; watchdog снимет после `WATCHDOG_MINUTES` (450) | дождаться failed, затем manual retry |

`harness:blocked` снимается только `core / resume` — он же сбрасывает счётчик
ошибок и возвращает задачи в очередь.

## 6. С чего начать день

1. **Дневник `harness-core#15`** — свежий «Дневной дайджест»: очередь,
   активные, провалы (cron 06:00 UTC; задержка 1–2 ч — норма).
2. **Проекты** — «Живые проекты» и «Итог:» проектного отчёта: слитые PR,
   вердикт тест-юзера, задачи в работе.
3. **Провалы** — issue с `harness:failed` / `harness:blocked`: «## Harness:
   ошибка», разобрать по алгоритму из раздела 5, вернуть в работу
   (`/harness retry`, `core / resume`).
4. **Что требует оператора**: dry-run PR (diff → `core / publish` с
   `force_merge=true` или `core / resume`), `harness:needs-approval`
   (kernel PR — merge вручную, закрыть issue), `harness:needs-labels`
   (добавить allow-лейблы, повторить publish с тем же `run_id`).
5. **Пауза и права** — `HARNESS_PAUSED` не `true`? В дневнике — отчёт
   `manage / app-permissions`: если «не хватает прав», выдать в UI GitHub
   (разовый шаг); чек-лист секретов Harness² — раздел 3.
