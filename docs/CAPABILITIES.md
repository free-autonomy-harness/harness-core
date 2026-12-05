# Реестр возможностей харнеса (append-only)

Это **канонический список** того, что харнес умеет и как это проверено.
Правила ведения:

- **Никогда не удаляйте и не переписывайте существующие записи.** Меняйте только
  статус/дату проверки и добавляйте строку в «Журнал изменений» внизу.
- Новая возможность = новая строка таблицы + строка журнала. Утрата возможности
  = не удаление строки, а статус `LOST` с датой и причиной.
- `CVxx` — стабильный ID, используется в issue/PR/логах и в тестах.
- Статусы: `OK` (реализовано и покрыто), `PARTIAL` (есть нюанс), `LOST` (было,
  сломано), `PLANNED`.

Проверено: 2026-12-02. Код: `core`, `work`, `verify`, `manage-settings`.

## 1. Цикл и диспетчеризация

| ID | Возможность | Где | Статус |
|---|---|---|---|
| CV01 | `core / dispatch`: watchdog, выбор старейшего `harness:task`/`harness:continue`, запуск `work/agent` | `core/scripts/dispatch.py`, `.github/workflows/dispatch.yml` | OK |
| CV02 | Доверенные авторы: OWNER/MEMBER/COLLABORATOR/CONTRIBUTOR, остальных — `harness:failed` | `core/scripts/dispatch.py:29,159` | OK |
| CV03 | Target из label `target:<alias>` или префикса `[alias]` в title; манифесты `core.yml`/`sandbox.yml` | `core/scripts/dispatch.py:174-201`, `core/targets/` | OK |
| CV04 | Watchdog снимает застрявший `harness:active` после `WATCHDOG_MINUTES` (по умолчанию 450) | `core/scripts/dispatch.py`, `tests/test_flow.py` | OK |
| CV05 | Повтор publish по лейблу `harness:publish` (ищет открытый PR `harness/issue-N-<run_id>`) | `core/scripts/dispatch.py:69-118` | OK |
| CV06 | `HARNESS_PAUSED=true` останавливает dispatch; `core / resume` снимает pause, failures и dry-run | `core/scripts/dispatch.py:130`, `core/scripts/resume.py` | OK |
| CV07 | Две ошибки подряд → `harness:blocked` + pause; одна ошибка — только `harness:failed` | `core/publish/run.py:118-135` | LOST — заменено per-issue семантикой CV78 (2026-12-04): глобальная блокировка соседних issue убрана |
| CV08 | `core / resume` возвращает в очередь и `harness:failed`, и `harness:blocked`; выбирает `harness:continue` по state | `core/scripts/resume.py:29-55` | OK |
| CV09 | `core / health` (cron): blocked/active/continue/task, итерации, dry-run, failures; heartbeat активных прогонов каждые 10 мин; чистит устаревшие комментарии-архивы | `core/scripts/health.py`, `.github/workflows/health.yml` | OK |

## 2. Многошаговые задачи

| ID | Возможность | Где | Статус |
|---|---|---|---|
| CV10 | `harness-state.json` в workspace агента: iteration/finished/plan/summary/next; `take_state()` убирает файл из патча | `work/scripts/prompt.md:64-84`, `core/publish/apply.py` | OK |
| CV11 | State публикуется в issue **сразу после take_state**, до guard/verify — план 1-й итерации не теряется при падении publish | `core/publish/run.py:420-438` | OK |
| CV12 | State-комментарий один и обновляется на месте (`<!-- harness-state v1 -->`), содержит читаемый план/сделано/следующий шаг + JSON | `core/scripts/common.py:29,48-77`, `core/publish/run.py:296-345` | OK |
| CV13 | Только бот может задавать state; пагинация комментариев; валидация iteration | `work/scripts/fetch_issue.py:38-71,117-124` | OK |
| CV14 | Следующая итерация = `state.iteration + 1`, максимум `MAX_ITERATIONS = 7`, затем `harness:blocked` | `work/scripts/fetch_issue.py:122`, `core/scripts/common.py:26`, `core/publish/run.py:424` | LOST — жёсткий лимит 7 убран (2026-12-04, A2/A4): остался только запасной технический предохранитель `HARNESS_MAX_CONTINUES_PER_ISSUE` (default 30) |
| CV15 | При незавершённом state: PR остаётся открытым, ставится `harness:continue`, код накапливается в `harness/issue-N-continue` | `core/publish/run.py:670-695` | OK |
| CV16 | Dispatch всегда берёт за базу `harness/issue-N-continue`, если она есть (даже без лейбла) | `core/scripts/dispatch.py:202-210` | OK |
| CV17 | Финальная `state_only`-итерация с `finished=true` не закрывает issue, пока PR не замержен; ищет открытый PR на continue-ветке | `core/publish/run.py:497-540` | OK |
| CV18 | Publish публикует state всегда, включая `finished=true` | `core/publish/run.py:656-666` | OK |
| CV19 | Пустая итерация не роняет guard (`state_only` → guard ok) | `core/publish/run.py:428,451-460` | OK |
| CV20 | При лимите итераций `harness:continue` сохраняется, `core / resume` восстанавливает задачу | `core/publish/run.py:330-348` | LOST как продуктовый лимит — заменён запасным `HARNESS_MAX_CONTINUES_PER_ISSUE` (2026-12-04); параллельная декомпозиция — саб-ишью CV80 |

## 3. Агент и артефакт

| ID | Возможность | Где | Статус |
|---|---|---|---|
| CV21 | `work / agent`: route chain (несколько моделей), таймауты, attempted routes в `meta.json`, `run-name: agent <target> issue-<N>` | `work/.github/workflows/agent.yml`, `work/scripts/run_chain.py` | OK |
| CV22 | Prompt содержит точные ID моделей и реальные verify-команды target,iteration и state | `work/scripts/fetch_issue.py:74-99,125-143` | OK |
| CV23 | Egress контейнера: iptables + ip6tables default DROP, whitelist легальных ассетов | `work/scripts/egress-allowlist.sh`, `core/docs/security.md:61` | OK |
| CV24 | Gitleaks ранний скан workspace в `work/agent` и повторный в publish | `work/.github/workflows/agent.yml:148-161`, `core/.github/workflows/publish.yml:130` | OK |
| CV25 | Патч собирается из workspace с исключением сгенерированных каталогов; rejected patch удаляется | `work/scripts/make_patch.sh`, `core/publish/apply.py` | OK |
| CV26 | `work / notify` dispatch'ит publish только при успехе агента; при провале комментирует issue и ставит `harness:failed` | `work/scripts/notify.py:142-199` | OK |
| CV27 | Smoke-gate считает отсутствующий результат провалом; убран жёсткий 120-секундный preflight | `work/scripts/publish_smoke.py`, `work/README.md` | OK |

## 4. Guard и безопасность

| ID | Возможность | Где | Статус |
|---|---|---|---|
| CV28 | Deny путей: `.env`/`.env.*`, ключи, workflows в target, node_modules/dist/build/coverage/.next/.turbo/*.map | `core/guard/rules.yml:2-19` | OK |
| CV29 | Env-шаблоны `.env.example`/`.env.sample`/`.env.template` разрешены; значения всё равно сканируются на секреты | `core/guard/rules.yml:21-26`, `core/guard/check.py:154-155,177-185` | OK |
| CV30 | Deny client-side secret patterns в добавленных строках (включая строки вида `+++…`) | `core/guard/rules.yml:30-34`, `core/guard/check.py:107-119,227-238` | OK |
| CV31 | Tests/deps только с `allow-tests`/`allow-deps`; для sandbox `allow-deps`/`allow-assets` из `auto_labels` манифеста | `core/guard/check.py:183-184`, `core/targets/sandbox.yml:5-9` | OK |
| CV32 | Binary/aссеты: только `assets/*.{png,jpg,jpeg,webp,gif}`, лейбл `allow-assets`, ≤1 МБ; symlink/submodule deny | `core/guard/rules.yml:28-36`, `core/guard/check.py:186-215` | OK |
| CV33 | Лимиты: 300 файлов / 2 МБ патча / 20k строк / 1 МБ файл | `core/guard/rules.yml:58-62` | OK |
| CV34 | Rename проверяются по обоим концам | `core/guard/check.py:44-62,73-84` | OK |
| CV35 | `redact_secrets()` вырезает значения секретов из публичных комментариев; проверки получают минимальный env | `core/scripts/common.py:584`, `core/verify/run.py` | OK |
| CV36 | Отказ только из-за отсутствующих лейблов — мягкий: `harness:needs-labels`, без счётчика ошибок и pause | `core/publish/run.py:160-215,453-465` | OK |
| CV37 | Guard kernel-путей core → `requires_approval`, PR без auto-merge | `core/guard/check.py:180-182,224`, `core/publish/run.py:715-724` | OK |

## 5. Publish / verify / merge

| ID | Возможность | Где | Статус |
|---|---|---|---|
| CV38 | `core / publish`: prepare → clone на base_sha → apply → guard → verify → PR → status → merge → post-merge verify → close | `core/publish/run.py:282-…` | OK |
| CV39 | Verify работает с уже собранным `patch.diff`, а не с rsync workspace (иначе `.gitignore`-файлы не попадали в PR) | `core/publish/run.py:262-280` | OK |
| CV40 | В PR body: Model, Attempts, Base SHA, report verify комментарием | `core/publish/run.py:582-620` | OK |
| CV41 | Внешний `external / verify`: `repository_dispatch` `verify-patch` и `verify-ref` (`--skip-patch`), статус выставляется всегда | `core/publish/run.py:640-651`, `core/publish/revert.py:60-70`, `verify/.github/workflows/verify.yml` | OK |
| CV42 | Патч применяется к `base_sha` из `artifact/meta.json`, не к head | `core/publish/run.py:391,417-418` | OK |
| CV43 | post-merge verify провалился → auto-revert PR + `verify-ref` на revert | `core/publish/run.py:752-780`, `core/publish/revert.py` | OK |
| CV44 | `HARNESS_DRY_RUN` → PR без merge; `force_merge=true` обходит; `core / resume` сбрасывает переменную | `core/publish/run.py:696-716`, `core/scripts/resume.py:28` | OK |
| CV45 | Checks: `wait_for_checks` требует native CI и `external/verify` по манифесту | `core/publish/pr.py`, `core/publish/run.py:726-735` | OK |

## 6. Observability

| ID | Возможность | Где | Статус |
|---|---|---|---|
| CV46 | Один редактируемый комментарий `<!-- harness-progress v1 -->` с 9 этапами; состояния pending/running/done/failed/skipped | `core/scripts/common.py:70-139` | OK |
| CV47 | Все этапы кликабельны: issue, core/dispatch, work/agent, publish, PR, external verify workflow | `core/scripts/common.py:180-235`, `core/publish/run.py:296-345`, `work/scripts/notify.py` | OK |
| CV48 | Архив предыдущего прогона — внутри того же комментария в `<details>`; отдельные старые комментарии удаляются health/dispatch | `core/scripts/common.py:120-137`, `core/scripts/dispatch.py:230-252`, `core/scripts/health.py:36-45` | OK |
| CV49 | Heartbeat активного прогона от `core / health` каждые 10 минут | `core/scripts/health.py:22-53`, `.github/workflows/health.yml:5` | OK |
| CV50 | `$GITHUB_STEP_SUMMARY` в agent/publish/verify | `work/.github/workflows/agent.yml`, `core/.github/workflows/publish.yml:158`, `verify/.github/workflows/verify.yml` | OK |
| CV51 | App installation token не вызывает `GET /user`; логин бота фиксирован через `HARNESS_BOT_LOGIN` | `work/scripts/fetch_issue.py:118-120`, `core/scripts/common.py:203` | OK |

## 7. Конфигурация и документация

| ID | Возможность | Где | Статус |
|---|---|---|---|
| CV52 | Branch protection из `manage-settings/settings.yml`: required `test` + `external/verify`, защита `harness-verify`; `apply.py` не падает на пустом репозитории | `manage-settings/` | OK |
| CV53 | `check_config.py` валидирует targets, guard rules, workflows (7) | `core/scripts/check_config.py` | OK |
| CV54 | Документация: core/docs/{architecture,operations,security,bootstrap,CAPABILITIES}, work/README, verify/README, manage-settings/README, корневой README | репозитории | OK |
| CV55 | Последовательный FSM: явный task-retry снимает failed; failed/done очищают queue-labels; ранний continue-event останавливается active, а explicit re-dispatch идёт после cleanup/state/progress | `core/scripts/dispatch.py`, `core/publish/run.py`, `core/tests/test_flow.py` | OK |
| CV56 | Доверенные `/harness run|start|retry|continue|publish` в issue; обычные и bot comments не запускают агента | `core/.github/workflows/dispatch.yml`, `core/scripts/dispatch.py`, `core/tests/test_flow.py` | OK |
| CV57 | Watchdog пяти маршрутов: 390 мин calls + 25 мин preflight, default 450 мин и override `WATCHDOG_MINUTES`; резерв при потерянном notify | `core/scripts/dispatch.py`, `core/docs/architecture.md`, `core/tests/test_flow.py` | OK |
| CV58 | Health включает failed без KeyError; heartbeat считает длительность от run_started_at, а каждый progress upsert обновляет heartbeat_at | `core/scripts/health.py`, `core/scripts/common.py`, `core/tests/` | OK |
| CV59 | Пять точных NVIDIA model IDs в одном chain для main/subagents; последовательный 300-с preflight перед main, handoff накопленных правок между routes и текущий failed-run ledger | `work/scripts/model_chain.json`, `run_chain.py`, `subagent_monitor.py`, `notify.py`, `work/tests/` | OK |
| CV60 | Partial-результат маршрута не выбрасывается: правки остаются в workspace (следующий маршрут продолжает), копятся в артефакт как `partial-<route>.diff`; «all routes failed» → `meta.status=partial` вместо пустого прогона | `work/scripts/run_chain.py:save_partial_patch`, `work/tests/test_chain.py` | OK |
| CV61 | Watchdog простоя маршрута: нет изменений файлов `ROUTE_IDLE_SECONDS` (1200 с) → `docker rm -f`, причина в отчёте маршрута (`idle_killed`, возраст простоя); медленный, но продуктивный маршрут не убивается | `work/scripts/run_chain.py`, `work/tests/test_chain.py` | OK |
| CV62 | Общий бюджет цепочки `HARNESS_CHAIN_BUDGET_SECONDS` (20400 с): мягкая остановка до следующего маршрута с сохранением partial; бюджеты маршрутов 3900 с × 5 = 325 мин < `timeout-minutes: 360` (job-timeout не съедает артефакт) | `work/scripts/run_chain.py:1262`, `work/.github/workflows/agent.yml`, инвариант в `work/tests/test_chain.py` | OK |
| CV63 | Захват транскрипта маршрута: `hermes chat --oneshot -q --format stream-json` → JSONL в `route-<name>.jsonl`, выжимка (tools/errors/result) в `route-<name>.log` и в handoff следующего маршрута; откат на legacy `-z` при отсутствии JSONL-событий; поддержка stream-json проверяется один раз на образ (маркер `.hermes-transcript-<digest>.json`); stdout чист: stage2/apt пишут в stderr. Pinned-образ stream-json не умеет → живой путь legacy `-z` (smoke 46989414073: финальный ответ не потерян) | `work/scripts/run_chain.py`, `work/scripts/egress-allowlist.sh`, `work/tests/test_chain.py` | PARTIAL |
| CV64 | Читаемые коды возврата: `signal_hint()` расшифровывает 128+N («terminated by SIGTERM») вместо бесполезного хвоста stderr | `work/scripts/run_chain.py`, `work/tests/test_chain.py` | OK |
| CV65 | `check-models` режим `full`: полный smoke маршрута через Hermes-образ (проверяет реальный вызов, транскрипт, откат) и выбор одного маршрута; результат — артефакт, маршруты не отключаются | `work/.github/workflows/check-models.yml` | OK |
| CV66 | Partial-путь publish: `validate_meta` принимает `status=partial` (только с непустым `files`), PR помечается `[partial]` и **не мержится**, ветка `harness/issue-N-continue`, `harness:continue`, следующая итерация продолжает с неё; отклонённый гейтом (verify/review) патч не публикуется даже как partial | `core/publish/prepare.py`, `core/publish/run.py`, `core/publish/pr.py`, `core/tests/test_publish.py` | OK |
| CV67 | Post-deploy gate: после merge core ждёт Actions deployment **на merge_sha** (по `deployment.workflow_names`), dispatch'ит `verify-live` с `live_url`, ждёт `external/verify=success` и только затем `harness:done` | `core/publish/deploy.py`, `core/publish/run.py:run_deployment_gate`, `core/tests/test_deploy.py` | OK |
| CV68 | `manage-settings` управляет Pages: `apply_pages` ставит/чинит `build_type=workflow`; право `Pages: Read and write` у App `free-autonomy-harness-settings` подтверждено вживую (`[manage] pages ok: harness-sandbox build_type=workflow`) | `manage-settings/scripts/apply.py`, `manage-settings/tests/test_pages.py` | OK |
| CV69 | Доверенный scaffold Pages-workflow в target: `core/deploy/scaffold.py` доставляет workflow через PR (guard не ослаблен); подтверждено вживую (PR sandbox #9 смержен, деплой на push отработал) | `core/deploy/scaffold.py`, `core/targets/sandbox.yml` | OK |
| CV70 | Тестирующий юзер как отдельный LLM-вызов: скриншоты живого сайта (desktop+mobile) → vision-цепочка nemotron-VL → kimi → minimax → mistral (HTML-дайджест), вердикт `done/continue/new_tasks` с evidence из пайплайна; задачи → `harness:backlog` + саб-ишью родителя; надзор после `done` — от `SPEC.md` target-репо | `work/scripts/test_user.py`, `work/.github/workflows/test-user.yml`, `work/tests/test_test_user.py` | OK |
| CV71 | Дневной цикл автономии: `core / daily` (cron 06:00 UTC + ручной) — дайджест в дневник #15, dispatch тестирующего юзера по живым проектам из `core/targets`, продвижение backlog → task (кап 1/день/проект), wake dispatch; подтверждено вживую (run `47285064540`, schedule) | `core/scripts/daily.py`, `core/.github/workflows/daily.yml` | OK |
| CV72 | Саб-ишью: задачи тест-юзера линкуются как sub-issues родителя; после закрытия issue publish вызывает `sync_parent_closure` — родитель закрывается, когда все дети закрыты (ошибка линковки не роняет publish) | `work/scripts/test_user.py`, `core/scripts/subissues.py`, `core/publish/run.py`, `core/tests/test_subissues.py` | OK |
| CV73 | Создание репо под задачу доверенным процессом: `manage / repo-new` (`mode=test` — смоук с удалением, `mode=create` — репо по плану из core, `mode=delete` — чистка сирот); живой смоук зелёный (run `47283769069`: создано → лейблы → переменная → issue → удалено) | `manage-settings/scripts/repo_bootstrap.py`, `manage-settings/.github/workflows/repo-new.yml` | OK |
| CV74 | Права Admin App — файл-источник + самотест: `bootstrap/app-manifest.yml` (default/required/usage) и `manage / app-permissions` (cron 05:17 UTC + ручной) снимают факт и пишут отчёт в дневник без вопросов владельцу; токены берут все права установки (без `permission-*`), поэтому новое право подхватывается сразу | `manage-settings/bootstrap/app-manifest.yml`, `manage-settings/scripts/app_permissions.py`, `manage-settings/.github/workflows/app-permissions.yml` | OK |
| CV75 | Per-issue конкурентность: группы `work-agent-<target>-<issue>` и `core-publish-<target>-<issue>` — разные issue одного проекта идут параллельно, повтор той же — последовательно | `work/.github/workflows/agent.yml`, `core/.github/workflows/publish.yml` | OK |
| CV76 | Cost-отчёт по прогону виден в комментарии issue (NVIDIA usage по маршрутам) | `work/scripts/cost_report.py`, `work/scripts/notify.py` | OK |
| CV77 | Доверенные боты харнеса допущены к запуску агента (`TRUSTED_BOT_AUTHORS` + env `HARNESS_TRUSTED_BOTS`): задачи, созданные тест-юзером, имеют `author_association=NONE` и раньше отклонялись гвардом | `core/scripts/dispatch.py`, `core/tests/test_task_authors.py` | OK |
| CV78 | Per-issue счётчик ошибок: `failures` в state-комментарии issue; две ошибки блокируют только свою issue (`harness:blocked`), глобальная пауза — только на третьей ошибке в одной issue; `HARNESS_FAILURES` остался агрегатом для health | `core/scripts/failures.py`, `core/publish/run.py`, `core/scripts/resume.py`, `core/scripts/health.py`, `core/tests/test_per_issue_failures.py` | OK |
| CV79 | Авто-merge SPEC PR: доверенный workflow `manage / spec-merge` (Admin App, `Administration: write`) сливает только PR, меняющие ровно один data-файл `SPEC.md` (guard по списку файлов) — ручной шаг в цикле «done» убран; подтверждено вживую (PR #13 → merged) | `manage-settings/scripts/spec_merge.py`, `manage-settings/.github/workflows/spec-merge.yml`, `work/scripts/test_user.py`, `work/.github/workflows/test-user.yml` | OK |
| CV80 | FSM саб-ишью: `ensure_parent_alive()` переоткрывает закрытого родителя, пока у него есть открытые дети (лейбл `harness:done` снимается); при закрытии родителя лейбл ставится обратно | `core/scripts/subissues.py`, `work/scripts/test_user.py`, `core/tests/test_subissues.py` | OK |
| CV81 | Cost/usage не стирается следующим writer'ом: `upsert_state` сохраняет «хвост» state-комментария (cost-отчёт notify); неизвестная цена (`cost_status=unknown`) показывается как «неизвестно», а не как 0 | `core/scripts/common.py`, `work/scripts/cost_report.py`, `core/tests/test_common.py`, `work/tests/test_cost_report.py` | OK |
| CV82 | Интеграция тестирующего юзера в дневник: сводка вердикта с маркером `<!-- test-user:verdict -->` пишется в issue-дневник, дневной дайджест читает её и печатает секцию «Тестирующий юзер»; дедуп по «проект + дата»; подтверждено вживую (run `47309226996` → дневник #15, дайджест `47309918519`) | `work/scripts/test_user.py`, `work/.github/workflows/test-user.yml`, `core/scripts/daily.py`, `core/.github/workflows/daily.yml` | OK |
| CV83 | Пересчёт стоимости прогона по запросу: `work / cost-report` (workflow_dispatch) скачивает артефакт прогона и приклеивает отчёт в state-комментарий issue; очередь и патчи не трогает; подтверждено вживую (run `47313395830` → 21 call / 488430 in / 8706 out, cost «неизвестно», хвост пережил следующий writer) | `work/scripts/attach_cost.py`, `work/.github/workflows/cost-report.yml`, `work/tests/test_attach_cost.py` | OK |
| CV84 | Покрытие пунктов «Done when»: чек-лист issue сопоставляется с фактически выполненными проверками (вид по командам/ключевым словам), в PR-комментарий публикации добавляется таблица «пункт → чем покрыто → статус» и явный список «непокрыто»; нераспознанный критерий считается непокрытым, критерий про production без deploy/live — частичным; живая таблица подтверждена в PR `harness-lab#5`/`#6` (оба пункта покрыты) | `core/scripts/done_when_coverage.py`, `core/publish/run.py`, `core/tests/test_done_when_coverage.py` | OK |
| CV85 | Путь отката проверен вживую: `revert_merge()` создаёт revert PR, диспатчит `verify-ref` в `harness-verify` и **не мержит, пока `external/verify` не success**; канарейка 2026-12-04: PR sandbox #14, статусы на revert-коммите `harness/verify=success` + `external/verify=success` (run `47321590439`), revert смержен, состояние `main` вернулось к исходному | `core/publish/revert.py`, `core/publish/pr.py` | OK |
| CV86 | Режимы памяти для живого A/B: `work / agent` принимает `memory_mode=baseline|shadow|playbook|retrieved`; обычная очередь остаётся shadow (prompt byte-identical), playbook явно выключает shadow и добавляет секцию правил из `work/memory/playbook.md` в prompt; отчёт `memory.json` содержит `playbook`/`playbook_sha256`. Живого A/B-прогона ещё не было | `work/.github/workflows/agent.yml`, `work/scripts/fetch_issue.py`, `work/tests/test_playbook.py`, `work/tests/test_agent_memory_mode.py` | PARTIAL |
| CV87 | A/B-отчёт различает режимы baseline / shadow / playbook / retrieved: `playbook+shadow` не считается экспериментом (prompt не менялся), `playbook_sha256` попадает в строки отчёта; автоматического вердикта нет — решение оператора по совокупности метрик | `core/scripts/ab_report.py`, `core/tests/test_ab_report.py` | OK |
| CV88 | Дедуп полного вердикта тест-юзера: повтор идентичного отчёта на учредительном issue не публикуется, изменившийся вердикт публикуется; сравнение по каноническому тексту работает и со старыми комментариями без хэша; ошибка чтения fail-open. Живой баг: три одинаковых отчёта на core#13 за 2026-12-04 | `work/scripts/test_user.py`, `work/tests/test_test_user.py` | OK |
| CV89 | Финал задачи без PR содержит evidence: блок `## Что проверил агент` (transcript/route-answer/state summary из artifact, redact, обрезка 4000, честная заметка при отсутствии) + информационный `## Покрытие Done when` по фактически пройденным checks; эвристика не gate, FSM закрытия не менялась. Живой разбор артефакта `core#14` показал, что агент реально проверял build/HTTP/MIME вне manifest verify, но старый финал этого не показывал | `core/publish/run.py`, `core/tests/test_publish_no_pr_coverage.py` | PARTIAL |
| CV90 | Агент знает требования профилей verify: `core/dispatch` присылает `{"checks","profiles"}`, а `fetch_issue` рисует подсказки node-vite (coverage-provider `@vitest/coverage-v8`, `@playwright/test`, lockfile) в секцию Harness verify. Живой баг: lab issue-16 run `47394058130` — агент сдал корректное приложение, publish упал на `node-vite:unit-coverage` (vitest без coverage) | `core/scripts/dispatch.py:verify_payload`, `work/scripts/fetch_issue.py:PROFILE_HINTS`, тесты обоих репо | OK — живой ретрай run `47512937843` success, PR `harness-lab#7` с зелёными проверками профиля |
| CV91 | `--verify-json` принимает обе формы: голый список и `{"checks","profiles"}` от dispatch. Живой баг: run `47405511207` упал `ChainError` до старта модели после смены формата | `work/scripts/run_chain.py:parse_verify_json`, `work/tests/test_verify_json_payload.py` | OK |
| CV92 | Trusted browser smoke универсален для любого Vite-приложения: критерий «страница отрисовала воспринимаемый контент» (текст, медиа, canvas или интерактив) вместо обязательных чат-контролов `textarea/input/button` и непустого `#root`. Пустая страница и застрявший `Loading…` остаются ошибкой, диагностика внятная (`no perceivable content`). Живой баг: lab issue-16, external/verify run `47420911533` — корректное приложение без контролов падало по таймауту | `verify/scripts/node_vite_smoke.cjs:waitForRendered/isLoadingPlaceholder`, `verify/tests/test_node_vite_smoke.py` (реальный Chromium на 4 фикстурах) | OK |
| CV93 | State-only финал многошаговой задачи не теряет накопленный код: если PR прошлой итерации закрыт, а base — `harness/issue-N-continue`, publish сам создаёт PR из этой ветки и проходит обычный external/verify+merge; финальный state-only с уже открытым PR мержится, а не уходит в следующую итерацию. Живой баг: lab issue-16 — run `47516332776` упал на guard «закрытие без PR запрещено», run `47517056587` создал PR #5, run `47517308146` — PR #6 | `core/publish/run.py` (state-only recovery), `core/tests/test_flow.py` | OK — PR `harness-lab#7` создан и смержен вживую (run `47517648681`, merge `5711c924af`), #16 закрыт `harness:done` (run `47555323710`) |
| CV94 | Retry publish того же SHA не верит stale external/verify: перед dispatch ставится `external/verify=pending`, а `wait_for_checks` игнорирует статусы старше pending (`external_since`). Живые баги: run `47517056587` увидел старый failure и упал мгновенно, хотя новая проверка стала success; run `47517308146` увидел старый success и попытался merge, пока branch protection видела pending (405) | `core/publish/pr.py:set_status/wait_for_checks`, `core/publish/run.py`, `core/tests/test_publish.py` | OK — run `47517648681` с фиксами прошёл external/verify и merge PR #7 вживую |
| CV95 | Новый target не требует ручного создания Pages-сайта: scaffold-шаблон включает Pages (`configure-pages@v5` с `enablement: true`) и переключает source на Actions через `PUT /pages {"build_type":"workflow"}` от `GITHUB_TOKEN` workflow'а (`pages: write`). Installation-токен GitHub App не может `POST /pages` (403 даже при `Pages: read & write` — проверено вживую на `harness-work`), а `configure-pages@v5` не умеет `build_type` — без PUT сайт оставался legacy и отдавал исходники вместо `dist` (живой факт: lab после PR #8, `GET /pages` → `build_type: legacy`, live URL отдавал `/src/main.tsx`) | `core/deploy/scaffold.py`, `core/tests/test_scaffold.py` | PARTIAL — сайт создаётся сам (enablement, живой run `47555813657`), но build_type=workflow для такого сайта может выставить только владелец PAT: App 403 (run `47560168121`), GITHUB_TOKEN PUT 403 (run `47558712228`); разовый шаг оператора, далее manage / settings |
| CV96 | Coverage-эвристика не считает флаги исключения путей проверкой: `--exclude-dir=coverage` в secret-scan больше не приписывается к coverage-пункту Done when. Живой баг: таблица покрытия в PR `harness-lab#5` | `core/scripts/done_when_coverage.py:_check_kinds`, `core/tests/test_done_when_coverage.py` | OK |
| CV97 | Bootstrap-порядок «merge → scaffold»: deployment gate не ждёт и не откатывает merge, если в дереве merge-SHA ещё нет `.github/workflows/deploy.yml` (scaffold создаёт его после первого merge, т.к. требует `package.json` из этого merge) — пропуск явно виден в прогрессе issue. Также `base_merged_into` считает squash merge слитым по равенству деревьев (compare даёт `diverged`). Живой баг: lab issue-16, run `47517648681` завис на ожидании deployment 40 мин после merge PR #7 | `core/publish/deploy.py:deployment_workflow_present`, `core/publish/run.py:base_merged_into`, `core/tests/test_deploy.py`, `core/tests/test_flow.py` | PARTIAL — tree-detection подтверждён вживую (run `47555323710` закрыл #16 после squash merge вместо повторного PR); deployment-skip — код+регрессия |

## Журнал изменений (только добавлять)

- 2026-11-30 — создан реестр CV01–CV54 по состоянию после исправлений: `.env.example`, мягкие label-отказы, sandbox `auto_labels`, единый progress с архивом и ссылками, heartbeat, ранний публикационный state, resume failed+blocked.
- 2026-11-30 — `external_enabled` инициализируется до использования (Убрана причина `UnboundLocalError` в publish).
- 2026-12-02 — добавлены CV55–CV58: последовательные label-переходы и manual retry, доверенные issue-команды без bot-петель, устойчивый health/heartbeat. Уточнение CV04: default watchdog теперь 450 минут для пяти маршрутов (CV57), с override `WATCHDOG_MINUTES`. Дополнительно покрыты failed-transition для отсутствующего/повреждённого artifact и закрытие state-only финала без PR.
- 2026-12-02 — добавлена CV59: единый chain Kimi K3.1 Pro → Mistral Large 4 → GLM 5.3 Flash → MiniMax M3.1 Flash → Nemotron Super VL для main/subagents, 300-секундный preflight, continuity/handoff и failed-run ledger.
- 2026-12-03 — добавлены CV60–CV66 по разбору артефакта прогона `46933134418` (3 ч 15 мин → ноль результата): partial-результаты, watchdog простоя, бюджет цепочки, захват транскрипта с откатом на legacy, читаемые коды возврата, режим `full` в check-models, partial-путь publish. Уточнение по факту: pinned-образ Hermes не поддерживает `chat --format stream-json` (падает на разборе аргументов до старта агента), поэтому рабочий путь — legacy `-z` с разбором stdout как финального ответа; PARTIAL-статусы CV60–CV63/CV66 снимутся первым живым прогоном на новом коде. CV67 (post-deploy gate) — код и тесты есть, вживую не проверялся.
- 2026-12-03 — CV68/CV69: Pages-инфраструктура подтверждена вживую — у App `free-autonomy-harness-settings` выдано право `Pages: Read and write` (шаг `permission-pages: write`, apply отчитался `pages ok: harness-sandbox build_type=workflow`), scaffold-workflow доставлен в sandbox через PR #9 и отработал на push.
- 2026-12-03 — **первый полный живой цикл** (issue #13, run `47077706220` → publish `47129304563`): agent success (kimi отсеян preflight 503; mistral/glm убиты watchdog'ом простоя — 1215.6s/1217.8s > 1200s; nemotron завершил задачу), guard+verify ok, `external/verify=success`, PR #10 замержен, post-deploy gate прошёл (deployment на merge SHA `3230dcc` + verify-live), issue закрыта `harness:done`, live URL отдаёт собранный dist без source-only HTML. CV60–CV62, CV66, CV67 переведены в OK; CV63 остаётся PARTIAL (pinned-образ без stream-json, живой путь legacy `-z`).
- 2026-12-04 — добавлены CV84–CV89: coverage Done when (P2.5), живая канарейка revert (P2.4), режимы памяти и `memory_mode` (P1.3), дедуп полного вердикта тест-юзера, evidence в no-PR финале. Уточнение по CV57: фактические таймауты маршрутов теперь 3900 с × 5 (общий мягкий бюджет 20400 с), расчёт watchdog см. `docs/architecture.md`.
- 2026-12-04 (вечер) — CV90/CV91: живой прогон `lab issue-16` вскрыл разрыв «агент не знает требований профилей» и смену формата `--verify-json`; оба закрыты с регрессиями (core 284, work 194, manage 108 тестов). A5-баги bootstrap (issue в target, пустой репо) — см. план A5.
- 2026-12-05 — CV92: ретрай `lab issue-16` дошёл до PR `harness-lab#2`, но external/verify упал на чат-наследии smoke (обязательные `textarea/input/button` + непустой `#root`). Критерий обобщён до «воспринимаемого контента», регрессии с реальным Chromium (`verify@fe8268d`); ретрай run `47512937843`.
- 2026-12-05 — CV93/CV94/CV95/CV96/CV97: state-only финал lab issue-16 вскрыл три живых бага publish (потеря накопленного кода, stale external/verify в обе стороны, зависание deployment gate до revert после первого merge) + squash-merge не распознавался как «слито»; все закрыты регрессиями (`core@3ca20b0` и далее). PR `harness-lab#7` смержен вживую (run `47517648681`, merge sha `5711c924af`), publish `47555323710` закрыл core#16 `harness:done`. Создан `AGENTS.md` для агентов workspace: субагенты только NVIDIA (Mistral Large 4, MiniMax M3.1 Flash, Kimi K3.1 Pro, GLM 5.3 Flash).
- 2026-12-05 — A5 закрыт вживую: core#16 → PR `harness-lab#7` merged (run `47517648681`) → scaffold PR #8/#10 → деплой run `47560578054` success → live URL отдаёт dist → `verify-live` run `47560905043` success. Живые находки Pages: сайт создаётся самим workflow (configure-pages enablement), но `build_type=workflow` для такого сайта выставляется разовым PAT владельца — App и GITHUB_TOKEN на /pages для него дают 403 (runs `47560168121`, `47558712228`); PUT-шаг из scaffold-шаблона убран (`core@41827b0`). CV90/CV93/CV94 → OK.
