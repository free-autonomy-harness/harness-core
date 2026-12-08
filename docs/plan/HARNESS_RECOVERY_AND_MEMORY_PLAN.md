# План harness: стабилизация → structured memory → надёжность

> **Где лежит:** этот файл теперь версионируется в репозитории `core`
> (`core/docs/plan/HARNESS_RECOVERY_AND_MEMORY_PLAN.md`); в корне
> workspace осталась символическая ссылка. Раньше план жил только в
> неверсионируемой директории — правки могли потеряться.

Переписан 2026-12-02 по запросу владельца (список недоделок P0–P3) после проверки
кода (`core`, `work`, `verify`, `manage-settings`) и живого состояния GitHub
(issue #13, PR sandbox, prod Pages).

## 0. Как пользоваться планом

### 0.0 Точка входа (снимок 2026-12-04, вечер — автономный цикл работает, идёт вторая песочница и A/B)

> **Обновление 2026-12-06:** A5 закрыт вживую (2026-12-05: `harness-lab` —
> первый зелёный PR `lab#7`, scaffold #8/#9/#10, деплой, live URL +
> verify-live `47560905043`); P2.5 закрыт (живая таблица покрытия в PR
> `harness-lab#5`/`#6`, CV84/CV96); P1.3 по-прежнему ждёт живой пакет
> (≥3 held-out пары); нововведения Harness² (P-H2.x) применены как код,
> живой проверки нет; A6 — после Harness². Список «осталось» ниже приведён
> в соответствие с этим. **Тем же разбором core#17 добавлены P2.6–P2.8**
> (отчётность для человека: финальный блок при merge, «Итоги дня» в
> дайджесте, README «Как читать статус») — они не заблокированы и идут
> первыми в очереди.
>
> **Обновление 2026-12-07:** P1.3 — живой пакет A/B проведён (6 прогонов,
> 3 пары held-out issue 18–23, dry-run, отчёт снят), вердикт P1.4 ждёт
> оператора. P-H2.7: security-review merger/ревьюера отработан, hardening
> применён (`manage-settings@8903b1e`, `verify@45b4907`); живой
> approve/reject — впереди. A4-хвост и A6 — без изменений.

**Автономный дневной цикл подтверждён вживую и остаётся замкнутым.** Сегодня
день состоял из живых прогонов, а не из деклараций:

- `core / daily` по cron (run `47285064540`) → дайджест #15, продвижение
  backlog → task, dispatch тест-юзера, wake dispatch; тест-юзер дал
  `done ✅` по SPEC sandbox, SPEC PR смержен автоматически.
- Три найденных циклом бага закрыты и протестированы: доверенные боты
  (`core@6c308db`), SPEC PR 422/дубли (`work@cdbe111`), alias проекта в
  задачах (`work@7957910`, `core@e5257e8`).
- Авто-merge SPEC PR (`manage-settings@8820f59`, `work@98cb0cf`), FSM
  саб-ишью (`core@db5a675`), cost-отчёт + сохранение cost-хвоста
  (`core@30a0774`, `work@899feb4`), тест-юзер в дневнике
  (`core@b0552db`, `work@0d8c698`), живая канарейка revert
  (`core@e170ca0`, PR sandbox #14, run `47321590439`).
- P2.5: coverage-отчёт Done when готов кодом и тестами
  (`core/scripts/done_when_coverage.py`, 24 теста); живая публикация
  с таблицей ещё не видена.
- Разбор артефакта `core#14` (run `47289402248`) подтвердил: агент реально
  проверял build/production HTML/MIME/base path; нерелевантный state был
  записан ручным `core/state` (ops-проверка P2.3) и восстановлен из артефакта
  с сохранением cost-хвоста. Дубликаты полных вердиктов тест-юзера на #13
  устранены (`work@ebdb444`).
- A/B-обвязка P1.3 дополнена: `work / agent` принимает
  `memory_mode=baseline|shadow|playbook|retrieved`
  (`work@4d3d011`), `ab_report.py` различает `playbook`
  (shadow+playbook остаётся shadow-прогоном).
- A5: реальный `manage / repo-new --mode create` создал
  `free-autonomy-harness/harness-lab` (public, run `47336792187`); два
  бага bootstrap найдены и закрыты (issue в target → core#16; пустой репо
  без ветки → `initial_commit` + ручной bootstrap-коммит `9945400c`);
  protection/Pages применены, первый прогон агента вскрыл ещё два бага
  (требования профилей в промпте + формат `--verify-json`), оба закрыты
  (`core@97bfcf6`, `work@15fc62f`, `work@7b44888`).

**Итог по изначальному плану — сделано:**

- P0.1–P0.8 целиком: scaffold Pages, Pages `build_type=workflow`, красный и
  зелёный `external/verify`, живой post-deploy gate, снятие dry-run,
  документация/реестр, надёжность model chain (partial, idle-watchdog,
  бюджет, транскрипт, читаемые ошибки).
- P1.1 и P1.2: доверенный публикатор lessons + enforcement retrieval
  (TTL/outcomes/status/supersedes).
- P2.1–P2.4: per-issue failures, per-issue concurrency, cost-отчёт и
  ops-пересчёт, живая проверка `external/verify` на revert PR.
- A1, основная часть A2 (тест-юзер + SPEC-надзор), A3 (дневной цикл и
  дайджест/задачи/cost), основа A4 (саб-ишью + FSM), A5-смок и живое создание
  репо.

**Итог по изначальному плану — осталось (в порядке работ, обновлено 2026-12-07):**

1. ~~A5~~ — **закрыт 2026-12-05**: `harness-lab` — первый зелёный PR
   (`lab#7`, merge `5711c924af`), Pages scaffold (#8/#9/#10), live URL +
   verify-live `47560905043`, core#16 закрыт (`harness:done`, run `47555323710`).
2. P1.3 — **живой пакет собран 2026-12-06/07** (6 прогонов на 3 парах
   held-out issue 18–23, base `fa49ca0`, dry-run, PR sandbox#17–#22 без
   merge; отчёт снят: baseline avg wall 964.6 с vs retrieved 910.4 с,
   attempts 1.33/1.33, cost 0.0, retrieved получал 2 урока; артефакты —
   внешний архив `.harness-state/ab_live/`). **Осталось решение P1.4** по
   `HARNESS_MEMORY_ENABLED` — за оператором, по совокупности метрик, не по
   одному прогону. Эти же данные — вход для Harness²-плана
   (P-H2.1/P-H2.3); инструментарий готов (`core@a713705` +
   ревью-фиксы `core@3019e70`/`core@7a4b228`).
3. ~~P2.5~~ — **закрыт**: живая публикация с coverage-таблицей подтверждена
   в PR `harness-lab#5`/`#6` (оба пункта покрыты; CV84/CV96); no-PR evidence
   тоже вживую (CV89: core#16, run `47555323710`).
4. **P2.6–P2.8 — отчётность для человека** (добавлены 2026-12-06 по разбору
   core#17: «все в таймаут, а что произошло — непонятно»): P2.6 — финальный
   блок «Сделано / Проверено / Осталось» при закрытии по PR; P2.7 — секции
   «Итоги дня» и «Живые проекты» в ежедневном дайджесте #15; P2.8 — README
   «Как читать статус». Выполняются первыми, они не заблокированы.
5. A4-хвост: авто-merge саб-ишью в общем потоке publish.
6. **Нововведения Harness²** (P-H2.1–P-H2.7, рекурсия улучшения харнеса):
   отдельный план
   [`HARNESS2_RECURSION_PLAN.md`](HARNESS2_RECURSION_PLAN.md) — по решению
   владельца внедряются после завершения текущего. Код применён
   (P-H2.1/.2/.4/.5/.6/.7a), живой проверки нет.
7. **A6 — формальный 7-дневный аудит перенесён владельцем ПОСЛЕ нововведений**;
   дневник #15 продолжает заполняться автоматически, оценка будет по
   накопленным записям «до/после» (это же закроет 3-дневный критерий A3).
8. P3.1/P3.2 — отложены по плану до доказанной пользы BM25;
   P3.3 (перенос разработки владельца на GitHub как новый target-репо) и
   P3.4 (Harness² как офлайн-лаборатория для оценки правок харнеса, не
   миграция) — после Harness² и A6 (решения владельца 2026-12-06).

### 0.1 Правила работы с планом

- Этот файл — единственный источник правды по порядку работ.
  `HARNESS_HARDENING_PLAN.md` — исторический (его P0–P4 закрыты), `NEXT_ISSUE.md`
  и `NEXT_ISSUE_PROPER.md` — черновики issue #10 (устарели; актуальная регрессия —
  issue #13).
- Статусы: `[x]` сделано и подтверждено кодом; `[~]` сделано в коде, но **не
  подтверждено вживую**; `[ ]` не начато.
- У каждого пункта есть **критерий приёмки** — наблюдаемое событие/лог, а не
  «починил». Пункт без критерия не считается закрытым.
- Ничего не считается сделанным «по коммиту»: коммит в `work`/`verify`/`core`
  доказывает только наличие кода, а не рабочее поведение в пайплайне.

### 0.2 Карта плана человеческим языком (снимок 2026-12-08)

Коды P/A/H2 — историческая нотация, ничего не стираем: **P** — этап работ
(P0 стабилизация, P1 память, P2 надёжность/отчётность, P3 позже, P4 модульность,
P5 дальний ящик; `P-H2.x` — отдельный план Harness²), **A** — автономная ветка
(A1 качество, A2 тест-юзер, A3 дневной цикл, A4 саб-ишью, A5 репо, A6 аудит).
Проще: P — «что делаем», A — «как харнес живёт без человека».

| Код | Читаемое имя | Статус | Следующее наблюдаемое событие |
|---|---|---|---|
| P1.4 | Память: когда включать по умолчанию (после ≥10 пар A/B) | `[~]` | Отчёт расширенного A/B; включение `HARNESS_MEMORY_ENABLED` — отдельным шагом с откатом |
| A2 | Тест-юзер вместо счётчика итераций | `[~]` | FSM полностью переходит на саб-ишью (A4 закрыт), счётчик удалён |
| A3 | Дневной цикл 24/7 — оценка наблюдения | `[~]` | Формальная оценка 3 дней по дайджесту #15 |
| A6 | Аудит автономии: 7 дней без незапланированных пушей | `[~]` | Отчёт по записям «до/после» Harness²; если к 2026-12-21 H2 не проверен — старт параллельно |
| P4.1 | Хроника по месяцам + сайт | `[x]` | Живой файл `2026-12/2026-12-08.md`, PR #1 merge, сайт на Pages (2026-12-08) |
| P4.2 | Коннекторы внешних сервисов (Telegram и др.) | `[ ]` | Живой dispatch от publish/daily → доставка в чат; после разморозки топологии |
| P4.3 | Минимум ручных касаний владельца | `[ ]` | Чек-лист в operator-runbook с разметкой пунктов + регрессия «отчёт противоречит сам себе» |
| P3.1 | Coding-субагент с отдельным worktree | `[ ]` | Отложен до Harness²+A6 |
| P3.2 | Умная память (embeddings/ACE/DSPy) | `[ ]` | Только после доказанной пользы BM25 |
| P3.4 | Harness² как офлайн-лаборатория (benchmarks, не миграция) | `[ ]` | После A6, по явному решению владельца |
| P5.1–P5.5 | Масштабирование: ключи, сложность 1–6, роли субагентов, EN→RU | `[ ]` | Дальний ящик: дизайн + решение владельца, в очередь не брать |

Harness² (живые проверки редактора/ревьюера/merger) — отдельная карта в
[`HARNESS2_RECURSION_PLAN.md`](HARNESS2_RECURSION_PLAN.md), раздел 1.1.

---

## 1. Установленные факты (проверено 2026-12-02)

### 1.1 Что сломано в проде

- sandbox PR #8 (core issue #10) смержен в `main` 2026-12-02T00:14Z, merge
  `fa5168a`. Приложение есть (React 18 + Vite 5 + Tailwind, `api/chat.ts`,
  147 unit-тестов по отчёту прогона, Playwright e2e), но деплой сломан:
  - в репозитории **нет `.github/workflows/**` вообще** → Pages публикует исходники
    через Jekyll. Проверено: `GET /harness-sandbox/` отдаёт исходный `index.html`
    с `<script src="/src/main.tsx">`; абсолютный путь `GET /src/main.tsx` → **404**
    → React не стартует → вечный «Loading AI Chat…»;
  - `vite.config.ts` не задаёт `base: '/harness-sandbox/'` → даже собранный
    `dist` ломался бы под base path Pages;
  - `/api/chat` существует только как Vite-middleware (dev/preview) и как
    serverless-хендлер; на статических Pages runtime отсутствует → в проде
    endpoint не существует вовсе;
  - `.env.example` и `src/constants.ts` всё ещё указывают устаревшую
    `nvidia/nemotron-3-ultra-550b-a55b` (в chain харнеса такой модели уже нет);
  - нет timeout/error/retry: «Loading» не имеет выхода из состояния ожидания.

### 1.2 Что уже реализовано в коде (старые этапы 1–3) — **проверять вживую, не переписывать**

| Коммит | Что сделано |
|---|---|
| `core` b007e25 | профили verify (`core/verify/profiles.py`, `node-vite`, fail-closed), post-deploy gate (`core/publish/deploy.py`), обновление body переиспользуемого PR |
| `verify` 39edb80 | auto-detect профиля `node-vite`, trusted Playwright smoke против production preview (`verify/scripts/node_vite_smoke.cjs`), режим `verify-live` (`--live-url`), артефакт `browser-diagnostics-<sha>` |
| `work` 91f04ac | обязательные read-only explore/review сабагенты, atomic queue, route deadline, structured route diagnostics, `docker --init`, deep smoke, shadow memory (`work/scripts/structured_memory.py`, отчёт `memory.json` в артефакте) |

Следствие: старые «Этап 1/2/3» — это **не задачи разработки, а задачи живой
проверки**. Разработка уже в коде.

### 1.3 Живое состояние на момент переписывания

- core issue **#13** — регрессионная задача, создана 2026-12-02T17:18Z,
  labels `harness:active` + `target:sandbox`, итерация 1/7; агент работает
  (`work/agent` run `46933134418`, старт 17:24Z, base = `fa5168a`).
- **Блокер 1 (новый, его не было ни в одном плане).** Guard запрещает агенту
  менять `.github/workflows/**` в target: `core/guard/rules.yml:11`,
  `core/guard/check.py:173-178` — для `target != core` это violation
  «denied path», механизма исключения нет. Issue #13 требует именно
  Pages-workflow в sandbox → текущий прогон упадёт на guard (патч отклонён),
  либо workflow не появится вовсе.
- **Блокер 2.** `manage-settings` не управляет GitHub Pages
  (`settings.yml`/`apply.py` — нет `pages`), т.е. source «GitHub Actions» не
  настраивается автоматически; Jekyll-публикация остаётся включённой.
- **Блокер 3 (мягкий).** `deployment.workflow_names` в `core/targets/sandbox.yml` =
  `["pages build and deployment", "Deploy to GitHub Pages"]`. `deploy.py` сверяет
  имя workflow (casefold) и `head_sha == merge_sha`; если имя не совпадёт — gate
  будет 2400 с ждать и упадёт.
- **Риск 4.** `HARNESS_DRY_RUN`/`HARNESS_PAUSED` — repo variables; из этой среды
  их не прочитать (Actions API отдаёт 401 без токена). Значение проверяется
  через `core / health` или UI до merge.

---

## 2. P0 — стабилизация (делаем сейчас)

### [x] P0.1 Снять блокер с workflows в target

> **Сделано 2026-12-02.** Вариант (A) — доверенный scaffold: `core/deploy/scaffold.py`
> + шаблон `core/.github/workflows/scaffold.yml`, доставка в target через PR
> (ветка → PR → `harness/verify` → `external/verify` → squash-merge), guard не
> ослаблен. Прогон scaffold `46968933537` = success, PR sandbox #9 смержен.
> В sandbox появился `.github/workflows/deploy.yml` (`Deploy to GitHub Pages`),
> workflow `active`; на push `527ec042` отработал и упал ровно на
> `production bundle does not use the Pages base path /harness-sandbox/`.
> Текст issue #13 обновлён: «workflow уже создан harness'ом — не трогать».

Нужно решение, как в sandbox попадёт Pages-workflow.

- **(A, рекомендуемый) Доверенный scaffold.** `core`/`manage-settings` создаёт
  типовое workflow-деплоя в target из шаблона: `npm ci` → typecheck → test →
  `npm run build` → `actions/upload-pages-artifact` → `actions/deploy-pages`,
  имя ровно `Deploy to GitHub Pages`. Один шаблон на все `node-vite` targets,
  параметризация — из `targets/<alias>.yml`. Агент правит только код приложения;
  guard не ослабляется вообще. В task-тексте issue #13 нужно заменить «создай
  workflow» на «workflow предоставлен harness».
- **(B) Разрешить агенту.** Label `allow-workflows` + флаг в манифесте + жёсткая
  валидация YAML (запрет `pull_request_target`, `workflow_run`, `secrets.*`,
  `permissions` по умолчанию ≤ read; allow-list путей). Тогда PR агента с
  workflow пройдёт guard, но это supply-chain риск: агент получает возможность
  выполнить произвольный код с токеном репозитория на push в `main`.
- **(C) Править sandbox вручную** — нарушает принцип «правку готовит harness».
  Отвергаем.

**Критерий приёмки:** в `harness-sandbox` есть workflow с ожидаемым именем,
он триггерится на push в `main` и публикует `dist`; guard для агентских
патчей не ослаблен (в варианте A — не изменён вовсе).

> Внимание к текущему прогону #13: даже после merge scaffold'а на `main`
> агентский diff (считается от base `fa5168a`) может содержать
> `.github/workflows/deploy.yml` → guard отклонит патч целиком. Поэтому вариант A
> требует либо варианта B на время прогона, либо перезапуска #13 с обновлённым
> текстом задачи («workflow не трогать»).

### [x] P0.2 Настроить Pages source = GitHub Actions

> **Сделано 2026-12-02.** `manage-settings/scripts/apply.py`: блок `apply_pages`,
> `settings.yml` (`pages.enabled/build_type=workflow`), тесты `tests/test_pages.py`.
> `PUT /repos/free-autonomy-harness/harness-sandbox/pages {"build_type":"workflow"}`
> → 204, `pages build_type: workflow`.
> **Обновление 2026-12-05:** разрешение выдано — artifact `app-permissions`
> (run `47488063434`) и UI подтверждают у App `free-autonomy-harness-settings`
> `Pages: read & write`. Это снимает исходный блокер, но **не** даёт create:
> живой `POST /repos/harness-work/pages` installation-токеном отдаёт
> 403 `Resource not accessible by integration` даже с `pages: write`
> (диагностический manage run `47516484805`, temp-ветка удалена), `PUT /pages`
> работает. Новый target больше не требует ручного создания сайта:
> scaffold-шаблон включает `actions/configure-pages@v5` с `enablement: true`
> (`core@7ae9602`, CV95) — сайт включает `GITHUB_TOKEN` workflow'а.

Добавить в `manage-settings/scripts/apply.py` блок Pages: `build_type=workflow`,
проверка/сброс legacy pages build. Плюс проверка, что репозиторий вообще
включён в Pages.

**Критерий приёмки:** `GET /repos/free-autonomy-harness/harness-sandbox/pages`
отдаёт `build_type=workflow`; после P0.5 прод отдаёт собранный `dist`.

### [x] P0.3 Подтвердить, что gate **падает** на сломанном `fa5168a` (не ждя #13)

> **Сделано 2026-12-02.** `external / verify` в `harness-verify`, `mode=ref`,
> `head_sha=fa5168ada63bca4d0b815119e6475d2275eb753f`,
> `live_url=https://free-autonomy-harness.github.io/harness-sandbox/` →
> run `46946410164` = **failure**, причина
> `Error: source-only /src/main.tsx found in production HTML; Vite dist was not deployed`,
> статус `external/verify=failure`. Падение на том самом коде, который
> чинит #13, — то есть гейт рабочий и «зелёный» результат нельзя выдать
> за сработавший вхолостую.

Ручной прогон внешнего верификатора (Actions → `external / verify` → Run
workflow, токены не нужны):

- `mode=ref`, `target=sandbox`,
  `target_repo=free-autonomy-harness/harness-sandbox`,
  `head_sha=fa5168ada63bca4d0b815119e6475d2275eb753f`,
  `live_url=https://free-autonomy-harness.github.io/harness-sandbox/`.

Ожидаемый результат: **FAIL** с «source-only /src/main.tsx found in production
HTML; Vite dist was not deployed» (или эквивалентной диагностикой), статус
`external/verify=failure` на `fa5168a`, артефакт `browser-diagnostics-fa5168a`.

**Критерий приёмки:** зафиксирован красный прогон гейта на сломанном SHA —
это и есть критерий «этапа 1» из старого плана, впервые проверяемый на живом
окружении. Дополнительно (желательно) — `mode=ref` без `live_url` на том же SHA:
`npm ci`/build проходят, а trusted preview-smoke падает на отсутствии
корректного base path.

### [x] P0.4 Прогнать #13 до merge и подтвердить, что gate **проходит** на исправлении

> **Сделано 2026-12-03.** Прогон на новом коде `work@2335eaf` (run `47077706220`)
> завершился success: kimi отсеян preflight (NVIDIA 503), mistral и glm убиты
> watchdog'ом простоя (1215.6s/1217.8s > 1200s), nemotron довёл задачу
> (`finished=true`, iteration 2). PR sandbox #10: `harness/verify` и
> `external/verify` = **success** на head `29be5f09`; в диффе —
> `base: '/harness-sandbox/'` (vite.config.ts), актуальные model IDs,
> таймаут/abort в api/chat. Тем же кодом, который падал в P0.3, гейт теперь
> зелёный на исправлении — критерий «этапа 1» закрыт в обе стороны.

- Дождаться PR агента; убедиться, что в диффе есть: `base: '/harness-sandbox/'`,
  Pages-workflow (или scaffold), замена бесконечного Loading на
  timeout + понятную ошибку + retry, рабочий `/api/chat` (внешний/serverless
  backend, публичный `VITE_API_URL`, ключ только server-side, CORS/rate-limit/
  timeout/abort, обработка 400/401/429/503, настоящий SSE), актуальная модель по
  умолчанию.
- Внешний `external/verify` на head PR → success; `harness/verify` — success.

**Критерий приёмки:** PR зелёный по обоим статусам; `external/verify` на
исправленном SHA прошёл тем же кодом, который упал в P0.3.

### [x] P0.5 Живой post-deploy gate (первый в истории)

> **Сделано 2026-12-03.** После merge PR #10 (merge SHA `3230dcc`): publish
> дождался Actions deployment на merge SHA (sandbox run `47129916473`),
> dispatch'ил `verify-live` (external/verify run `47130138957` = success),
> и только затем `harness:done` + issue закрыта. Live URL
> `https://free-autonomy-harness.github.io/harness-sandbox/` отдаёт собранный
> `dist`: source-only `/src/main.tsx` отсутствует, все ассеты под
> `/harness-sandbox/` (проверено fetch'ем HTML 2026-12-03).

После merge `core` обязан: дождаться Actions deployment **именно на `merge_sha`**
(по `deployment.workflow_names`) → dispatch'ить `verify-live` с `live_url` →
дождаться `external/verify=success` на `merge_sha` → и только затем
`harness:done` + закрыть issue.

**Критерий приёмки:** в live-progress комментарии issue #13 стадия `deploy`
= `done`; issue закрыта ботом; live URL отдаёт собранный `dist` (в HTML нет
`/src/main.tsx`), приложение стартует, «Loading AI Chat…» не остаётся.

**Риск:** `wait_for_deployment` берёт только `event=push` runs и сверяет имя
workflow. Если Pages-запуск называется иначе — расширять `manifest.workflow_names`,
а не править код гейта.

### [x] P0.6 Снять `HARNESS_DRY_RUN` и смержить

> **Сделано 2026-12-03.** Первый publish (после агента) штатно создал PR и
> остановился в `harness:dry-run` — гейт отработал как задумано. Затем
> `core / resume` (`[resume] pause=false failures=0 dry_run=false`) и ручной
> `core / publish` (run `47129304563`) смержили PR #10 без force_merge.
> Метка `harness:dry-run` использовалась по назначению, обход не потребовался.

- До merge: проверить фактические значения `HARNESS_DRY_RUN` и `HARNESS_PAUSED`
  (через `core / health` / UI) — в этой среде Actions APIvariables отдаёт 401.
- После зелёного P0.4/P0.5: `HARNESS_DRY_RUN=false`, merge выполняется
  автоматически (или squash вручную для уже доказанного PR; `force_merge=true`
  — только как осознанный обход для конкретного PR).

**Критерий приёмки:** merge состоялся без обхода dry-run; метка
`harness:dry-run` не используется как норма.

### [x] P0.7 Обновить документацию и реестр возможностей (append-only)

> **Сделано 2026-12-04.** `core/docs/CAPABILITIES.md` — реестр CV01–CV83
> (append-only, новые записи CV79–CV83 добавлены сегодня: авто-merge SPEC PR,
> FSM саб-ишью, cost-хвост, интеграция test-user в дневник, ops-инструмент
> cost-отчёта); `core/docs/operations.md` — строки «Инциденты» (guard denied
> path, 403 branch protection, Variables vs Actions, `/installation` 404,
> `repositories: owner/name`) и раздел «Ежедневно» с переменными состояния;
> `manage-settings/README.md` — полная карта репозитория (файл-источник прав
> App, самопроверка, грабли GitHub, `manage / repo-new`); устаревшее
> «TODO phase 3: браузерные проверки» переписано по факту (см. operations.md).
> Критерий приёмки: docs соответствуют коду, в реестре видны новые
> возможности и их статус (PARTIAL — только у CV63, ограничение образа).

---

## 2.1 P0.8 Надёжность model chain (добавлено 2026-12-02 после разбора артефакта)

Источник: прогон `work/agent` `46933134418` (3 ч 15 мин, **ноль результата**).
Артефакт скачан и разобран; выводы ниже — по фактам лога и `meta.json`,
а не по догадкам.

**Что показал разбор (важно: проблема не в конкретной модели).** Heartbeat
смотрит изменение файлов, а не stdout, и по нему видно: glm менял файлы
каждые 60–480 с, nemotron — каждые 60–120 с. То есть маршруты **работали**,
просто медленно; «нулевой вывод» в старом разборе — это artifact пустого
stdout, а не отсутствия работы. Все три бага — в harness, а не в моделях:

| # | Баг | Симптом | Фикс |
|---|---|---|---|
| 1 | Частичный результат выбрасывался | `run_chain.py` на `exit != 0` делал `patch_path.unlink()`; 58 мин работы mistral (переписывание `api/chat.ts`) исчезли | `save_partial_patch()` + статус `partial`; правки остаются в workspace и в артефакте отдельным файлом |
| 2 | Зависший маршрут съедал час | heartbeat писал возраст простоя, но не убивал маршрут | watchdog: нет изменений файлов `ROUTE_IDLE_SECONDS` (1200) → `docker rm -f`, причина в отчёте читаемая |
| 3 | Цепочка не выдавала ничего за 3+ часа | `publish` отвергал `status != success` | `validate_meta` принимает `partial`; PR помечается `[partial]`, **не мержается**, задача уходит в `harness:continue` и следующая итерация продолжает с этой ветки |
| 4 | Лог маршрута пустой, handoff слепой | `hermes -z` по контракту печатает на stdout **только финальный ответ** | запуск через `chat --oneshot -q --format stream-json` (JSONL-транскрипт) **с откатом на `-z`**, если образ не умеет; выжимка транскрипта уходит в handoff |
| 5 | Бюджеты не влезали в лимит job'а | сумма маршрутов 390 мин > `timeout-minutes: 360`; при убийстве job'а шаг `Upload harness output` не выполняется → артефакта не было бы | маршруты выровнены по 3900 с (сумма 325 мин) + общий `HARNESS_CHAIN_BUDGET_SECONDS=20400` (340 мин) → цепочка останавливается **мягко**; тест-инвариант в `work/tests/test_chain.py` |
| 6 | Диагностика падения нечитаемая | `exit 143: .223` — хвост бесполезного stderr | коды 128+N расшифровываются (`terminated by SIGTERM`) |

**Принцип, который зафиксирован явно:** отказ любого маршрута не должен
уничтожать работу остальных и не должен приводить к «пустому» прогону.
Partial — это не «успех» и не «провал», а «начато, не закончено»; merge
для partial запрещён, гейт (verify/review) имеет приоритет над partial
(отклонённый гейтом патч не публикуется вообще).

**Что осталось за рамками этого раздела:** «Response remained truncated after
4 continuation attempts» — это обрыв ответа **внутри** Hermes (провайдер
оборвал стрим). Harness на это не влияет; лечится тем, что результат такого
обрыва теперь сохраняется, а не выбрасывается.

**Статус:** код в `work` (`39a7f32`, `92f01fc`, `54915c3`, `e8d6d76`, `3a447a3`,
`2335eaf`) и в `core` (`7512f46`) — в `main`; тесты `work` 83, `core` 101 —
зелёные. Живая проверка: `work / check-models` (mode=full, route=...).
Pinned-образ **не умеет** `chat --format stream-json` (падает на разборе
аргументов, `exit 2`, до старта агента) → рабочий путь — legacy `-z`, и он
теперь разбирается верно: stdout = финальный ответ, шум stage2/apt уведён в
stderr. Smoke nemotron (run `46989414073`) = **success**, `exit 0`,
`final answer: OK`. Проверка поддержки stream-json делается один раз на образ
(маркер `.hermes-transcript-<digest>.json`), а не на каждый маршрут.

> **Chain v2 — решение владельца 2026-12-07:** порядок цепочки меняется
> только на «по убыванию способностей в кодинге»:
> `kimi-k3.1-pro → glm-5.3-flash → minimax-m3.1-flash → inkling-2-small →
> mistral-large-4 → nemotron-3.5-super-vl` — Inkling 2 Small добавлен
> между MiniMax и Mistral. Шесть маршрутов × 3900 с не влезают в жёсткий
> лимит job'а GitHub (360 мин), поэтому per-route timeout 3900 → 3300 с
> (6 × 55 мин = 330 мин < 360), `HARNESS_CHAIN_BUDGET_SECONDS` 20400 →
> 19800 с; инвариант `test_route_budgets_fit_into_job_timeout` сохранён.
> GLM остаётся в цепочке по решению владельца, несмотря на нестабильность
> провайдера, — мёртвый маршрут отсеет preflight 2+2. Живая проверка:
> `work / check-models` (route=inkling-2-small-nvidia) и первый живой
> прогон агента на новой цепочке.
> **2026-12-08: Kimi и GLM недоступны** (провайдеры лежат); MiniMax
> отвечает, но 429-ит при высокой параллельности. Решение владельца
> (2026-12-08): `model_chain.json` не трогаем — мёртвые маршруты отсекает
> preflight 2+2, по восстановлении они вернутся в работу сами; субагенты
> разработки — только MiniMax и Mistral.

---

## 3. P1 — structured memory (write-path)

### 3.1 Что уже есть (read-only часть)

`work/scripts/structured_memory.py`: `validate_lesson` (схема + forbidden
patterns: URL, raw CoT, секреты, `harness:task`), `load_snapshot` (version,
≤1000 уроков, sha256 дайджест), `retrieve` (лексический BM25-подобный скоринг,
≤3 урока, namespace `target`+`task_type`+`language`, `exclude_issue`),
`render` (помечает уроки как UNTRUSTED DATA, лимит 2500 символов).
`work/scripts/fetch_issue.py`: `HARNESS_MEMORY_ENABLED` / `_SHADOW` / `_STRICT` /
`_SNAPSHOT` / `_TASK_TYPE` / `_LANGUAGE`; отчёт выборки — `memory.json` в
артефакте; без `ENABLED` prompt остаётся byte-identical baseline.
`work/memory/published.json` — пустой snapshot `{"version":"2026-12-02.empty","lessons":[]}`.

### 3.2 Чего нет (и это правда, а не «почти готово»)

- **Публикатора lessons нет вообще** — никто не пишет snapshot; в репозитории
  нет ни скрипта, ни workflow, который собирает уроки из успешных прогонов.
- **TTL/outcomes не применяются:** `ttl_days` только валидируется (положительное
  int), но `retrieve` не смотрит на `created_at`/`ttl_days`/`status`/`supersedes`/
  `outcomes` → просроченные уроки выдаются так же, как свежие.
- **A/B-обвязки нет:** `memory.json` пишется, но никто не собирает отчёты и не
  сравнивает режимы.

### [x] P1.1 Публикатор lessons (доверенный offline-процесс)

> **Сделано 2026-12-03.** `core/scripts/publish_lessons.py` (publish: validate
> → карантин → дедуп → versioned snapshot, атомарная запись; facts: выжимка
> артефакта verified-прогона для кураторства) + `core/.github/workflows/lessons.yml`
> (manual dispatch, mode publish|facts, пишет в harness-work только через PR).
> Первая публикация: PR harness-work #1 (2 урока, карантин пуст) смержен
> оператором → `work/memory/published.json` version `2026-12-03.b55dd098` на
> main. Тесты: 9 в core, валидатор схемы — из `work/scripts/structured_memory.py`
> (единственный источник схемы). Осталось по плану: `lessons.yml` учит
> `external/verify=success` только операторской политикой; в P2 можно добавить
> автопроверку источника по merge SHA.

- Отдельный скрипт + workflow (в `work` или `core`), запуск вручную/cron, с
  собственным доверенным токеном; **не** запускается агентом.
- Источники: только прогоны, у которых `external/verify` = success (и, если
  есть, успешный `verify-live`) на merge SHA; никаких непроверенных/откатанных.
- Извлечение урока: `failure class/symptom`, подтверждённая причина, действие,
  `verify_evidence`, `source_run`/`source_issue`, версии prompt/моделей,
  timestamps, TTL, outcomes.
- Валидация: `structured_memory.validate_lesson`; всё, что не прошло —
  в `memory/quarantine/<run_id>.json` и **не публикуется**.
- Публикация: атомарная запись versioned snapshot (`version` = дата + sha),
  коммит/PR в `harness-work` (агент туда не пишет), запрет raw CoT, секретов,
  окружения, полных логов и патчей (FORBIDDEN-паттерны уже есть).
- Anti-patterns (провалившиеся прогоны) — отдельным namespace, никогда не
  смешиваются с positive memory.

**Критерий приёмки:** ≥1 опубликованный урок; `version` снапшота изменился;
quarantine отрабатывает на заведомо мусорном уроке (есть тест); в снапшоте
нет секретов и сырых логов.

### [x] P1.2 Enforcement в retrieval (TTL/outcomes/status/supersedes)

> **Сделано 2026-12-03.** `work/scripts/structured_memory.py`: `eligible_lessons()`
> — fail-closed отбор перед ранжированием: просроченный TTL, замещённый
> (supersedes с более поздней валидной датой), outcomes без успехов или с
> negative/reverted, невалидная/наивная дата — урок не выдаётся, причина
> считается в report (`skipped`/`informational`: no_ttl/no_outcomes). Битый
> урок не роняет весь snapshot (skip с причиной `invalid`). Схема outcomes
> валидируется в `validate_lesson`. Отчёт фильтрации прокинут в
> `memory.json` (`filtered`). Тесты: 8 новых в `work/tests/test_structured_memory.py`
> (просроченный, superseded, superseding-сломан, outcome-гейты, fail-closed
> дата, схема outcomes, смешанный snapshot), work 91 тест зелёный.

Фильтры в `structured_memory.retrieve`:

- `status` — только `published` (сейчас это единственный фактический фильтр);
- TTL — `created_at` (ISO-8601 UTC) + `ttl_days`: просроченные уроки
  отбрасываются; если `ttl_days` не задан — урок бессрочный, но это фиксируется
  в отчёте выборки;
- `outcomes` — например, `successes >= 1` и отсутствие `negative`/`reverted`
  outcome; outcome без успехов урок не использует;
- `supersedes` — урок, замещённый более новым, не выдаётся (сравнение по `id`
  и `created_at`);
- невалидная дата/TTL → урок считается непригодным (fail-closed), а не
  «вечнозелёным».

**Критерий приёмки:** в `work/tests/test_structured_memory.py` есть тесты на
каждый фильтр (просроченный, superseded, outcome=negative, невалидная дата);
`retrieve` не может вернуть урок с истёкшим TTL.

### [x] P1.3 A/B-обвязка: baseline vs static playbook vs retrieved

> **Живой факт 2026-12-06/07: живой пакет A/B P1.3 проведён — первый в
> истории.** 6 прогонов `work / agent` на 3 парах held-out issue 18–23 в
> `harness-core` (пары: 18/19 truncate, 20/21 formatDuration, 22/23
> useDebouncedValue; тела внутри пары идентичны, маркер
> `<!-- ab-pair:pairN -->`), base SHA `fa49ca0`, dry-run
> (`HARNESS_DRY_RUN=true`, merge запрещён, `HARNESS_PAUSED=true`). Все 6
> прогонов success; publish dry-run создал PR sandbox#17–#22 без merge.
> Отчёт `core/scripts/ab_report.py`: baseline (3 прогона) avg wall
> 964.6 с, retrieved (3 прогона) avg wall 910.4 с, attempts 1.33/1.33,
> cost 0.0 (бесплатный ключ), retrieved получал 2 урока в промпт;
> baseline-промпты внутри пар побайтово идентичны. **Вердикт НЕ записан** —
> решение по `HARNESS_MEMORY_ENABLED` остаётся за оператором (P1.4), по
> совокупности метрик, не по одному прогону. Артефакты и отчёт — внешний
> архив `.harness-state/ab_live/` в workspace (вне git). Попутно закрыты
> живые баги пакета: scope токена агента (`work@87e2583`, CV107), publish
> мёртв с 42073fb из-за дублирующегося `env:` — startup_failure на каждом
> push (`core@b0a349b`, строгий `check_config.check_workflow_yaml`), сверка
> тел A/B-пар игнорирует run-сводку `<!-- harness-summary v1 -->` и dry-run
> publish снимает `harness:failed` (`core@90dae86`). Статус `[x]`:
> вердикт зафиксирован в P1.4.
>
> **2026-12-06:** инструментарий готов к живому пакету — `ab_report.py`
> умеет парную группировку (`--pairs`, fallback `pair<N>-*`, `by_pair`,
> `baseline_prompt_check`, strict-валидация `--pairs`/`--outcomes`;
> `core@a713705`, ревью-фиксы `core@3019e70`/`core@7a4b228`). Budget guard
> (P-H2.6) тоже готов (`core@8328fae`, variable `HARNESS_PROBE_BUDGET=50`
> заведена 2026-12-06). **Ожидает живой пакет ≥3 пар — единственное, что
> мешает закрытию P1.3.**
>
> **Инструмент готов 2026-12-03, дополнен 2026-12-04.** `core/scripts/ab_report.py`:
> каталог выгрузок артефактов → таблица и агрегаты по режимам (merge/revert
> rate, avg attempts/wall-time, cost, уроков в промпте/отбраковано),
> markdown+JSON; режим `playbook` распознаётся отдельно, `playbook+shadow`
> не считается экспериментом (prompt не менялся), `playbook_sha256`
> показывает, что правила не менялись между прогонами. Вторая половина —
> `work / agent` input `memory_mode=baseline|shadow|playbook|retrieved`
> (`work@4d3d011`): обычная очередь остаётся shadow, playbook явно выключает
> shadow, иначе эксперимент был бы фиктивным. Вердикт осознанно не
> автоматический — оператор решает по совокупности метрик. **Не выполнено:**
> живой прогон на ≥3 held-out задачах (3 режима × задачи — время и cost);
> данные shadow копятся с каждого прогона.

- Сбор: на каждый прогон складывать `memory.json` + `meta.json` (iteration,
  длительность, api_calls, стоимость) + факт публикации (`verified PR` /
  `revert` / число итераций / время / cost). `core/scripts/usage.py` уже
  агрегирует `api_calls`, токены и оценку стоимости — переиспользовать.
- Режимы: `baseline` (`ENABLED` выключен, prompt byte-identical),
  `static playbook` (фиксированный текст правил, отдельная секция),
  `retrieved` (`ENABLED=true`).
- Дизайн эксперимента: held-out набор задач (не на живых merge), одинаковые
  модели/chain, несколько повторов; решение — по совокупности метрик
  (verified PR rate, revert rate, iterations, wall-time, cost), а не по одному
  прогону.
- Отчёт: таблица режимов + вердикт, артефакт в `core` (или `work`),
  без секретов.

**Критерий приёмки:** скрипт отчёта строит таблицу режимов; прогон на ≥3
held-out задачах; вывод зафиксирован в этом плане (в т.ч. решение «включать
ли `ENABLED`»).

### [~] P1.4 Наполнить снапшот и включить (shadow → enabled)
> **Вердикт владельца 2026-12-07:** память и уроки **оставляем и только
> улучшаем**; идём строго по плану. По живому A/B (P1.3, 3 пары): retrieved
> быстрее baseline на ~6% (910.4 с vs 964.6 с), attempts 1.33/1.33, в
> промпт попадали оба урока, деградаций нет — но выборка маленькая и
> качество (merge/verify) в dry-run не измерялось. **Решение: retrieved по
> умолчанию НЕ включаем до ≥10 пар; memory-пайплайн (уроки, shadow-отчёты,
> retrieval) продолжает работать и развиваться; расширенный A/B — следующий
> шаг P1.4.** Включение `HARNESS_MEMORY_ENABLED` — отдельный шаг с rollback
> (выключение переменной).

> **Shadow включён 2026-12-03** (`work@99c80c3`): `HARNESS_MEMORY_SHADOW=true`
> на шаге Build prompt; snapshot опубликован (2 урока, version
> `2026-12-03.b55dd098`, PR harness-work #1). Smoke: prompt-секция пуста,
> отчёт пишется. **Не выполнено:** сбор shadow-отчётов на живых прогонах
> (копится с каждого нового запуска), A/B-сравнение и решение по
> `HARNESS_MEMORY_ENABLED=true` (включается отдельным шагом, rollback —
> выключение переменной). Анти-паттерн инцидента #10 (merge без post-deploy
> gate) — кандидат в уроки при следующей публикации.

- Первые уроки: успешный фикс #13 (Pages `dist` вместо Jekyll, base path,
  внешний `/api/chat`, Loading timeout) + анти-паттерн из инцидента #10
  (merge без post-deploy gate).
- Порядок: снапшот → `HARNESS_MEMORY_SHADOW=true` (пишем отчёт, prompt не
  меняем) → сбор и сравнение на held-out → только потом `HARNESS_MEMORY_ENABLED=true`.

> **Расширенный A/B — первые 2 новые пары (2026-12-08, chain v2):**
> pair4 clamp (#28 baseline/#29 retrieved): baseline 1614 с
> (attempts 2) vs retrieved 5417 с (attempts 4); pair5 slugify
> (#30 baseline/#31 retrieved): baseline 4130 с (attempts 2) vs
> retrieved 460 с (attempts 1). Все 4 прогона success, dry-run PR
> sandbox#25–#28 без merge. Это же — первые живые прогоны агента
> на chain v2 (CV116). Итого 5 пар из ≥10; prompt.txt в артефакт
> не входит — baseline-проверка n/a. Отчёт:
> `.harness-state/ab_live/extended_report.md`.

**Критерий приёмки:** shadow-отчёты собираются; baseline prompt побайтово не
изменён; решение по A/B принято и записано; `ENABLED` включается отдельным
шагом с rollback (выключение переменной).

---

---

## 3.2 Этап 1: переход к автономности (A0–A6) — добавлено 2026-12-03

Идея: харнес сам поддерживает свой конвейер. Решения владельца: кап —
**1 новое ишью в день на проект**; право `Administration: write` — дать на
шаге A5; лимитов на ключе нет — **харнес гоняем 24/7 без выходных**.

### Стержневая архитектура (с правками владельца)

- **Тестирующий юзер (A2, центр цикла)** — отдельный вызов нейросети, который
  оценивает результат **как пользователь**: скриншот живой страницы, поведение
  UI, что хорошо/что плохо, и предлагает доработки **в соответствие с
  изначальным ишью проекта**. Не детерминированный сканер, а LLM-ревьюер.
  Vision-модель уже в цепочке (`nvidia/nemotron-3.5-super-vl-120b-a12b`),
  скриншоты — через browser-инфраструктуру `external/verify`.
- **Итерации убираем.** Вместо счётчика `iteration N/7` — `harness:continue`
  (ветка) и **задачи в ишью** (саб-ишью). И то и другое создаёт автономно
  тестирующий юзер: по итогам своей оценки он заводит саб-ишью/новые таски.
  Механика continue-веток остаётся (это транспорт кода), уходит только
  нумерация и жёсткий лимит.
- **Жизненный цикл изначального ишью (уточнено владельцем).** Тестирующий
  юзер всегда оценивает проект от требований, и у требований два носителя:
  1. **Пока изначальное ишью открыто** — он смотрит от ишью: requirements
     ишью = критерии. Вердикт `continue`/`new_tasks` → задачи; ишью **не
     закрывается**, пока вердикт не станет `done` (хоть вечно).
  2. **После вердикта `done`** ишью закрывается, но требования не умирают:
     снимок требований переносится в **спецификацию проекта** (файл в
     target-репо, `SPEC.md`, обновляется доверенным шагом при вердикте done).
     Дальше тестирующий юзер смотрит на живой проект **от спецификации**:
     регрессия/деградация/расхождение со спецификацией → новое ишью. Это
     эксплуатационный надзор 24/7, а не доработка ишью.
  Итог: у тестирующего юзера никогда нет состояния «не на что смотреть».
- Бесперебойность уже есть: `core/dispatch` каждые 15 мин подхватывает
  queued/continue задачи сам.

### [x] A1. Качество плана + обязательные тесты на финише

> **Сделано 2026-12-03** (`core@663c7a4`, `work@25b2a92`):
> `normalize_state()` — план строкой/объектами/с markdown приводится к
> канону до показа, авто-поправки видны в issue («Замечания к формату
> state»); финальная state_only-итерация теперь гоняет полный verify-сьют
> **на PR head** (`checkout_ref`), красный финал = failure публикации.
> Промпт требует короткие проверяемые шаги. Тесты: core 126, work 91.

### [~] A2. Тестирующий юзер + отказ от итераций

> **Живой успех 2026-12-03** (run `47188721589`, sandbox против ишью #13):
> скриншоты desktop+mobile (Playwright) → vision-вызов nemotron-3.5-super-vl
> (3402 символа вердикта, finish_reason=stop) → вердикт `continue` с честным
> списком «работает хорошо / не подтверждено по скриншотам / не хватает
> относительно ишью» → задача №14 `[test-user] Проверить production HTML и
> base path` с лейблом `harness:backlog` (кап 1/прогон работает).
> **Дорожка фолбэков** отработана в бою: 404 (лишний префикс OpenCode у ID)
> и `finish_reason=length` (reasoning съел бюджет) найдены и починены —
> `moonshotai/kimi-k3.1-pro`, `minimaxai/minimax-m3.1-flash`,
> `mistralai/mistral-large-4-1t-a52b` как текстовые fallback'и с
> HTML-дайджестом; тест-инвариант соответствия model_chain.json.
> **Evidence (kimi)**: ревьюер получает «Доказательства из пайплайна»
> (verify/verify-live/merge из комментариев бота) — вживую вердикт сменился
> `continue` → **`done`**, SPEC-PR создан и смержен. **SPEC-надзор**: второй
> режим жизненного цикла (владелец подтвердил оба) — `requirements_source()`
> читает SPEC.md target-репо, когда он есть; ишью открыто → от ишью.
> Модуль живёт в **work** (`scripts/test_user.py`, workflow `work / test-user`).
> **Осталось:** отказ от счётчика итераций в FSM — счётчик уже запасной (30,
> override `HARNESS_MAX_CONTINUES_PER_ISSUE`). Замена на саб-ишью (A4)
> **закрыта 2026-12-07**: end-to-end тест `tests/test_subissues_flow.py`
> доказывает линковку детей, общий publish, `sync_parent_closure` и
> переоткрытие родителя новым ребёнком.

- Вердикт → действия: `done` (ишью закрывается, требования → `SPEC.md`
  проекта) / `continue` (пробелы текущего ишью: комментарий + задачи) /
  `new_tasks` (основное сделано, найдены доработки → задачи).
- Роли НЕ перепутаны: тестирующий юзер — доверенный процесс, только читает
  live/ишью и пишет комментарии/ишью; код не пишет, в прогоны не вмешивается.

**Критерий:** на живом sandbox тестирующий юзер оценивает страницу по
скриншоту и требованиям (ишью или SPEC); его задача уходит в очередь и
доезжает до зелёного PR без участия человека. Первая половина (ревью +
задача в backlog) — выполнено вживую; вторая (задача → зелёный PR) — A3/A4.

### [~] A3. Дневной цикл (24/7)

> **Живой успех 2026-12-03/04** (run `47200063045` = success): `core / daily`
> (cron 06:00 UTC + manual) — дайджест в дневник **#15** (очередь/активные/
> провалы/прогоны), dispatch test-user по живым проектам из
> `enumerate_projects()` (манифесты: founding_issue: 13 у sandbox), wake
> dispatch (фикс 403: core-токену нужен actions:write). test-user отработал
> дважды с evidence → вердикт **done** → SPEC PR #12 смержен (дубль #11
> закрыт — двойной dispatch из-за ручного повтора daily; в cron будет один).
> Cost-учёт: `work/scripts/cost_report.py` (minimax) + вписан в notify
> (стоимость видна в issue-комментарии прогона). **Продвижение backlog**:
> daily раз в день переводит старейшее `harness:backlog` в `harness:task`
> (кап 1/день; issues:labeled будит dispatch) — конвейер замкнут:
> тест-юзер находит → backlog → завтра в очереди → агент делает.
> **Найденный баг:** каждый `done`-вердикт создаёт НОВЫЙ SPEC PR — нужен
> guard «SPEC.md уже на main → не создавать» (в work/test_user.py, в очередь
> после delivery minimax).
>
> **Живой цикл 2026-12-04 (cron сработал сам, без человека):** run
> `47285064540` (schedule, 06:55 UTC — GitHub опоздал на ~55 мин, это норма
> для его планировщика) → daily продвинул #14 из backlog в task → dispatch
> подхватил → **агент поехал**. По дороге цикл вскрыл ТРИ бага, все найдены
> живым прогоном и починены:
> 1) **гвард автора** (`core@6c308db`): задачи, созданные нашими же ботами,
>    имеют `author_association=NONE` → dispatch отклонял их («автор не
>    доверен») → цикл упирался в свой же guard. Добавлены доверенные боты
>    харнеса (`TRUSTED_BOT_AUTHORS` + env `HARNESS_TRUSTED_BOTS`);
> 2) **SPEC PR падал с 422** (`work@cdbe111`): обновление уже существующего
>    SPEC.md требует blob `sha`; плюс каждый вердикт плодил новый PR.
>    Теперь: стабильная ветка `harness/spec-<исходное ишью>`, `sha` при
>    обновлении, «уже совпадает → не создаём PR», «есть открытый PR → не
>    создаём второй». Живой прогон `47288491254` = success;
> 3) **задачи не называли проект** (`work@7957910`, `core@e5257e8`): тест-юзер
>    создавал «[test-user] ...» → dispatch парсил alias «test-user» →
>    «Неизвестный target» → задача падала. Теперь `--target-alias` (alias
>    из `core/targets`), заголовок `[<alias>] ...` + лейбл `target:<alias>`.
>    После починки #14 переочередили — **агент стартовал** (run
>    `47289402248`, «agent sandbox issue-14»).
>
> **Осталось:** 3 дня наблюдения по критерию
> (дайджест/задачи/cost). Дневник пишется автоматически; формальная оценка
> наблюдения перенесена владельцем на после Harness²-нововведений
> (см. A6).
>
> **Интеграция test-user в дневник — сделана 2026-12-04**
> (`core@b0552db`, `work@0d8c698`): тест-юзер пишет в issue-дневник (#15)
> короткую сводку с маркером `<!-- test-user:verdict -->` (проект, вердикт,
> дата, расхождения, новые задачи, живой URL, ишью); дневной дайджест
> читает её по маркеру и печатает секцию «Тестирующий юзер».
> **Живое подтверждение:** `work / test-user` (run `47309226996`) → сводка в
> дневнике #15 (09:44:47Z); `core / daily` (run `47309918519`) → дайджест
> с секцией «Тестирующий юзер» (sandbox / done ✅ / 0 расхождений).
> Дедуп по «проект + дата» тоже проверен вживую: повторный запуск
> тест-юзера из дневного цикла (run `47309961727`) не добавил вторую
> сводку.
>
> **Авто-merge SPEC PR — сделано 2026-12-04** (`manage-settings@8820f59`,
> `work@98cb0cf`): SPEC.md — data-файл, и его merge больше не ждёт человека.
> Тест-юзер после вердикта `done` диспатчит доверенный workflow
> `manage / spec-merge` (Admin App, `Administration: write` → обход branch
> protection) и подтверждает результат по состоянию PR. **Жёсткий guard:**
> сливать можно только PR, меняющий ровно один файл из `--allowed-files`
> (по умолчанию `SPEC.md`) — код в такой PR не попадёт.
> **Живое подтверждение:** run `47300154784` → PR #13 (только `SPEC.md`) →
> `manage / spec-merge` (run `47300308099`) → `merged: true`,
> sha `9ca7575…`; в issue #13 комментарий «слит автоматически ✅»,
> SPEC.md обновился на `main` без участия человека. В дневном цикле
> (`core / daily`) тест-юзер теперь всегда вызывается с `merge_spec=true`.

> **Аудит жизненного цикла SPEC.md — 2026-12-08** (по живым данным GitHub;
> правки без коммита/пуша, ждут ревью владельца): код разошёлся с фактом в
> трёх местах.
> 1) **Ветка снимка не пересобиралась от base** (`work/scripts/test_user.py`):
>    повторный вердикт дописывал снимок поверх прежнего коммита ветки
>    `harness/spec-N`, поэтому PR упирался в конфликт с main — живой случай
>    harness-sandbox#15 (mergeable_state=dirty, снимок потерян, PR закрыт
>    оператором 2026-12-05). Теперь ветка сбрасывается на актуальный base
>    (force-update ref) перед записью файла, и PR снова одно-коммитный; отказ
>    force-update не роняет прогон (предупреждение в stderr).
> 2) **Комментарий о SPEC PR врал** (`render_spec_merge_note`): строка «Дальше
>    надзор живого проекта идёт от этого SPEC.md» печаталась при любом исходе,
>    включая «PR закрыт без merge» (живой комментарий 2026-12-05 в core#13 —
>    снимок в проект не попал, а надзор шёл от старого файла). Теперь итоговая
>    строка зависит от факта: слит / «уже совпадает» → надзор от SPEC.md;
>    иначе → «снимок в проекте пока не появился», плюс отдельная строка
>    «PR закрыт без merge».
> 3) **PR → задача в проектном отчёте** (`core/scripts/project_report.py`):
>    номер issue ловился только из `harness/spec-N`, поэтому все кодовые PR
>    показывались заголовком PR вместо задачи («без привязанной задачи» в
>    сводке) — опубликованный отчёт 2026-12-07: sandbox#10 — это задача #13,
>    sandbox#8 — #10, sandbox#7 — #9; дефект воспроизведён на живых данных
>    (HEAD vs фикс). Теперь распознаются и `harness/issue-N[-continue|-<run_id>]`.
> Плюс единая базовая ветка SPEC: `core / daily` передаёт `spec_branch` из
> манифеста проекта (`targets/*.yml`), а `work / test-user` читает SPEC.md и
> открывает PR именно в ней (раньше обе операции шли в `main` по умолчанию).
> Регрессии: `work/tests/test_test_user.py` (+7), `core/tests/test_project_report.py`
> (+3), `core/tests/test_daily.py` (+2), `core/tests/test_diary_workflow.py` (+1).
> Живая проверка — впереди (первый `work / test-user` с вердиктом `done`).

- `core / daily` (cron): health-снимок → тестирующий юзер по каждому живому
  проекту (A2) → finder-остатки (PARTIAL/LOST реестра, failed ledger) →
  задачи в очередь в рамках капа (1 ишью/день/проект) → dispatch.
- Cost учёт по каждому вызову в diary.

**Критерий:** 3 дня подряд daily создаёт/обновляет задачи, ни один живой
прогон не пострадал, cost виден.

### [x] A4. Саб-ишью (материализация задач)

> **Groundwork готов 2026-12-03** (`core@b9e8e97`, kimi): `scripts/subissues.py`
> — sub_issues API, `parent_is_finished`, `render_task_body` с проверяемым
> Done when, `sync_parent_closure` (родитель закрывается, когда все дети
> закрыты); 21 тест, без сети.
>
> **Интеграция сделана 2026-12-04:** клиентская часть — `work/scripts/test_user.py`
> линкует созданные задачи как саб-ишью родителя (`add_sub_issue`, числовой
> `id`, а не номер; отказ API не роняет ревью — `sub_issue_linked` в сводке);
> серверная — `core@1102a60`: после КАЖДОГО закрытия issue (merge-путь и
> state-only) вызывается `sync_parent_closure`, ошибка линковки не роняет
> publish. По пути kimi нашёл, что `common.GitHub` не умел
> `list_sub_issues`/`get_issue_state` — без них интеграция была бы мёртвым
> кодом в проде (добавлены).
>
> **Закрыто 2026-12-07:** поток доказан end-to-end на фейках
> (`core/tests/test_subissues_flow.py`): тест-юзер линкует задачи как
> саб-ишью → дети проходят общий publish → `sync_parent_closure` закрывает
> родителя только когда закрыты все дети → новый ребёнок переоткрывает
> родителя и снимает `harness:done`. Отдельного транспорта «авто-merge
> саб-ишью» не требуется: дети — обычные harness:task issue.
>
> **Осталось (было):** FSM-часть — родитель живёт, пока есть открытые саб-ишью
> (1 уровень глубины), и авто-merge саб-ишью в общем потоке publish.
>
> **FSM-часть сделана 2026-12-04:** `core/scripts/subissues.py` —
> `ensure_parent_alive()`: если у родителя есть открытые саб-ишью, а сам
> родитель закрыт (`harness:done`), он переоткрывается, а лейбл `done`
> снимается. Симметрично `sync_parent_closure()` при закрытии родителя
> снова ставит `harness:done`. Клиентская часть — `work/scripts/test_user.py`:
> после линковки новой задачи как саб-ишью родитель переоткрывается
> (`reopen_parent_for_child`, best-effort). Без этого дерево задач было
> противоречивым: открытый ребёнок под закрытым родителем.

- Publish: задачи из вердикта тестирующего юзера → GitHub sub-issues родителя
  (доверенный шаг); FSM: родитель живёт пока есть открытые саб-ишью;
  1 уровень глубины.

**Критерий:** задача на ≥3 шага создаёт 3 саб-ишью, каждая доходит до merge
независимо; родитель закрыт автоматически после последней.

### [x] A5. Создание репо под задачу

> **Живой финал 2026-12-05 — зелёный end-to-end.** `harness-lab` создан
> `manage / repo-new --mode create`, учредительная задача — `harness-core#16`
> (`target:lab`): агент (run `47512937843`) → publish recovery-ветки →
> PR `harness-lab#7` **смержен** (run `47517648681`, merge sha `5711c924af`),
> повторный publish `47555323710` закрыл #16 `harness:done`. Scaffolds
> `47555703476`/`47558603671`/`47559775658` доставили deploy workflow PR
> #8/#9/#10 (merged). Деплой run `47560578054` success; live URL
> `https://free-autonomy-harness.github.io/harness-lab/` отдаёт собранный
> `dist` (`/harness-lab/assets/index-*.js`); внешний `verify-live`
> run `47560905043` → `external/verify=success` на main `26dcbf0f1bae`.
> Найденные живые баги (все с регрессиями, см. CV92–CV97): bootstrap-issue
> в target-репо, пустой репо без main, профили в промпте агента, формат
> `--verify-json`, чат-наследие smoke, потеря кода в state-only финале,
> stale external/verify при retry, зависание deployment gate до первого
> scaffold, squash-merge не распознавался как «слито», legacy Pages source.
>
> **Окружение vs harness:** код в target-репо — только через PR харнеса
> (publish/scaffold); руками оператора — только разовое создание Pages-сайта
> и `build_type` (см. ниже), т.к. ни App, ни GITHUB_TOKEN не могут этого
> сами. App installation-токен: `POST /pages` = 403 всегда; сайт, созданный
> GITHUB_TOKEN (configure-pages enablement), для App недоступен (GET/PUT
> /pages = 403, живой run `47560168121`), а GITHUB_TOKEN не может
> `PUT /pages` (403, run `47558712228`). Поэтому порядок: оператор один раз
> создаёт сайт (PAT) → `manage / settings` держит `build_type=workflow`
> (для lab выставлен PAT'ом владельца после первого scaffold; sandbox —
> через manage run `47393500023`).

> **Живой смоук 2026-12-04 — зелёный** (`manage-settings@90e760c`, run
> `47283769069`): `manage / repo-new` с `mode=test` создал
> `free-autonomy-harness/harness-test-20261204-064519` (private), выставил
> лейблы, поставил переменную `HARNESS_TARGET`, создал issue #1 и удалил
> репо тем же токеном. Чеклист: created ✅ labels ✅ variable ✅ issue ✅
> deleted ✅. Это подтверждает право App `Administration: write` фактом.
>
> **Права App — один файл** (`manage-settings/bootstrap/app-manifest.yml`):
> `default_permissions` / `required_permissions` / `permission_usage`.
> Самотест `manage-settings/scripts/app_permissions.py` + workflow
> `manage / app-permissions` (cron 05:17 UTC + ручной): снимает факт и
> пишет отчёт в дневник `harness-core#15` (дедуп по хэшу) — владельца
> больше не нужно дёргать за каждым новым permission.
>
> **Блокер снят живьём 2026-12-04** (`manage-settings@5e782f0`, run
> `47293881980`): карта прав установки читается **через JWT App**
> (`GET /app/installations`, RS256 из `MANAGE_APP_PRIVATE_KEY`) — тот самый
> `GET /installation`, который даёт 404, больше не нужен. Отчёт:
> installation id `186829886`, org `free-autonomy-harness`, покрыто 7 репо,
> `administration: write`, `contents: write`, `issues: write`,
> `variables` — подтверждено пробой; **все права в порядке ✅**, отчёт
> опубликован в дневнике #15 (дедуп по `<!-- app-permissions:sha=… -->`).
> Если JWT недоступен — отчёт строится по практическим пробам, а неизвестное
> право не объявляется отсутствующим.
>
> **Грабли GitHub, на которые наступили (зафиксированы в README
> manage-settings):** переменные репо `/repos/{repo}/actions/variables`
> требуют репозиторного права **Variables**, а НЕ Actions («Actions
> variables» — org-level, другое право); `GET /installation` не существует
> для installation-токена (404) — карту прав читают через JWT
> (`GET /app/installations`) или практическими пробами; `GET /user/installations`
> требует PAT, авторизованный к App (иначе 403).>
> **Правило токенов:** в шагах `create-github-app-token` права НЕ
> перечисляются — токен берёт все права установки, поэтому новое выданное
> право подхватывается сразу, без правки yaml. Явный список `permission-*`
> сужал токен и ломал шаги (переменные/лейблы).
>
> **Режим `delete`** (`repo_bootstrap.py --mode delete`): чистка сирот
> `harness-test-*` (первый смоук упал до cleanup и оставил репо — его
> удалили этим режимом; заодно `manage / settings` больше не падает на
> 403 «Upgrade to GitHub Pro» при приватном репо).
>
> **Осталось:** реальный `mode=create` под задачу (нужны имя/alias от
> владельца) → манифест target через PR в core (human approve) → scaffold
> deploy-workflow → первое ишью `harness:task` → зелёный PR.
>
> **Живой `mode=create` 2026-12-04 — репо создано** (`harness-lab`,
> alias `lab`, public, run `47336792187`: settings/labels/variables зелёные).
> **Найдены два живых бага A5:**
> 1. bootstrap-issue создалось в target-репо (`harness-lab#1`), хотя очередь
>    читает только `harness-core` → задача была бы сиротой. Перенесено в
>    `harness-core#16` (`target:lab`, `harness:backlog`), `harness-lab#1`
>    закрыт с ссылкой; `repo_new.py` исправляется регрессионным тестом.
> 2. репозиторий создан **пустым**: ветки `main` нет → `manage / settings`
>    (run `47380568535`) получил protection 404 «Branch not found», Pages
>    403, а `work / agent` не сможет checkout. Нужен шаг `initial_commit`
>    в плане создания (один README через Contents API, идемпотентно,
>    только mode=create).
> Подготовлены `core/targets/lab.yml` (merged `core@1f868ad`) и блок
> `settings.yml` (merged `manage-settings@376d571`).
>
> **Прогресс 2026-12-04 (вечер):**
> - исправление размещения issue смержено (`core@4e17d04`,
>   `manage-settings@5701a5b`): `plan_repo_bootstrap(..., issue_repo=...)`,
>   шаг `first_issue` создаёт задачу в `<org>/harness-core` с
>   `target:<alias>`; регрессии: core 262, manage-settings 97 тестов;
> - пустой репо: доверенный bootstrap-коммит README
>   (`harness-lab@9945400c`, тот же контент, что задаст `initial_commit` в
>   repo-new — шаг в работе у сабагента);
> - protection применена (`harness/verify` + `external/verify`,
>   manage run `47391621543`); Pages-сайт создан (App не умеет create —
>   403 «Resource not accessible by integration», update умеет), build_type
>   `workflow` синхронизирован `manage / settings` (run `47393500023`);
> - задача #16 переведена `harness:backlog` → `harness:task` — **агент
>   поехал** (run `47394058130`, «agent lab issue-16», base `99540` —
>   README-коммит). Прогон **success**, но publish упал: `node-vite:unit-
>   coverage` — vitest без coverage-провайдера. Два живых бага, оба
>   закрыты регрессионными тестами:
>   1. **агент не знал требований профилей** — в промпт попадали только
>      явные проверки манифеста; `core/dispatch` теперь присылает
>      `{"checks", "profiles"}` (`core@97bfcf6`), `fetch_issue` рисует
>      подсказки node-vite (coverage-provider, playwright, lockfile;
>      `work@15fc62f`);
>   2. **run_chain требовал голый список** `--verify-json` — новый payload
>      валидно отбрасывался `ChainError` до старта модели
>      (`work@7b44888`, run `47405511207`).
>   Ретрай `47409196588`: агент **success**, publish дошёл до PR
>   `harness-lab#2`, core-проверки профиля прошли — но **external/verify**
>   (run `47420911533`) упал на третьем живом баге:
>   3. **smoke требовал чат-контролы** — `textarea/input/button` и непустой
>      `#root` были наследием sandbox-чата; минимальное Vite-приложение без
>      контролов падало по таймауту, хотя страница отрисована. Критерий
>      обобщён: любой воспринимаемый контент (текст/медиа/canvas/интерактив),
>      пустая страница и застрявший `Loading…` — по-прежнему ошибка
>      (`verify@fe8268d`; регрессии: реальный Chromium на фикстурах
>      text-only/canvas/blank/loading, 11 тестов verify).
>   PR #2 закрыт, ветка `harness/issue-16-continue` сохранена. Ретрай с
>   обоими фиксами: run `47512937843` (in_progress).
>
> **Прогресс 2026-12-05:** retry publish вскрыл ещё три живых бага
> state-only финала, все закрыты регрессиями:
>   4. **publish закрывал issue без PR**, хотя код лежал на накопленной
>      continue-ветке (guard «закрытие без PR запрещено», run `47516332776`);
>      теперь state-only финал сам открывает PR из
>      `harness/issue-N-continue` и проходит обычный external/verify+merge
>      (CV93, `core@2ecd3dd`);
>   5. **финальный state-only с открытым PR уходил в следующую итерацию**
>      вместо merge (transition-блок стоял вне `if finished`) — исправлено
>      там же;
>   6. **retry того же SHA верил stale external/verify**: run `47517056587`
>      увидел старый failure и упал мгновенно, run `47517308146` увидел
>      старый success и попал на pending branch protection. Теперь перед
>      dispatch ставится `external/verify=pending`, а `wait_for_checks`
>      игнорирует статусы старше него (CV94, `core@3ca20b0`).
>   PR #7 смержен (merge sha `5711c924af`), publish `47555323710` закрыл
>   #16 `harness:done`.
>
> **Финал 2026-12-05:** scaffold run `47555703476`/`47559775658` → PR
> `harness-lab#8`/`#10` merged; деплой run `47560578054` success; live URL
> отдаёт `dist`; `verify-live` run `47560905043` = success. **A5 закрыт.**
> разовый шаг оператора — создание Pages-сайта/выставление `build_type`
> (PAT), дальше `manage / settings` держит его сам; подробности в шапке A5.

- `core / repo-new` (доверенный): создать репо (App, Administration: write —
  владелец согласился) → manage-settings (protection, Pages, лейблы) →
  секреты → манифест target через PR в core (human approve) → scaffold
  deploy-workflow → первое ишью `harness:task`.

**Критерий:** живое создание: репо появился, protection/Pages применены,
манифест смержен, первый прогон дошёл до зелёного PR.

### [~] A6. Аудит автономии

> **Решение владельца 2026-12-04:** формальный 7-дневный аудит перенесён
> **после внедрения Harness²-нововведений**
> (`HARNESS2_RECURSION_PLAN.md`). Дневник #15 не останавливаем —
> daily продолжает писать дайджесты/вердикты/cost автоматически, поэтому
> к моменту аудита будут накоплены записи и «до», и «после» нововведений.
> Критерий (0 незапланированных kernel-пушей, 0 выходов за капы) ещё
> не оценивался.
>
> **Анти-откладывание (2026-12-07, по разбору роли владельца):** «A6 после
> Harness²» рискует зациклиться (Harness² ждёт живой мета-PR, тот — секреты
> оператора). Правило: если к **2026-12-21** живая проверка Harness² не
> началась, A6 стартует **параллельно** по накопленным записям дневника,
> без ожидания Harness².

- Ежедневная запись в diary: что создано/замержено/зафейлено, cost; 7 дней
  наблюдения → отчёт сюда. Kill switch и капы — в первую очередь.

**Критерий:** 7 дней: 0 незапланированных kernel-пушей, 0 выходов за капы.

---

## 4. P2 — надёжность

### [x] P2.1 Per-issue `HARNESS_FAILURES`

> **Сделано 2026-12-04** (`core/scripts/failures.py`): счётчик ошибок живёт
> **в state-комментарии самой issue** (поле `failures`), а глобальная
> `HARNESS_FAILURES` осталась агрегатом («сколько всего ошибок с последнего
> resume») — только для health.
>
> - ошибка публикации → `failures` этой issue +1; счётчик соседней issue не
>   двигается (это и был дефект глобального счётчика);
> - `failures >= 2` → `harness:blocked` **на этой issue** (она уходит из
>   очереди; остальные задачи продолжают работать). Глобальная пауза на двух
>   ошибках одной issue **больше не включается** — это и требовалось: ошибка
>   issue A не должна блокировать issue B;
> - `failures >= 3` в одной issue → глобальная `HARNESS_PAUSED=true`
>   (страховка: третья ошибка в одной и той же задаче похожа на системную
>   поломку, а не на ошибку задачи);
> - успех публикации → `failures` этой issue = 0; `core / resume` обнуляет
>   счётчики разблокированных issue;
> - `core / health` показывает `failures=` по каждой активной/continue/failed/
>   blocked issue.
>
> Тесты: `core/tests/test_per_issue_failures.py` (падение A не меняет
> счётчик B; две ошибки в A → blocked только у A; глобальная пауза не
> включается на двух ошибках). Всего core: 212 тестов, зелёные.

**Было (для истории):** счётчик — **глобальная** repo variable `harness-core`
(`core/publish/run.py:65,148-158`; сброс — `run.py:289,603,653,785`;
`core/scripts/resume.py:40`; чтение — `core/scripts/health.py:67`).
Ошибка одной issue влияла на все: одна ошибка в issue A добавляла к общему
счётчику и могла заблокировать issue B.

- Хранить счётчик в per-issue состоянии (поле `failures` в state-комментарии
  `<!-- harness-state v1 -->`; читать/писать там), глобальную переменную
  оставить только как агрегат для `health`.
- Семантика «две ошибки подряд → blocked + pause» сохраняется, но теперь
  относится к конкретной issue.

**Критерий приёмки:** тест — падение issue A не меняет счётчик issue B; две
ошибки в одной issue → `harness:blocked` + pause только для неё.

### [x] P2.2 Per-issue запуск `work/agent` вместо глобальной concurrency по target

> **Сделано 2026-12-04** (`work@609ed0b`, `core@d8ccc94`): группы
> `work-agent-<target>-<issue>` и `core-publish-<target>-<issue>`; разные
> issue одного target стартуют одновременно, повтор той же issue —
> последователен. config ok, тесты зелёные. Замечание: org-лимит параллелизма
> средствами GitHub concurrency не выражается — ограничения держим капами
> daily (1 task/день/проект) и preflight; при потребности добавить семафор
> на переменных.

Сейчас группы конкурентности по target: `work-agent-${{ inputs.target }}`
(`work/.github/workflows/agent.yml`), `core-publish-${{ inputs.target }}`
(`core/.github/workflows/publish.yml`) с `cancel-in-progress: false` → задачи
разных issue одного target стоят в очереди друг к другу.

- Сделать группы per issue: `work-agent-${{ inputs.target }}-${{ inputs.issue }}`
  и `core-publish-${{ inputs.target }}-${{ inputs.issue }}`; общий предел
  параллелизма оставить настраиваемым (например 2 одновременно на org).

**Критерий приёмки:** две разные issue одного target стартуют одновременно;
две итерации одной issue — никогда.

### [x] P2.3 Автоматический cost/usage отчёт в пайплайне

> **Сделано 2026-12-04** (`work@6a19950`, `work@899feb4`, `core@30a0774`).
> Cost/usage-отчёт по `usage*.json` из артефакта агента:
>
> - `work/scripts/cost_report.py` — агрегаты calls/токены/cost по маршрутам;
>   неизвестная цена (`cost_status=unknown`) показывается как «неизвестно»,
>   а не как 0 (иначе отчёт врал бы);
> - `work/scripts/notify.py` — клеит блок «Стоимость прогона» в
>   state-комментарий issue при завершении агента;
> - `core/scripts/common.py` (`upsert_state`) — **сохраняет «хвост»**
>   state-комментария. Без этого следующий writer (publish → state)
>   перезаписывал тело целиком и стоимость прогона исчезала из issue —
>   это был найденный живой баг;
> - `work/scripts/attach_cost.py` + `work / cost-report` — ops-инструмент:
>   пересчитать стоимость конкретного прогона (агент был killed и notify
>   не отработал; цены уточнились; ежедневный учёт A6).
>
> **Живое подтверждение (полная цепочка, 2026-12-04):** `work / cost-report`
> (run `47313395830`, success) по прогону `47289402248` приклеил отчёт в
> issue #14 — 21 call, 488430 input / 8706 output токенов, cost «неизвестно»
> (числа сошлись с `usage-kimi-k31-pro-nvidia.json` в артефакте). Затем
> следующий writer `core / state` (10:13:42Z) перезаписал state JSON — и
> cost-хвост **выжил** с теми же числами. Ранее он исчезал.
> **Живой баг по пути:** в `work / cost-report` шаг App-токена получил
> `repositories: owner/name` и упал с «Token is not set» (run `47311980202`)
> → исправлено резолвом имени репо, закрыто регрессионным тестом
> `work/tests/test_cost_report_workflow.py`.

### [x] P2.4 Живая проверка: `external/verify` ставится на revert PR

> **Сделано 2026-12-04** (живой прогон, разрешённый планом способ
> «принудительно: revert PR + ручной verify-ref»). Прогнан **настоящий**
> код harness `core/publish/revert.py` против живого GitHub:
>
> 1. canary-фикстура — коммит `3ad13a8f` (`docs/canary-*.md`) в `main`
>    sandbox (тестовая фикстура, не «правка руками»);
> 2. `revert_merge()`: revert-коммит `b6edc924` → ветка `harness/revert-*`
>    → PR **#14** («Revert harness merge 3ad13a8fe348») →
>    repository_dispatch `verify-ref` в `harness-verify`;
> 3. **до merge** на revert-коммите стояли статусы:
>    - `harness/verify`: **success** («revert to last known good»);
>    - `external/verify`: **success** («external verify passed») —
>      внешний прогон `harness-verify` run `47321590439` (success);
> 4. после зелёных статусов revert PR смержен (`fa49ca0f`), canary-файл
>    удалён из `main` → состояние репозитория вернулось к исходному
>    (net-zero).
>
> Значит путь отката рабочий: при падении post-deploy gate харнес сам
> откатывает merge отдельным PR и **не мержит его, пока внешняя проверка
> не зелёная**.

### [x] P2.5 Автоматическая проверка пунктов «Done when»

> **Код готов 2026-12-04** (kimi + доработка основной сессии):
> `core/scripts/done_when_coverage.py` — сопоставление чек-листа issue с
> фактически выполненными проверками:
>
> - `parse_done_when()` — пункты секции «Done when»: буллеты («- [ ]», «- »),
>   нумерованный список, **свободный текст** (форма issue-шаблона harness);
>   если секция «Done when» пуста — берётся альтернативная («Критерий
>   готовности», «Acceptance criteria»);
> - `match_check()` / `check_covers()` — вид проверки по тексту критерия
>   (typecheck, unit, build, browser-smoke, coverage, lint, deploy); явная
>   команда («npm run build») приоритетнее слов; нераспознанный критерий
>   считается **непокрытым**, а не «покрытым чем-то случайным»;
> - `build_coverage()` — covered/uncovered/partial (критерий про production,
>   но без deploy/live-проверки → «частично»);
> - `render_coverage()` — таблица «пункт → вид → чем покрыто → статус» +
>   явный блок «## Непокрыто (требует ручной отметки)»;
> - `coverage_comment_body()` + врезка в `core/publish/run.py`: блок
>   «## Покрытие Done when» добавляется в уже существующий комментарий
>   публикации (без новых сетевых вызовов, fail-soft).
>
> **Попутно исправлен источник критериев:** `Done when` в задачах тест-юзера
> содержал служебные строки («Приоритет», «Источник») — они вынесены в
> секцию «## Мета», а в «Done when» остался ровно один содержательный
> критерий (`work/scripts/test_user.py`, `core/scripts/subissues.py`).
> **Проверено на живых ишью:** issue #13 → 2 критерия, оба покрыты
> browser-smoke; issue #14 (форма до починки) — видны и «непокрытые».
> Тесты: 24 в `core/tests/test_done_when_coverage.py` (core всего 251).
> **Закрыто 2026-12-06:** первая живая публикация с таблицей покрытия
> подтверждена — PR `harness-lab#5`/`#6` (оба пункта покрыты; баг с
> `--exclude-dir=coverage` закрыт, CV96); no-PR финал с evidence тоже
> вживую (CV89: core#16, run `47555323710`, комментарий `7443373453`).
>
> **Закрытие без PR получило evidence** (код+тесты 2026-12-04, 5 тестов,
> core 262 OK): живой разбор артефакта `core#14` показал, что агент реально
> выполнял проверки вне manifest verify, но финальный комментарий это не
> показывал. Теперь ветка state_only/no-PR добавляет два блока:
> `## Что проверил агент` (transcript последнего route-attempt,
> `route-*-answer.md`, summary из harness-state; redact + обрезка 4000,
> честная заметка, если отчёта нет) и информационный `## Покрытие Done when`
> по фактически пройденным checks. Эвристика coverage — **не gate**:
> блокирующее needs-approval отвергнуто как ложный негатив.

### [x] P2.6 Финальный человеческий блок при закрытии по PR

> **Живой факт 2026-12-07:** реальная задача **core#24** (favicon+meta для
> sandbox) прошла полный цикл dispatch → agent (3 итерации, маршрут
> mistral) → notify → publish `47845776025` → merge PR **sandbox#23**
> (`cd0725a0556c`) → external verify → deploy+live browser verify (run
> `47846319565`). Финальный комментарий содержит блок «Сделано / Проверено
> / Осталось»: PR+merge sha, маршрут, verify-чеки, внешняя проверка,
> deploy-статус и непокрытый Done when пункт. Косметика: «Файлы: —»
> (список файлов не попал в блок) и покрытие «uncovered» для пункта,
> проверенного агентом вручную — кандидаты на улучшение P2.6, не блокеры.

> **Добавлено 2026-12-06 по живому разбору core#17.** Сейчас `record_success`
> (`core/publish/run.py`) при merge постит только техническую шапку
> «## Harness: готово»: PR, маршрут, файлы, verify-чеки. Понять «что реально
> сделано / что проверено / что осталось» из issue нельзя — контекст уходит
> в архив вместе с закрытием. Для закрытия **без PR** такой блок уже есть
> (CV89: «Что проверил агент» + «Покрытие Done when»), для merge-пути — нет.

- В финальный комментарий merge-пути добавить три человеческих раздела:
  - **Сделано** — заголовок issue (что просили) + список изменённых файлов +
    ссылка на merge-коммит/PR;
  - **Проверено** — verify-чеки, `external/verify`, post-deploy gate и
    live-URL (если были); чего не было — честно «—»;
  - **Осталось** — непокрытые пункты Done when из coverage-эвристики
    (P2.5) либо «—», если покрыто всё.
- Блок вспомогательный: любая ошибка его сборки логируется и **не** мешает
  закрытию issue (как `done_when_block`).
- Секреты — через существующий `redact_secrets`; новых сетевых вызовов не
  добавлять (данные уже есть в `record_success`/coverage).
- Тесты: `core/tests/test_publish*` — блок есть при merge, нет при сбое
  сборки, redact секретов, «—» для пустых значений; регрессия на то, что
  техническая шапка сохранилась.

**Критерий приёмки:** живой merge-прогон, в закрытом issue виден блок
«Сделано / Проверено / Осталось» со ссылками; suite core зелёный.

### [x] P2.7 Дневник: секция «Итоги дня» + статус живых проектов

> **Добавлено 2026-12-06 по живому разбору core#17.** Дайджест в #15 —
> сырые списки (очередь/активные/провалы/runs), без ответа «что сегодня
> реально случилось» и без сводки по проектам. Оператор видит открытые
> issue, но не видит закрытые с результатом и не видит, жив ли сайт.

- `core/scripts/daily.py` → `collect_digest` добавляет два факта:
  - `outcomes` — issue, закрытые за последние сутки (или с прошлого
    дайджеста), с метками `harness:done` / `harness:failed`, по одной
    строке «что сделано / что упало» + ссылка;
  - `projects` — по каждому target из `core/targets/*.yml`: alias, live-URL,
    последний deploy/verify/build-статус (из последних runs и/или
    `verify-live`), без новых секретов.
- `render_digest` добавляет секции «## Итоги дня» и «## Живые проекты»
  (таблица: проект, live, последний прогон, статус).
- Пустые данные → «—», отсутствие target-манифеста не ломает дайджест;
  ошибка GitHub API по одному проекту не роняет весь дайджест (fail-soft).
- Тесты: `core/tests/test_daily.py` — рендер с outcomes/projects, пустые
  секции, fail-soft, регрессия на существующие секции.

> **Живой факт 2026-12-06:** dispatch `core / daily` run `47693119304` →
> комментарий в #15 содержит «Итоги дня» (core#16, done) и «Живые проекты»
> (lab + sandbox, live URL, последний deploy-conclusion). Тот же прогон
> вскрыл дефект: у старого финала без P2.6 сутью считалась строка «PR: #12» —
> теперь технические строки (`PR:`, `Маршрут:`, `Файлы:`, `Verify:`, `Run:`,
> `State:`, `Guard:`) пропускаются, и показывается заголовок issue
> (регрессия в `test_daily.py`). Итог трёх живых итераций: run `47693797662` — «Итоги дня» показывает название задачи core#16, сводка зависит от статуса (done — только P2.6, failed — только текст ошибки).

**Критерий приёмки:** живой `core / daily` (cron или dispatch) публикует в
#15 «Итоги дня» и «Живые проекты» с реальными данными; suite core зелёный.

### [x] P2.8 README: «Как читать статус» харнеса

> **Добавлено 2026-12-06 по живому разбору core#17.** Метки и статусы
> (`harness:done/failed/blocked/continue`, прогресс `harness-progress v1`,
> дневник #15, SPEC.md) описаны в разных документах; человеку, который
> открывает issue, непонятно, где смотреть итог.

- В корневом README (симлинк на `core/docs/plan/WORKSPACE.md` либо сам
  workspace-документ — решить по факту) добавить короткий раздел
  «Как читать статус»: 2–3 строки на каждую метку + куда смотреть итог
  (прогресс-комментарий, финальный блок P2.6, дневник #15, SPEC.md).
- Без дублирования планов: только таблица «метка/артефакт → что значит →
  где смотреть».
- Проверка: ссылки резолвятся, текст совпадает с фактическими метками в
  `core` (регрессия не нужна, это документация).

**Критерий приёмки:** раздел есть в README/WORKSPACE.md, ссылки живые,
описание совпадает с поведением кода и планом.

---

## 5. P3 — позже

- [ ] **P3.1** Coding subagent с отдельным worktree/overlay и patch artifact
  (сейчас только read-only explore/review).
- [ ] **P3.2** Embeddings / ACE / DSPy для memory — **только** после
  доказанной пользы простого BM25-варианта (критерий: A/B даёт выигрыш по
  verified-PR/iterations на held-out). Seshat/MetaEvo не внедрять: нет кода,
  весов и воспроизводимой конфигурации.
- [ ] **P3.4** (гипотеза, решение владельца) Harness² (`google-research/harness2`,
  arXiv:2610.14224) как **офлайн-лаборатория** для оценки правок харнеса
  (benchmarks JobBench/LAB/WorkBuddy вместо/дополнение к held-out A/B) —
  **не миграция** (это research-фреймворк, не ops-контур: нет issue→PR→verify→
  merge→deploy, нет guard/publish/Pages; judge по умолчанию Vertex AI,
  Vertex-логин обязателен либо нужен свой OpenAI-совместимый judge, напр.
  через NIM `HARNESS2_JUDGE_BASE_URL`). Изучено 2026-12-06: рабочий вариант —
  дешёвый sanity-чек `harness2-demo --k 2` (без ключей), затем оценка стоимости
  запуска JobBench-подмножества до любых выводов. Заменит только «судью»
  A/B-патча, не наш контур.
- [x] **P3.3** Перенос разработки владельца на GitHub как новый target харнеса:
  новый репо со всеми правами (Pages-сайт, branch protection, доступ Admin
  App) создаётся проверенным bootstrap (`core/scripts/repo_new.py` +
  `manage-settings/scripts/repo_bootstrap.py` — живой цикл A5 на `harness-lab`,
  core#16 → PR #7 → scaffold #8–#10 → live URL + verify-live `47560905043`).
  **Идея владельца 2026-12-06; порядок — после внедрения Harness² (P-H2.x) и
  аудита A6.** Ограничение «сейчас»: harness меняет любой target (включая
  core) только через issue → PR → checks → merge, прямой записи в main нет;
  для части путей есть обязательный approve (requires_approval).

> **Конкретный экземпляр P3.3 — fain, запущен по решению владельца
> 2026-12-07 («можно попробовать»):** проект `lqsaf/fain` перенесён в
> `free-autonomy-harness/harness-fain` (создан `manage / repo-new` run
> `47834093483`, импорт кода коммитом `5af2c46`; манифест
> `core/targets/fain.yml`). Учредительное ишью **core#25**: статическая
> лента вместо Cloudflare Worker (без VPN), `data/news.json` в репо,
> скрипт `scripts/update_news.mjs` для часового workflow (сам
> cron-workflow добавляет оператор после первого merge — guard), починка
> настроек, bootstrap под Pages.
>
> **Живой результат 2026-12-07 (полный цикл):** `work / agent` run
> `47855353663` (success, 2 итерации, сабагенты explore+review) → publish
> `47895214928` (success после добавления `allow-deps` — guard корректно
> остановил первый заход) → PR `harness-fain#1` merge `f19dcb4502`
> (10 файлов, +848/−49) → Pages build+deploy (run 18:50:31, `status=built`,
> source main `/`) → **живой сайт
> https://free-autonomy-harness.github.io/harness-fain/** отвечает 200,
> `data/news.json` отдаёт валидный сид, `js/main.js` читает `./data/news.json`,
> ссылок на `workers.dev` нет (проверено curl). Guard-лейбл
> `allow-deps` — штатное поведение (package.json/lock), не дефект модели.
>
> **Правило владельца 2026-12-07:** в target-репо (`sandbox`, `lab`, `fain`)
> ничего не писать напрямую. Часовой `news-update.yml` был добавлен туда
> оператором после merge и в тот же день **удалён** (коммит `8fe14a44c6`) как
> нарушение: работа с target — только issue → агент → PR. Значит, автообновление
> ленты — отдельная задача через issue/PR (например, workflow в `core`,
> обновляющий `data/news.json` PR-ом), а не файл в target.

> **Нововведения Harness² (рекурсия улучшения харнеса)** — не часть P3:
> у них отдельный план [`HARNESS2_RECURSION_PLAN.md`](HARNESS2_RECURSION_PLAN.md)
> (P-H2.1–P-H2.6) и свой порядок: после завершения текущего плана, до
> формального аудита A6.

---

## 5.1 P4 — модульность: «ядро — монолит, периферия — листья»

Проблема владельца (2026-12-07): репо четыре, но `core` и `work` перегружены;
впереди интеграции с внешними сервисами (Telegram и др.) — «всё в одной куче
неудобно и непрактично, работа замедлилась».

**Решение владельца 2026-12-07 — вариант «ядро-монолит, листья отдельно»:**

- Топология ядра (`core`, `work`, `verify`, `manage-settings`) **заморожена**
  до закрытия живой проверки Harness² (P-H2.x) и аудита A6: мета-редактор
  (P-H2.2) правит core по компонентной карте (P-H2.5), переезд файлов сейчас
  сломал бы карту и отложил живую проверку.
- Новые возможности по умолчанию — **листья**: контент/состояние в отдельном
  репо, доверенный генератор в core (паттерн `lessons.yml` → `harness-work`).
- Интеграции с внешними сервисами — отдельный репо `harness-integrations`,
  запуск через `repository_dispatch` из `work / notify` и `core / daily`;
  падение интеграции не влияет на цикл dispatch → agent → publish.

### [x] P4.1 Хроника: отдельный репо по месяцам + сайт

> Владелец 2026-12-07: «отдельный репо, по месяцам складывать за каждый день,
> что сделал харнес, потом обернуть в удобный сайт» — решает раздробленность
> (в issue/SPEC всё удобно не пихнешь, на сайте легче).
>
> > **Закрыто вживую 2026-12-08:** репо `harness-chronicle` создано, PR #1
> (`chronicle: обновление хроники`) смержен, Pages живёт по адресу
> https://free-autonomy-harness.github.io/harness-chronicle/; в дереве main —
> `2026-12/2026-12-08.md` и `index.html`. Нижеприведённое состояние «код готов,
> живой проверки ещё нет» оставлено как исторический снимок, не переписывается.
>
> **Состояние на 2026-12-08 (до живого прогона):** код готов, живой проверки ещё нет —
> `core/scripts/chronicle.py` (`day`/`site`/`sync`),
> `core/.github/workflows/chronicle.yml` (`core / chronicle`: dispatch + cron
> после `daily`), регрессии `core/tests/test_chronicle.py` (41) и
> `core/tests/test_chronicle_workflow.py` (8) — core 487 теста зелёные,
> `check_config` зелёный. Статус `[~]`, а не `[x]`: файл дня, PR в
> `harness-chronicle` и сайт на Pages ещё не получены живьём.

- Репо `harness-chronicle` создаёт оператор (`manage / repo-new`), Pages
  включается scaffold'ом; правило CV115 действует: в репо никто не пишет
  руками — только доверенный sync PR-ом из core.
- Структура: `YYYY-MM/YYYY-MM-DD.md` (по месяцам, идемпотентно), сайт —
  статический index с навигацией по месяцам/дням, без внешних зависимостей.
- Контент дня: закрытые задачи с блоком «Сделано/Проверено/Осталось»,
  вердикты тест-юзера, живые прогоны (run id, PR, merge sha), найденные баги;
  секреты — только через `redact_secret_values` из `core/scripts/common.py`.
- Реализация: файл дня перезаписывается целиком (повторный прогон обновляет,
  а не дублирует) и детерминирован (без «времени сборки»); факты лежат в
  конце файла машинным JSON-блоком `<!-- chronicle-day v1 -->` — сайт строится
  из фактов, а не из парсинга markdown; `sync` идёт через Git Data API
  (blob→tree→commit→ref→PR), merge не выполняет, публикует только
  управляемые пути (`YYYY-MM/*.md`, `index.html`) и отказывается публиковать
  контент с остаточным секретом (fail-closed).
- **История не стирается**: `sync` аддитивен — управляемый файл, который уже
  есть в репозитории, но отсутствует локально, сохраняется; удаление — только
  явным `--prune`. Перед сборкой workflow восстанавливает уже опубликованное
  дерево (`Restore published chronicle tree`), иначе в `index.html` попал бы
  только один день.

**Критерий приёмки:** живой прогон создал файл дня в `harness-chronicle`
через PR; повторный прогон обновляет, а не дублирует; сайт открывается с
Pages; регрессия на redact секретов зелёная.

**От оператора (вне кода):** создать `harness-chronicle`, установить на него
App (`contents: write`, `pull_requests: write`), включить Pages и залить
`index.html` (или scaffold Pages-workflow) — после этого `core / chronicle`
(manual dispatch) закрывает критерий приёмки.

> 2026-12-08 (CV121): шаг «создать репо» больше не ручной — `manage / repo-new`
> с `--template leaf` (инпут `template=leaf`) создаёт служебный лист: public-репо
> с `auto_init` (default-ветка с README) + Pages «Deploy from a branch»
> (`main`, `/`). Лист — не target: без первого issue в `harness-core`, без
> target-лейблов/variables и без манифеста `core/targets/<alias>.yml`; контент
> публикуется только доверенными PR из core. Живой прогон листа ещё не
> выполнялся (CV121 = PARTIAL).

### [ ] P4.2 harness-integrations — коннекторы внешних сервисов

- Репо-лист: по коннектору на директорию (первый — Telegram-уведомления:
  publish/daily шлют `repository_dispatch`, коннектор доставляет в чат).
- Контракт: событие → доставка; коннектор может падать, не задевая цикл
  (retry + отчёт в дневник), ядро не ждёт и не падает.
- Секреты чатов — secrets нового репо; в core/work добавляется только точка
  dispatch. Создание репо — после живой проверки Harness² (заморозка топологии).
- Репо-лист создаётся тем же доверенным процессом, что и хроника:
  `manage / repo-new` с `template=leaf` (public + Pages «Deploy from a branch»,
  без issue/лейблов/манифеста target'а) — CV121.

**Критерий приёмки:** живой dispatch от publish/daily доставлен в Telegram;
отключение/поломка интеграции не влияет на прогон задачи.

### [~] P4.4 Homepage = Pages URL в описании репозитория (если это сайт)

> Владелец 2026-12-08: «добавить в описание репо ссылку на GitHub Pages,
> если это сайт». Реализация: при создании репо (target/leaf) поле
> `homepage` = `https://<org>.github.io/<repo>/`; то же применяется к
> существующим сайтам. Сделано вживую для `harness-sandbox`,
> `harness-lab`, `harness-fain`, `harness-chronicle` (PATCH homepage 200).
> Осталось: в коде создания (`repo_new.py` + `manage-settings/apply.py`).

**Критерий приёмки:** новый target/leaf репо получает homepage автоматически;
`GET /repos/...` отдаёт homepage = Pages URL (живой факт — четыре репо выше).

### [ ] P4.5 Разделение профилей verify: site vs app (как уроки)

> Владелец 2026-12-08: «давно пора разделить логику на сайт/приложение,
> чтобы тесты разные были». Сейчас `verify` автоматически определяет профиль
> `node-vite` (npm ci, typecheck, unit tests, production build, Playwright
> smoke). Нужны разные наборы проверок по типу проекта: статический сайт
> (структура, Pages-рендер, ссылки, smoke) против приложения (юнит-тесты
> логики, типы, build, e2e) — по аналогии с namespace уроков
> (`target`+`task_type`).

- Манифест `core/targets/<alias>.yml`: поле `profile: static-site|node-app`
  (auto-detect по умолчанию сохранить).
- `verify` выбирает набор проверок по профилю: статический сайт — без
  обязательного `npm ci` (если нет package.json), проверки структуры и
  рендера; приложение — полный node-vite набор.
- Регрессии на выбор профиля и fail-closed при неизвестном.

**Критерий приёмки:** `static-site` профиль проходит на `harness-fain`
(статический сайт без node-зависимостей), `node-app` — на sandbox/lab;
неизвестный профиль = fail-closed.

### [ ] P4.3 Сведение касаний владельца к минимуму (inventory)

> Разбор 2026-12-07 («владелец в проекте — заказчик, арбитр и последний
> ручной этап»): автоматизация упирается в одного человека — харнес сам
> создаёт репо, деплоит, проверяет права, но финальные щелчки в UI GitHub
> всё равно за владельцем. Часть находок пришла от владельца, а не от
> тестов (нулевые токены в cost-отчёте, «создано 6, закрыто 9, а в списке
> 5») — автотесты такие расхождения отчётности не ловили. Цель: роль
> владельца = решения (AGENTS.md/планы) + заранее перечисленные
> API-невозможные действия; ни одного «дёрнуть владельца» в регулярном
> цикле daily → dispatch → publish → verify.

- Инвентаризация **всех** ручных шагов владельца по планам и докам
  (выдача прав App в UI, PAT, secrets/переменные оператора
  `REVIEWER_APP_ID`/`HARNESS_OPERATOR`, approve на protected-пути) — единый
  чек-лист в `core/docs/operator-runbook.md` «что остаётся руками».
- Каждый пункт размечен: **API-невозможно** (навсегда руками, с инструкцией
  «что нажать») / **автоматизируемо** (путь автоматизации, пункт в очередь)
  / **сделано**.
- «Решение владельца …» в планах — исторический провенанс, не
  переписывается; впредь операционный цикл не должен требовать владельца
  нигде, кроме чек-листа.
- Правило-следствие (внесено в `AGENTS.md`): вопрос владельца о
  расхождении данных — баг отчётности, закрывается регрессионным тестом
  согласованности (счётчики дайджеста == спискам, токены ≠ 0 при наличии
  usage и т.п.), а не только точечным фиксом.

**Критерий приёмки:** чек-лист существует, каждый пункт размечен, полный
автономный цикл (daily → dispatch → agent → publish → verify → done) без
касаний владельца подтверждён живым прогоном; расхождение-класс «отчёт
противоречит сам себе» покрыто регрессией.

---

## 5.2 P5 — дальний ящик: масштабирование и провайдер

> Размышления владельца 2026-12-07, записаны как есть — **наброски, не
> задачи**: до начала работ по каждому пункту нужна проработка дизайна и
> явное решение владельца. В очередь не брать.

- [ ] **P5.1 Несколько NVIDIA API-ключей → параллельные прогоны.**
  1 ключ = 1 раннер: параллельная работа сразу нескольких ранов по ишью.
  Нужны: набор секретов `NVIDIA_API_KEY_*`, привязка runner→ключ,
  N-слотная очередь вместо per-issue concurrency, справедливое
  распределение. Имеет смысл вместе с P5.4.
- [ ] **P5.2 Градация сложности задач 1–6 → минимальная способная модель.**
  Моделей пока 6; для каждого уровня сложности — минимальная модель,
  которая может справиться (пример владельца: для сложной задачи подходят
  `kimi → glm → minimax → inkling`, т.е. самые способные). Открытое:
  как уровень отображается в цепочку (старт с минимально достаточной и
  fallback вверх по способностям или срез способных), кто ставит уровень
  (авто-оценка диспетчером/тест-юзером + ручной лейбл), калибровка — по
  живым данным A/B, не по ощущениям.
- [ ] **P5.3 Роли субагентов с валидными тегами.** Внутри работающего
  агента — явный список моделей, которые можно вызывать субагентами, с
  тегами ролей (примеры владельца: доки → mistral, простые таски →
  nemotron) и запретом дёргать самого себя (перегрузка). Сейчас субагенты
  используют тот же `model_chain.json` без ролевой маршрутизации
  (`subagent_protocol.py` ролей не знает) — реализовать теги + валидацию.
  ~~P5.4 кулдаун ключа при ошибках провайдера~~ — **вычеркнуто владельцем
  2026-12-07**: каждый раз надеемся, что модель заработает, для случаев
  недоступности уже есть preflight 2+2 (маршрут отсеивается до старта).
- [ ] **P5.5 English-промпт, русский ответ.** Задачи агенту давать на
  английском, ответ просить на русском — должно помочь слабым моделям по
  параметрам (nemotron, inkling). Проверять методикой P1.3 (A/B), в тот же
  дальний ящик.

---

## 6. Порядок и контрольные точки

```
P0.1 + P0.2 (блокеры)  →  P0.3 (красный gate на fa5168a)
                        →  P0.4 (зелёный gate на исправлении)
                        →  P0.5 (живой post-deploy gate)
                        →  P0.6 (снять dry-run)  →  P0.7 (docs/реестр)
                        →  P1.1 → P1.2 → P1.3 → P1.4
                        →  P2.1 … P2.8
                        →  P3
```

- **Очередь работ (обновлено 2026-12-07, вечер):** A5, P2.5, P2.6–P2.9
  закрыты (P2.6 подтверждён вживую — core#24, CV104); P1.3 закрыт живым
  пакетом, **вердикт P1.4 записан** (память оставляем и улучшаем, retrieved
  не включаем до ≥10 пар). Далее: расширенный A/B (P1.4 + P-H2.1), живая
  проверка Harness² (P-H2.2/.4/.5/.6/.7 — код применён целиком, ждёт секретов
  оператора `REVIEWER_APP_ID`/`HARNESS_OPERATOR` и живого мета-PR), A6 после
  него. Параллельно: P4.1 (хроника — код в работе), P4.2 (integrations —
  после разморозки топологии).

- P0.3 не зависит от прогона #13 — его можно делать первым, параллельно.
- P0.1/P0.2 — единственные пункты, которые блокируют прогон #13; их стоит
  сделать до того, как агент завершит первый патч.
- Каждый этап закрывается **наблюдением**, а не «кодом написан»: P0 — статусы
  и issue, P1 — снапшот + отчёты, P2 — тесты/живые статусы.

---

## 7. Анти-паттерны (чего делать нельзя)

- Не чинить `harness-sandbox` руками — правку готовит harness.
- Не ослаблять guard, чтобы «протащить» workflow: решение — scaffold (P0.1A)
  или строго ограниченный label (P0.1B), а не отключение проверок.
- Не включать `HARNESS_MEMORY_ENABLED` без shadow-этапа и без A/B-решения.
- Не публиковать memory из прогонов без успешного `external/verify`.
- Не снимать `HARNESS_DRY_RUN` до зелёного post-deploy gate.
- Не «подтверждать» пункт плана только наличием коммита: нужна живая проверка.
- Не внедрять Seshat/MetaEvo и не начинать embeddings без доказанной пользы BM25.

---

## 8. Приложение: карта «пункт → где реализовано / что доделать»

> Обновлено 2026-12-05 по факту. «[~]» = код есть, живой проверки нет;
> «в работе» = правки идут в рабочем дереве и будут закрыты PR.

| Пункт | Код | Статус | Что осталось |
|---|---|---|---|
| профиль verify `node-vite` (fail-closed) | `core/verify/profiles.py`, `verify/scripts/node_vite.py` | `[x]` | — |
| trusted browser smoke / live verify | `verify/scripts/node_vite_smoke.cjs` | `[x]` | — (sandbox PR #10, verify-live) |
| post-deploy gate | `core/publish/deploy.py` | `[x]` | — (первый живой прогон прошёл) |
| guard: workflows в target | `core/guard/check.py` + scaffold | `[x]` | — (scaffold вместо ослабления guard) |
| Pages source = GitHub Actions | `manage-settings/scripts/apply.py` | `[x]` | sandbox — через manage run; lab — сайт создан самим workflow (enablement), build_type выставлен разовым PAT (App/GITHUB_TOKEN на /pages для такого сайта — 403), далее держит manage / settings |
| shadow memory retrieval | `work/scripts/structured_memory.py` | `[x]` | A/B-решение по ENABLED (P1.3→P1.4) |
| публикатор lessons | `core/scripts/lessons.py` + workflow | `[x]` | — |
| A/B обвязка | `core/scripts/ab_report.py`, `work / agent memory_mode`, `work/memory/playbook.md` | `[~]` | живой пакет 3 пары проведён 2026-12-06/07 (dry-run, отчёт снят); вердикт P1.4 — за оператором |
| per-issue failures | `core/scripts/failures.py` | `[x]` | — |
| per-issue concurrency | `work-agent-<target>-<issue>`, `core-publish-<target>-<issue>` | `[x]` | — |
| cost/usage отчёт | `work/scripts/cost_report.py`, `work/scripts/attach_cost.py` | `[x]` | реальная цена NVIDIA остаётся «неизвестно» — needs-provider-данные |
| `external/verify` на revert PR | `core/publish/revert.py` | `[x]` | — (canary PR sandbox #14, run `47321590439`) |
| Done when coverage | `core/scripts/done_when_coverage.py` | `[x]` | живая таблица в PR `harness-lab#5`/`#6` (оба пункта покрыты; баг с `--exclude-dir=coverage` закрыт, CV96) |
| no-PR финал с evidence | `core/publish/run.py` | `[x]` | живой финал core#16 (run `47555323710`, комментарий `7443373453`; CV89); эвристика информационная, не gate |
| финальный блок при merge (P2.6) | `core/publish/run.py` (`merge_summary_block`, `run_deployment_gate`) | `[~]` | код+тесты (`core@49677ca`, 346 OK); живой merge-прогон после NIM |
| «Итоги дня» + живые проекты (P2.7) | `core/scripts/daily.py`, `core/.github/workflows/daily.yml` | `[x]` | живой dispatch `47693119304` — секции в #15 (lab+sandbox, live URL); дефект «PR: #12» закрыт тестом |
| README «Как читать статус» (P2.8) | `core/docs/plan/WORKSPACE.md` (корневой README — симлинк) | `[x]` | таблица «метка → что значит → где смотреть» + дневник/SPEC |
| саб-ишью и FSM родителя | `core/scripts/subissues.py` | `[~]` | критерий ≥3 независимых детей; авто-merge саб-ишью |
| создание репо под задачу (A5) | `core/scripts/repo_new.py`, `manage-settings/scripts/repo_bootstrap.py` | `[x]` | живой цикл: core#16 → PR lab#7 merge → scaffold #8–#10 → live URL + verify-live `47560905043` |
| дневной цикл / наблюдение (A3/A6) | `core/scripts/daily.py` | `[~]` | 7 дней наблюдения, отчёт A6 |
| coding subagent (worktree/patch) | — | P3.1 | отложено |
| embeddings/ACE/DSPy | — | P3.2 | не начинать до пользы BM25 |
| разработка владельца на GitHub (новый target-репо со всеми правами) | bootstrap проверен (A5, `repo_new.py` + `repo_bootstrap.py`) | P3.3 | после Harness² + A6 (решение владельца 2026-12-06) |

---

## 9. Горизонт после P5 — глобальные инициативы владельца (решение 2026-12-08)

**Принцип.** Всё, что ниже, — **конец плана**, в ближайшую очередь не берём.
Порядок: сначала живые проверки Harness² и A6, затем P4.2 (интеграции), затем
P5 (дальний ящик), и только после этого — этот раздел. Обсуждение ведём в чате
плана, не отвлекая основную сессию. Все пункты — **периферия/отдельные репо-листья**
по модели P4: ядро (`core`, `work`, `verify`, `manage-settings`) не раздуваем.
Каждый пункт требует отдельного дизайна и явного решения владельца перед стартом.

> **Терминология (уточнение владельца 2026-12-08):** **фах = FAH = Free Autonomy
> Harness**, то есть харнес, который мы разрабатываем. В P7/P8 речь не о
> стороннем сервисе, а о подключении **нашего харнеса** к мини-апу NYAD и о
> доступе к нему **всех пользователей**. Из этого следует отдельная проблема
> multi-user (клонировать харнес каждому юзеру или держать общий контрольный
> контур с изоляцией) — см. конец P8.

### [ ] P6. Админ-консоль харнеса (управление всем через защищённый UI)

Идея владельца (2026-12-08, дословно): «админ консоль с какой-то защитой или
просто по гитхаб акку привязанная. там и управление секретами (если получится
реализовать через права, а так запрос юзера на ключ) и список требований к юзеру
в юае (если не получится все сделать через ботов и ключ) и настройка апи ключа с
изменением названия, количества. настройка прогонов и вообще короче все. тут
реально дофига можно всего внедрить».

- **Доступ/защита:** привязка к GitHub App (логин через App/OAuth) как основной
  вариант; запасной — явная аутентификация консоли. Никакого прямого доступа к
  ядру и target-репо в обход issue → PR → checks → merge (CV115).
- **Секреты:** там, где хватает прав App и GitHub API — управлять ключами через
  консоль; где API-невозможно — показывать **запрос юзеру на ключ** и ждать его
  ввода в UI, а не в issue и не в комментариях.
- **Список требований к юзеру в UI:** если часть операций нельзя закрыть
  ботами/ключами, консоль показывает понятный чек-лист «что осталось руками»
  (источник — operator-runbook, P4.3), с подсказкой «что нажать».
- **Ключи и модели:** добавление/переименование/ротация API-ключей, изменение
  их количества, процент успеха/статус каждого; список моделей для Hermes.
  Секреты в логах/отчётах не показывать, только маску и факт наличия.
- **Прогоны:** настройка таймаутов/бюджетов/расписаний/переменных, ручной
  запуск, просмотр истории, стоп/ретрай. Изменения — через PR в контур или
  через доверенный API, с аудитом в дневнике #15.
- **Сайт консоли:** отдельный Pages-сайт в репо-листе (не в `core`).

**Критерий приёмки:** живой вход через привязку к GitHub App; смена названия и
количества ключей из UI без ручной правки ядра; запрос ключа пользователю приходит в
UI; прогон запускается/останавливается из консоли; все действия видны в
аудит-логе, контур при этом не ломается.

### [ ] P7. Telegram-интеграция и мини-ап ИИ-агента NYAD

Идея владельца (2026-12-08, дословно): «далее интеграция с телеграмом, а именно,
я предлагаю добавить фах к миниапу нашего ии агента няда (@nyad_aibot) ключ от
ботфазера естественно тоже в секреты. + там сайт консоли из прошлого пункта
отдельно будет».

- Коннектор Telegram — первый практический пункт P4.2: события из
  `work / notify` и `core / daily` через `repository_dispatch` → чат; падение
  коннектора не влияет на цикл.
- **FAH (Free Autonomy Harness) в мини-апе @nyad_aibot** — наш харнес
  подключается к мини-апу как бэкенд: пользователь разговаривает с NYAD в
  Telegram, а задачи/PR/деплои идут через FAH. Ключ **BotFather** — только в
  secrets отдельного репо, в отчётах — маской. Публичность сервиса требует
  multi-user-дизайна (см. P8), одно пользовательское репо ≠ один харнес.
- **Сайт консоли из P6 — отдельно**, не внутри мини-апа.
- **FAH в мини-апе — отдельный раздел** с двумя частями: **консоль** и
  **уникальное взаимодействие с NYAD** (уточнение владельца 2026-12-08).
- **Сам NYAD и его мини-ап пока не написаны** — решение владельца: пусть их
  напишет харнес через обычный цикл issue → агент → PR → checks → merge → deploy
  (FAH и так умеет мержить — отдельно на этом не акцентируем); новый
  target-репо через `manage / repo-new`.

**Критерий приёмки:** живое сообщение от `@nyad_aibot` по событию из харнеса;
команда из чата создаёт задачу в `harness-core` и доезжает до PR; мини-ап и
сайт консоли открываются; ключ BotFather нигде не светится.

### [ ] P8. Промпт → готовый личный проект (конечная цель)

Идея владельца (2026-12-08, дословно): «в перспективе добиться того, чтобы по
разрешению юзера + возможно его ключу, фах смог сам создать ему проект и
разрабатывать его. вот это прям как мне кажется пока недостяжимая цель. тут
нужно все и то что у нас еще нет. то есть юзер пишет промт, выполняет
требования, получает обновляемый его личный проект (ну и ключ он должен свой
вставить, название моделей там прописать для гермеса, это понятно и решается
 тем же ии агентом нядом, который может помочь с этим)».

- Вход: пользователь пишет промпт и выполняет требования (ключа/моделей),
  дальше система сама создаёт репо, Pages, первый PR и продолжает обновлять
  проект по мере задач — без написанного вручную кода пользователем.
- Предпосылки: P6 (консоль и ключи), P7 (NYAD + Telegram), P4.2, закрытые
  Harness²/A6, проверенная безопасность (изоляция проектов, лимиты, отзыв
  доступа, аудит); понимая, что «пока недостижимо», — действовать только по
  разрешению пользователя и с его ключом.
- Помощь с настройкой (вставка ключа, названия моделей для Hermes) — через
  NYAD в чате/мини-апе, не через ручные правки ядра.

**Главная архитектурная развилка — FAH для всех пользователей.** Нужно выбрать
одну модель до начала дизайна; обе записать здесь, чтобы не потерять решение:

| Вариант | Как устроен | Плюсы | Риски/цена |
|---|---|---|---|
| A. Клон FAH на каждого юзера | Для каждого пользователя создаётся свой набор репо (`core`/`work`/`verify`/`manage-settings`) с его ключами и App; однотипно с `manage / repo-new` | Полная изоляция, свой GitHub App и свои секреты, простая модель владельца | Тяжёлый bootstrap на каждого, рассылка секретов, десятки workflow на юзера, сложные обновления ядра (нужен sync версий) |
| B. Общий FAH + изоляция по проектам (рекомендую обдумать) | Один контур `core`/`work`, задачи и репо пользователей — отдельные target-репо с Prefix/team; ключи юзеров — в их репо как secrets, доступ через OAuth GitHub App; консоль P6 — точка входа | Один апгрейд ядра, меньше копий, проще аудит | Нужны: жёсткая изоляция tenant'ов, квоты, запрет межпроектного доступа, отзыв ключа, защита от злоупотреблений и утечки через логи |
| C. Гибрид | Общий контрольный контур, но «тяжёлые» прогоны в репо пользователя | Баланс | Сложнее всего в реализации, два отдельных артефакта/токена — только если A и B не подходят |

**Открытые вопросы (нужны ответы владельца, пока не начинаем):**
1. Где живут проекты пользователей — в нашем org (`free-autonomy-harness/...`) или в их личных аккаунтах?
2. GitHub App: один App с установкой на каждый проект или отдельный App/OAuth на каждого юзера? Кто платит Actions-минуты?
3. Где хранить ключ юзера (NVIDIA/другой) — в его репо secrets или в централизованном шифрованном хранилище консоли? Кто имеет к нему доступ?
4. FAH — это мини-ап внутри @nyad_aibot или отдельный сайт + бот как канал? (В плане пока: бот + мини-ап + отдельный сайт консоли.)
5. Лимиты на юзера: число проектов, прогонов, бюджет проб; что делать при злоупотреблении, как банить/отзывать доступ?
6. NYAD «сам мержит» — подтвердить, что речь о том же контуре `issue → агент → PR → checks → merge`, без особого права pushes в main.

### Решения владельца по открытым вопросам (2026-12-08; вопросы выше не стираем)

| Вопрос | Решение владельца |
|---|---|
| Где проекты юзеров | **В личных GitHub-аккаунтах пользователей**, не в нашем org |
| App и оплата | Если получится создавать **без UI** — отдельный App на каждого юзера; плата не подразумевается: репо публичные. App сам по себе «не особо важен», главное — передать FAH в распоряжение через **минимум UI**, чтобы юзер не парился |
| Ключ юзера | **И в консоли, и в репо**: из консоли ключ переходит в репо и там используется; доступ — только у этого юзера |
| Интерфейс | В мини-апе **раздел FAH**: отдельно консоль и отдельно уникальное взаимодействие с NYAD |
| Лимиты | **Нет лимитов**: ключи юзеров, модели юзеров; наша часть — только архитектура и среда |
| Мерж | FAH мержит сам, как и сейчас; отдельным требованием это не считаем |

**Как понять «отдельный App / OAuth App».** Наш текущий бот
(`free-autonomy-harness-bot`) действует от имени бота после установки App в репо.
**OAuth App** — другой механизм: зарегистрированное в GitHub приложение, через
которое пользователь нажимает «Authorize / Sign in with GitHub» и выдаёт токен
**от своего имени** с теми правами, которые разрешил (создание репо в своём
аккаунте, запись секретов, чтение/запуск Actions). Именно пользовательский токен
нужен, чтобы FAH создавал репо в личном аккаунте и клал туда ключ без ручных
щелчков в UI. Запасной путь, если OAuth не закроет все операции: пользователь
вводит ключ/PAT в консоли P6 (в заглушённом поле), дальше FAH сам записывает его
в secret репо.

**Осталось проверить (инженерный, не продуктовый вопрос):** можно ли создать
GitHub App программно (manifest flow + conversion API) без ручного UI, либо
первый запуск всё же требует одного нажатия «Create GitHub App» в браузере;
и хватает ли OAuth-скоупов на управление Actions secrets в пользовательском
репо. Результат записать сюда же.

**Критерий приёмки:** живой прогон «промпт → репо → Pages → зелёный PR → обновление
по следующей задаче»; пользователь сверх ключа/разрешения ничего вручную не
настраивает; все действия аудируются и отзываются.

> **Статус всех трёх пунктов — `[ ]` PLANNED.** Это очень глобальные планы;
> в очередь не берём до явного решения владельца и закрытия предыдущих разделов.

