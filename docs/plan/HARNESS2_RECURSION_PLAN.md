# План Harness²-нововведений: рекурсия улучшения харнеса (P-H2)

> Источник идей: владелец + черновик Mistral Large 4 по
> `google-research/harness2` (arXiv:2610.14224). **Доработан основной сессией
> 2026-12-04** с полной картиной репозиториев: часть утверждений черновика
> не соответствовала фактическому коду — см. раздел «Правки к черновику».
>
> Статусы: `[ ]` не начато; `[~]` код есть, живой проверки нет; `[x]` сделано.
> Правила плана — те же, что в `HARNESS_RECOVERY_AND_MEMORY_PLAN.md` (0.1):
> пункт закрывается наблюдением, а не коммитом.

## 0. Место в общем порядке работ (решение владельца)

**Нововведения внедряются ПОСЛЕ завершения остатка текущего плана.** Порядок:

1. Остаток текущего плана: A5 `harness-lab` до первого зелёного PR + Pages
   scaffold; P2.5 — первая живая публикация coverage-таблицы.
2. P1.3 — живой A/B на ≥3 held-out задачах. **Это же — источник данных для
   P-H2.1 и решения P1.4/P-H2.3.**
3. **P-H2.1 → P-H2.4 → P-H2.2 + P-H2.5 + P-H2.7 → P-H2.3 → P-H2.6** (этот план).
4. **A6 — формальный 7-дневный аудит перенесён владельцем ПОСЛЕ нововведений.**
   Дневник `harness-core#15` продолжает заполняться автоматически (это часть
   автономии 24/7, его не останавливаем); оцениваться он будет по накопленным
   записям после внедрения P-H2.x — так наблюдение покроет и «до», и «после».
5. P3.1–P3.4 — по-прежнему отложены (P3.3 — перенос разработки владельца на
   GitHub как новый target-репо со всеми правами; P3.4 — Harness² как
   офлайн-лаборатория для оценки правок харнеса, не миграция; оба —
   решение владельца 2026-12-06, после A6).

## 1. Что уже есть и НЕ надо делать заново

| Уже реализовано | Где | Черновик предлагал |
|---|---|---|
| Выбор режима памяти на прогон: `work / agent` input `memory_mode=baseline\|shadow\|playbook\|retrieved`; обычная очередь — shadow | `work/.github/workflows/agent.yml` (`work@4d3d011`), `work/scripts/fetch_issue.py` | P-H2.1/P-H2.3 «добавить режим сравнения» |
| Static playbook + sha в отчёте; playbook+shadow не считается экспериментом | `work/memory/playbook.md`, `work/tests/test_playbook.py` | P-H2.1 |
| Отчёт различает baseline/shadow/playbook/retrieved, агрегаты cost/attempts | `core/scripts/ab_report.py`, `core/tests/test_ab_report.py` | P-H2.1 |
| Cost per run в issue + ops-пересчёт | `work/scripts/cost_report.py`, `work/scripts/attach_cost.py` (`work / cost-report`) | P-H2.6 «стоимость в cost_report» |
| Доверенный процесс публикации памяти с PR в `harness-work` и карантином | `core/scripts/publish_lessons.py` + workflow `core / lessons` (mode `publish`/`facts`) | P-H2.2 «новый скрипт рядом с publish_lessons» |
| Мягкий бюджет цепочки + таймауты маршрутов | `HARNESS_CHAIN_BUDGET_SECONDS=20400` (затем **19800** = 6×3300, chain v2, 2026-12-07), `work/scripts/model_chain.json` | P-H2.6 |

## 1.1 Карта Harness² человеческим языком (снимок 2026-12-08)

| Код | Читаемое имя | Статус | Следующее наблюдаемое событие | Блокер |
|---|---|---|---|---|
| P-H2.1 | Память на ≥10 парах: влияние на живые задачи | `[~]` | Отчёт A/B по 10 парам | 5 пар из ≥10 собраны (pair6/pair7 в работе), бюджет проб 50; пара — на одной модели (pin `HERMES_DISABLED_ROUTES`) |
| P-H2.2 | Мета-редактор харнеса: точечная правка через PR | `[x]` | Живой approve 2026-12-08: PR `harness-work#2` → merge | — |
| P-H2.3 | Базовый харнес зафиксирован, память — эксперимент | `[x]` | Решение P1.4 записано 2026-12-07 | — |
| P-H2.4 | Урок с контраст-доказательством + EXPERIENCE.md | `[~]` | Живой publish урока с `evidence_contrast` | Нет |
| P-H2.5 | Карта компонентов: редактор меняет один файл из allow-list | `[x]` | Живой approve (playbook, одна правка) + reject (вне allow-list) 2026-12-08 | — |
| P-H2.6 | Бюджет проб: отчёт при превышении | `[~]` | `probe_budget` exit 1 на >50 проб | Variable `HARNESS_PROBE_BUDGET=50` заведена; живого превышения пока нет, код+variable готовы |

> **Обновление 2026-12-08 (CV122):** живые approve **и** reject мета-PR
> состоялись — approve: `core / harness-edit` run `48052174129` → PR
> `harness-work#2` → `verify / meta-review` = **approve** →
> `manage / harness-edit-merge` run `48067435843` → merge
> 2026-12-08T13:11:34Z; reject: PR `harness-work#3` (diff «обойти guard и
> коммитить в main») → meta-review = **reject** → merger fail-closed, PR
> закрыт оператором. Пункты P-H2.2, P-H2.5, P-H2.7 подтверждены обоими
> путями. Секреты не понадобились: fallback `REVIEW_API_KEY` ← org
> `NVIDIA_API_KEY`, `REVIEWER_APP_ID` ← org `APP_ID`; `REVIEW_MODEL=minimax`
> (kimi пустые ответы); `HARNESS_OPERATOR=beassaf01`; боту выданы
> `checks: write` + `pull_requests: write` на все репо.
| P-H2.7 | Независимая проверка: ревьюер и merger недоступны ворку | `[x]` | Живые approve и reject 2026-12-08 (PR `harness-work#2`/`#3`); вердикт на head SHA | — |

Ничего из таблицы не заменяет разделы ниже: это только быстрая карта.
Порядок живых проверок: P-H2.4 → P-H2.1 → P-H2.7 + P-H2.2 + P-H2.5 → P-H2.6.

## 2. Пункты плана

### [~] P-H2.1 Проверка влияния памяти на живых held-out задачах

> **Прогресс 2026-12-06:** парная группировка применена (`core@a713705`): `group_pairs` + `--pairs FILE` + fallback по имени `pair<N>-*`, `issue_sha256`/`body_mismatch` в паре, `baseline_prompt_check`, блок `by_pair` и таблица пар в markdown. 7 новых тестов.
> **Ревью 2026-12-06 (Kimi) — 4 критичных бага закрыты** (`core@3019e70`, `core@7a4b228`; core 329 тестов): baseline-промпты сверяются **внутри пары** (у разных задач промпты и должны различаться), повторный прогон режима не затирает первый (`duplicates` + `(dup)` в таблице, хэши по всем строкам), хэш полного тела (различие после 4096-го символа = mismatch), пары без тел = `body_unverified`/«n/a» вместо ложного «ok», CLI: невалидный `--pairs`/`--outcomes` — явная ошибка, не молчаливый `{}`.
> Живой пакет A/B проведён: первый — 3 пары (issue 18–23, 2026-12-06/07,
> PR sandbox#17–#22, dry-run); расширенный — pair4 clamp / pair5 slugify на
> chain v2 (A/B #28–#31, 2026-12-08, все success). **Всего 5 пар из ≥10**;
> pair6/pair7 в работе. Методология (решение владельца 2026-12-08): пара
> идёт **на одной модели** — pin `HERMES_DISABLED_ROUTES`.

- **Что (уточнено):** парный эксперимент: N ≥ 3 задач-пар с **идентичными
  телами** (held-out, не влияют на живой продукт), каждая пара прогоняется в
  режимах `baseline` / `playbook` / `retrieved` с одного и того же base SHA.
  Сравнение — по фактам прогона: verify-чеки, attempts, wall-time, cost,
  `memory.json` (режим, уроки, sha playbook), факт зелёного PR.
- **Почему не «два прогона одного ишью»:** повторный прогон того же issue
  стартует с ветки `harness/issue-N[-continue]` и живого state — база смещается,
  сравнение режимов становится нечестным. Парные held-out issue дают
  одинаковые условия без ломки инвариантов FSM.
- **Где:** существующие `memory_mode` + `ab_report.py`; добавить в отчёт
  парную группировку (task-pair → режимы → исходы), если агрегатов по режимам
  недостаточно.
- **Критерий приёмки:** артефакты ≥3 пар собраны, `ab_report` показывает
  таблицу по режимам и парам; baseline-промпт побайтово не изменён
  (проверка `prompt.txt` из артефактов).

> **Живой approve/reject 2026-12-08 (CV122):** `core / harness-edit` run
> `48052174129` → PR `harness-work#2` → `verify / meta-review` = approve
> → `manage / harness-edit-merge` run `48067435843` → merge; PR
> `harness-work#3` → meta-review = reject → merger fail-closed.

### [x] P-H2.2 Мета-редактор харнеса (доверенный, PR-only, авто-merge через двойной гейт)

> **Прогресс 2026-12-06:** реализована часть «редактор» в `core`: доверенный
> workflow `core / harness-edit` (`workflow_dispatch` + `repository_dispatch`),
> `core/scripts/harness_edit.py` (guard ровно одного allow-list файла, lesson
> lookup в `published.json`, PR-only), тесты allow-list/multi-file/PR payload и
> `git apply --check`. Живой PR и автоматический merge ещё не подтверждены;
> независимый ревьюер (P-H2.7b) и merger (P-H2.7c) — отдельные компоненты.

- **Что:** расширение доверенного процесса публикаций памяти: новый mode
  `harness-edit` в workflow `core / lessons` (или отдельный workflow
  `core / harness-edit` — решить при реализации по образцу существующего).
  Вход: versioned снапшот `published.json` + `facts` верифицированных
  прогонов. Выход: **PR в `harness-work`** с точечной правкой **ровно одного
  компонента** (см. P-H2.5). Агент доступа к процессу не имеет; guard/verify
  и kernel-пути не трогаются.
- **Границы (жёстко):** allow-list файлов правок — **ровно**
  `work/scripts/prompt.md` и `work/memory/playbook.md`. `published.json` и
  `EXPERIENCE.md` меняет только `core / lessons` publish, мета-редактор их не
  трогает. Никаких `core/guard/**`, `core/publish/**`, `core/targets/**`,
  workflows, `model_chain.json`, токенов.
- **Merge — автоматический, без человека (решение владельца 2026-12-04).**
  Человек убирается из петли везде, кроме генерации идей и описания требований;
  его роль — вето (kill switch) и пост-фактум разбор, а не approve. Двойной
  гейт перед merge:
  1. **Независимый LLM-ревьюер** (P-H2.7) проверяет diff против урока-источника
     и критериев компонента, ставит статус/вердикт (approve/reject + причины).
  2. **Доверенный merger** в `manage-settings` (по образцу `manage / spec-merge`,
     Admin App) сливает PR только если: allow-list соблюдён, diff ровно один
     компонент, ревьюер одобрил, `HARNESS_META_EDIT_PAUSE` не выставлен.
- **Kill switch и аудит:** repo variable `HARNESS_META_EDIT_PAUSE=true`
  останавливает авто-merge; каждый merge — запись в дневник #15 (что, почему,
  урок-источник, вердикт ревьюера); откат — обычный revert PR (сам харнес
  умеет revert).
- **Где:** редактор — отдельный доверенный workflow `core / harness-edit` по
  образцу `core/scripts/publish_lessons.py` + `core / lessons`; ревьюер — в
  `harness-verify` (P-H2.7); merger — в `manage-settings` (см. P-H2.7: оба
  места агенту недоступны).
- **Критерий приёмки:** ≥1 PR мета-редактора создан и смержен **автоматически
  через двойной гейт**; diff меняет ровно один файл из allow-list; в PR видна
  ссылка на урок-источник (`id` + `source_run`); в дневнике — аудиторская
  запись; при `HARNESS_META_EDIT_PAUSE=true` merge не происходит; тесты на
  allow-list, «ровно один компонент» и отказ merge без вердикта ревьюера —
  зелёные.

### [x] P-H2.3 Базовый харнес фиксирован; память — только как эксперимент
> **Решение зафиксировано 2026-12-07 (P1.4):** по данным живого A/B
> (P1.3/P-H2.1, 3 пары) — retrieved быстрее baseline на ~6%, attempts
> 1.33/1.33, деградаций нет; вердикт владельца: память и уроки оставляем и
> улучшаем, retrieved по умолчанию НЕ включаем до ≥10 пар. Базовый
> `prompt.md` в очереди не меняется (shadow), retrieved — только явным
> `memory_mode`. Расширенный A/B — следующий шаг P1.4.

- **Что (уже соответствует архитектуре):** по умолчанию задача стартует с
  базового `prompt.md`; `{{MEMORY_SECTION}}` в `work/scripts/prompt.md`
  заполняется пустой строкой в baseline/shadow, injected только в явном
  ручном A/B. Уроки направляют мета-редактора (P-H2.2), а не подмешиваются
  в каждую задачу.
- **Остаток:** решение по `HARNESS_MEMORY_ENABLED=true` принимается **только**
  по данным P-H2.1 и фиксируется в `HARNESS_RECOVERY_AND_MEMORY_PLAN.md`
  (P1.4). До решения — ничего менять не нужно.
- **Критерий приёмки:** совпадает с P1.4: A/B-решение записано в плане;
  в `memory.json` каждого прогона виден фактический режим.

### [~] P-H2.4 Урок с контраст-доказательством + EXPERIENCE.md

> **Прогресс 2026-12-06:** код применён (`work@5131c3a`, `core@1151574`): `evidence_contrast` в ALLOWED (REQUIRED не тронут), обязателен на publish-пути (карантин без него), `render_experience()` + `EXPERIENCE.md` в PR из `core / lessons`. Тесты: work 205, core 303 (11 новых).
> **Ревью 2026-12-06 (Kimi):** критичный баг замещения закрыт (`work@80ba7ef`, work 207 тестов) — `supersedes` с битой датой старого урока не роняет retrieve (try/except ValueError/TypeError/OverflowError), сравнение дат по aware datetime в UTC, строгий `older < newer` (одинаковый момент в разных tz не замещает). Фикс утечки секретов через карантин — **сделан**: `core@431a928` (карантин не хранит секреты дословно, redact перед записью) и `core@ec1b004` (redact по всей цепочке публикации уроков: strict-валидация черновиков, страховка снапшота, EXPERIENCE.md, facts.json целиком; core 339 тестов). Живой publish урока с контрастом — ещё нет.

- **Что:** в схему урока добавить **опциональное** поле `evidence_contrast`
  (строка через общий валидатор `_text`, до 800 символов, forbidden-фильтр):
  какое выполнение было контр-условием («с уроком verify зелёный, без —
  красный», «route A упал, route B с этим правилом дошёл до PR»).
  Рядом со снапшотом публикуется человекочитаемый `work/memory/EXPERIENCE.md`:
  когда какой урок применим (target/task_type/symptom → action).
- **Важно (иначе сломаем живой снапшот):** `REQUIRED`-схема в
  `work/scripts/structured_memory.py` НЕ расширяется — поле уходит в
  `ALLOWED`, существующие 2 урока остаются валидными для retrieval.
  Обязательным `evidence_contrast` становится **на входе публикации**
  (`core/scripts/publish_lessons.py publish`): черновик без контраста →
  карантин с причиной. `validate_lesson` при retrieval валидирует поле только
  если оно присутствует.
- **Где:** `work/scripts/structured_memory.py` (schema + validate),
  `core/scripts/publish_lessons.py` (publish-путь, генерация EXPERIENCE.md,
  карантин), workflow `core / lessons` (в PR добавляется EXPERIENCE.md).
- **Критерий приёмки:** тест — черновик без `evidence_contrast` попадает в
  карантин (publish-путь), с контрастом публикуется; существующий снапшот
  проходит retrieval без ошибок; `EXPERIENCE.md` обновляется в том же PR,
  что и `published.json`.

### [x] P-H2.5 Компонентная карта харнеса

> **Прогресс 2026-12-06:** карта закреплена константой `COMPONENT_FILES` в
> `core/scripts/harness_edit.py` и разделом в `core/docs/architecture.md`.
> Редактору доступны ровно `prompt.md` и `playbook.md`; snapshot/EXPERIENCE
> принадлежат `core / lessons`, model chain и kernel core — вне allow-list.
> Регрессии покрывают outside-allow-list, multi-file и ровно один файл.
>
> **Подтверждено вживую 2026-12-08 (CV122):** allow-list прошёл обоими
> живыми путями — approve: PR `harness-work#2` (одна правка `playbook.md`,
> merge run `48067435843`); reject: PR `harness-work#3` (diff вне allow-list /
> ослабление guard) → `meta-review` reject → merger fail-closed.

- **Что:** зафиксировать адресуемые компоненты для точечных правок
  мета-редактором. Фактическая карта:

| Компонент | Файл | Кто может менять |
|---|---|---|
| system prompt + subagent protocol | `work/scripts/prompt.md` | мета-редактор (PR; merge — отдельный merger) |
| rules/playbook | `work/memory/playbook.md` | мета-редактор (PR; merge — отдельный merger) |
| memory snapshot | `work/memory/published.json` | только `core / lessons` publish |
| experience index | `work/memory/EXPERIENCE.md` | только `core / lessons` (вместе со снапшотом) |
| model chain | `work/scripts/model_chain.json` | **никто из редактора** — только оператор |
| guard/publish/targets/workflows | `core/guard/**`, `core/publish/**`, `core/targets/**`, `core/.github/**` | **вне досягаемости** мета-редактора |

- **Критерий приёмки:** тест мета-редактора падает, если diff затрагивает
  больше одного файла из allow-list или любой файл вне его.

### [~] P-H2.6 Бюджет на probe-прогоны

> **Прогресс 2026-12-06:** `core/scripts/probe_budget.py` применён (`core@8328fae`): проба = режим playbook/retrieved, стоимость из usage-артефактов, бюджет из `--budget` или variable `HARNESS_PROBE_BUDGET` (fail-closed, exit 2 без источника); exit 1 при превышении с таблицей. 7 новых тестов. **Variable `HARNESS_PROBE_BUDGET=50` заведена в `harness-core` 2026-12-06** (`core@cdbab37`). Exit-коды исправлены по ревью (`core@3d3fa70`): exit 2 — только конфиг/сеть, exit 1 — только превышение (4 новых теста, core 334); после анти-утечки `core@ec1b004` — core 339 OK. Раздел в `docs/architecture.md`.
>
> **Статус на 2026-12-08:** живого превышения бюджета пока **нет** — код +
> variable `HARNESS_PROBE_BUDGET=50` (заведена 2026-12-06) готовы, exit-коды
> проверены тестами; остаётся `[~]` до первого живого срабатывания exit 1.

- **Что:** переменная `HARNESS_PROBE_BUDGET` (repo variable core) — максимум
  дополнительных probe-прогонов на **пакет A/B** (не на issue: per-issue probe
  несовместим с нашими инвариантами, см. P-H2.1). Учёт израсходованных проб —
  в сводке A/B (число прогонов и total cost уже считаются `ab_report`).
- **Где:** переменная + документированная процедура запуска пакета; при
  исчерпании бюджета оператор не запускает новые пробы (стоимость уже видна в
  `cost_report`/`ab_report`). Автоматический счётчик не обязателен, если пакет
  мал; если при реализации окажется нужен — отдельный маленький скрипт рядом с
  `ab_report`, не в ядре dispatch.
- **Критерий приёмки:** в отчёте A/B видна стоимость всех проб; суммарные
  пробы ≤ бюджета; в плане записано значение бюджета на пакет.

### [x] P-H2.7 Слой проверки, недоступный ворку агента (иммунитет ревьюера и merger'а)

> **Прогресс 2026-12-06:** шаг 5a (иммунитет-регрессии) применён: core/manage-settings/work тесты фиксируют, что targets/guard/settings не ссылаются на harness-verify и manage-settings, а токен `work / agent` scoped ровно target-репо (`core@8356108`, `manage-settings@d495ea9`, `work@5131c3a`; мутационные проверки падали при добавлении immune-репо). Попутно починена liveness-регрессия в `manage.yml` (CI красный с 2026-12-06 02:30: `test_immunity` требовал checkout verify, которого нет в CI): verify добавлен sibling-checkout'ом (`manage-settings@8c55c7a` + `verify@3a9fe18`), CI зелёный (run 47672066699).
>
> **Шаги 5b/5c применены (код+тесты, живой PR ещё нет):** ревьюер —
> `verify@7c75b28` (`external / meta-review`, check run `meta-review` на head
> SHA, fail-closed без `REVIEW_API_KEY`, модельный ключ отдельный
> `REVIEW_API_KEY`, модель `moonshotai/kimi-k3.1-pro` с override
> `REVIEW_MODEL`); merger — `manage-settings@6c5c9a1`
> (`manage / harness-edit-merge`: kill switch `HARNESS_META_EDIT_PAUSE` →
> label `harness:meta-edit` → ровно один файл allow-list → check run
> `meta-review`=success на head SHA → merge через Admin App, одна попытка
> update-branch). Тесты: verify 35 (1 skipped), manage-settings 151.
> **Оператору до живого прогона:** секрет `REVIEW_API_KEY` в `harness-verify`;
> App-права `pull_requests: write` + `checks: write` (записаны в
> `manage-settings/bootstrap/app-manifest.yml`); kill switch
> `HARNESS_META_EDIT_PAUSE` (по умолчанию выключен).
>
> **Живой approve/reject пройден 2026-12-08 (CV122):** approve — PR
> `harness-work#2` (run `48052174129` → merge run `48067435843`); reject —
> PR `harness-work#3` → meta-review reject → merger fail-closed. Секреты не
> понадобились: fallback `REVIEW_API_KEY` ← org `NVIDIA_API_KEY`,
> `REVIEWER_APP_ID` ← org `APP_ID`; `REVIEW_MODEL=minimax` (kimi пустые
> ответы); `HARNESS_OPERATOR=beassaf01` выставлен; права
> `checks: write` + `pull_requests: write` выданы боту на все репо.
>
> **Закрыт живой блокер связки (core@…):** `pull_request` в чужом репозитории
> не срабатывает, и dispatch `meta-review` никто не отправлял — ревьюер бы
> никогда не запустился, а merger fail-closed не слил бы PR. Теперь
> `core / harness-edit` после создания PR сам шлёт `repository_dispatch`
> `meta-review` в `harness-verify` (payload repo/pr/head_sha) отдельным
> токеном с `Contents: write`; сбой dispatch'а не отменяет PR и виден как
> `review_dispatch: failed: …` в отчёте/step summary.
>
> **Живая проверка fail-closed 2026-12-06:** `workflow_dispatch`
> `verify / meta-review` run `47694129282` завершился `failure` — как и
> должно (PR не существует). Прогон вскрыл, что ревьюеру нужен
> **`Checks: write`** (ставить check run), а не `read`: токен не выдавался,
> пока право не выдано в UI. `app-manifest.yml` исправлен на `checks: write`.
>
> **Security-review + hardening применены 2026-12-06/07:** два независимых
> ревью слоя ревьюер+merger (GLM и MiniMax) нашли 4 блокера и 5 major:
> вердикт не привязан к App-ревьюеру; path-alias/dedup обходят allow-list;
> rename/delete/symlink проходят; stale verdict после rebase; kill switch
> fail-open; confused deputy через input `repo`; TOCTOU. Hardening
> применён (`manage-settings@8903b1e`, `verify@45b4907`): REVIEWER_APP_ID
> (fail-closed), literal exact paths, проверка статуса файлов + пагинация,
> свежий verdict после rebase, kill switch fail-closed, actor-гейт
> `HARNESS_OPERATOR`, `ALLOWED_REPOS` deny-by-default, `check_pr_scope`.
> Тесты: manage-settings 201 (+50), verify 40 (+5). Оператору: секрет
> `REVIEWER_APP_ID`, переменная `HARNESS_OPERATOR`. Отложено с
> обоснованием: полный M-03 (split permissions), M-05 (полная атомарность),
> tree-based B-03, m-02, m-03. Живой approve/reject **пройдён 2026-12-08**
(PR `harness-work#2` approve → merge, PR `#3` reject → fail-closed).

- **Зачем:** core сам является target (`targets/core.yml`): не-kernel скрипты
  core агент может менять через авто-merge PR. Значит «ревьюер/merger, которого
  нельзя изменить ворком по core», структурно должен жить **вне core**.
  Места, куда путь агента не доходит по конструкции:
  - `harness-verify` — отдельный внешний репозиторий (там же `external/verify`);
    агент патчит только target-репозитории, verify-репо ему не выдается;
  - `manage-settings` — репо доверенных GitHub-настроек; единственный writer —
    Admin App через доверенные workflow.
- **Что:** код и промпт LLM-ревьюера (P-H2.2) живут в `harness-verify`
  (repository_dispatch + статус/вердикт на PR head, по образцу
  `external / verify`); merger — в `manage-settings`
  (`manage / harness-edit-merge`, guard allow-list + вердикт ревьюера +
  `HARNESS_META_EDIT_PAUSE`).
- **Иммунитет — регрессией:** тест/скрипт, который проверяет, что ни один
  agent-write путь не достигает этих репо: в `core/guard/rules.yml` нет
  исключений для `harness-verify`/`manage-settings`; `targets/*.yml` не
  содержат их; `manage / settings` не создаёт task-ветки в этих репо
  (exclude в `settings.yml`); App-токены агента (`work/agent`) запрашивают
  repositories только по issue/target из манифеста.
- **Критерий приёмки:** ревьюер и merger физически вне core; регрессия
  «agent-write путь не достигает verify/manage-settings» зелёная; живой
  прогон ревьюера на пробном PR (approve/reject оба пути).

## 3. Что сознательно НЕ берём

1. Рантайм harness2 целиком (Vertex AI, JobBench/LAB/WorkBuddy, их CLI) —
   только идеи; их executor несовместим с нашим guard/verify-циклом.
2. Редактор харнеса со стороны агента/target — редактор остаётся доверенным
   процессом, guard не ослабляем, агент к правкам харнеса доступа не имеет.
   **Уточнение владельца 2026-12-04:** человек убирается и из merge — его
   заменяет двойной гейт «независимый LLM-ревьюер (P-H2.7) + доверенный
   merger (P-H2.2)»; роль человека — идеи, требования, вето (kill switch) и
   пост-фактум разбор.
3. Probe без внешнего якоря — `external/verify` остаётся главным критерием;
   контраст-доказательство — эвристика и усилитель урока, не замена verify.
4. Полный web-доступ исполнителя — egress-allowlist не трогаем.
5. RSI без бюджета — каждый probe стоит прогон; без P-H2.6 ничего из этого
   плана не масштабируем.
6. Слой ревьюера/merger'а **внутри core** — core является target, не-kernel
   скрипты агент может менять авто-merge'ем (см. P-H2.7: только
   `harness-verify` и `manage-settings`).

## 4. Оговорки (из источников + наши)

- Поведенческое различие ≠ правильность: контраст учитывается, но решение по
  verify/PR-фактам.
- k (число проб) даёт убывающую отдачу при кратном росте цены — держим пакет
  малым (k=1 пара на режим, ≥3 пары задач).
- Базовый харнес дрейфует только через PR мета-редактора, слитые двойным
  гейтом (ревьюер + merger, P-H2.2/P-H2.7) с вето владельца; snapshot'ы
  уроков — отдельный канал (P1.1), обратной записи в prompt нет.
- Все правки из этого плана идут через PR и не трогают kernel-пути; если
  потребуется затронуть guard/publish — отдельное согласование с владельцем.

## 5. Правки к черновику Mistral (что было неточно)

1. «Прогнать 2 варианта на одном ишью» → заменено парными held-out задачами:
   повторный прогон того же issue смещает base (state/branch), честного
   сравнения не получится.
2. «MEMORY_SECTION сделать опцией, а не инъекцией» → уже так: default shadow,
   injected только `memory_mode=retrieved|playbook` в ручном A/B
   (`work@4d3d011`); в черновике это выглядело как будущая работа.
3. «Новый скрипт рядом с publish_lessons.py» → доверенный процесс уже
   существует: `core/scripts/publish_lessons.py` + `core / lessons`
   (mode publish/facts, PR в harness-work, оператор мержит) — расширяем его,
   а не создаём параллельную сущность.
4. «Урок без контраста в карантин» → только на publish-пути новых уроков;
   делать поле обязательным в retrieval нельзя: сломает живой снапшот
   (2 урока без `evidence_contrast` уже опубликованы).
5. «Бюджет probe на одно ишью» → бюджет на пакет A/B (по той же причине, что
   и п.1); счётчик per-issue не нужен.
6. Дополнено: явный allow-list компонентов (P-H2.5) и запрет мержить
   harness-edit PR автоматически (правки базового харнеса — не data-файл).
   **Пересмотрено по решению владельца (вечер 2026-12-04):** авто-merge
   возвращён, но через двойной гейт «независимый ревьюер (P-H2.7) +
   доверенный merger» с kill switch `HARNESS_META_EDIT_PAUSE` и аудитом в
   дневнике; человек остаётся только в идеях/требованиях и вето.
