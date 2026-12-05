# AGENTS.md — инструкция для ИИ-агентов, работающих в этом workspace

Этот файл — для нейросетей, которые разрабатывают и сопровождают
`free-autonomy-harness` **здесь, в OpenCode** (не для model chain внутри
`work/`, см. ниже «Что не сюда»).

## Раскладка workspace

| Путь | Что |
|---|---|
| `core/` | диспетчер, guard/verify, publish/merge/revert, scaffold, plans, `docs/CAPABILITIES.md` |
| `work/` | Hermes worker, `scripts/model_chain.json` (цепочка моделей внутри прогона), тестирующий юзер |
| `verify/` | внешний проверяющий `external / verify` |
| `manage-settings/` | настройки org (protection, Pages, права Admin App), создание репо |
| `sandbox/` | локальная копия первой песочницы |
| `*.md` в корне | симлинки на plans в `core/docs/plan/` (`README.md` → `WORKSPACE.md`) |

Планы — единственный источник истины: `core/docs/plan/WORKSPACE.md`,
`HARNESS_RECOVERY_AND_MEMORY_PLAN.md`, `HARNESS2_RECURSION_PLAN.md`.
Статусы в планах: `[x]` сделано и подтверждено вживую, `[~]` код есть, но без
живой проверки, `[ ]` не сделано.

## Субагенты (subagent)

Вызывайте субагентов для параллельной/исследовательской работы — **все модели
только от NVIDIA**:

- Mistral Large 4 — `nvidia/mistralai/mistral-large-4-1t-a52b`
- MiniMax M3.1 Flash — `nvidia/minimaxai/minimax-m3.1-flash`
- Kimi K3.1 Pro — `nvidia/moonshotai/kimi-k3.1-pro`
- GLM — `nvidia/z-ai/glm-5.3-flash` (бывает 429 — тогда fallback на остальные)

Без `model` субагент наследует модель сессии. Не используйте провайдеров вне
NVIDIA (ключи `xerosharc/*` невалидны). Передавайте субагенту полный контекст —
у него свежее состояние.

## Что не сюда

Цепочка моделей **внутри** прогона агента (`work/scripts/model_chain.json`)
— только NVIDIA-маршруты, `timeout_seconds: 3900` на маршрут, бюджет
`HARNESS_CHAIN_BUDGET_SECONDS=20400`. Не трогайте без явной задачи в плане.

## Правила работы

1. **Каждый найденный живой баг закрывается регрессионным тестом** в том же
   изменении, что и фикс.
2. Перед push: полный suite репо (`python3 -m unittest discover -s tests` в
   `core/`, аналогично в `work/`, `verify/`, `manage-settings/`) + `python3
   scripts/check_config.py` в core — зелёные.
3. Новая возможность → новая строка `CVxx` в `core/docs/CAPABILITIES.md`
   (append-only, существующие записи не переписывать) + строка в «Журнале
   изменений». Статусы: `OK` / `PARTIAL` / `LOST` / `PLANNED`.
4. Факты про живые прогоны (run id, PR, статусы) фиксируйте в плане и дневнике
   `harness-core#15`.
5. Задачи harness живут только в `harness-core` с лейблом `target:<alias>`;
   target-репо — только код/PR/SPEC.
6. Проактивно ищите баги («поищи ошибки, чего сидеть»).
7. Документация (README/CAPABILITIES/планы) синхронизирована с фактом: явный
   список «сделано / осталось».
8. Не коммитьте секреты; guard в target-репо это проверяет, в самом harness —
   здравый смысл + `no-client-secrets`.

## Пока ждёшь результатов субагентов / между задачами

Если по плану всё сделано и ты ждёшь отчётов субагентов или живых ранов —
не сиди, а приводи документацию в соответствие факту:

1. Планы (`core/docs/plan/*.md`): статусы `[x]`/`[~]`/`[ ]` по живым фактам
   (run id, PR, merge sha), убирай устаревшие «осталось»/блокеры, дописывай
   найденные живые баги и их фиксы.
2. `core/docs/CAPABILITIES.md`: статусы CVxx (`OK` только если подтверждено
   вживую), новые возможности — новая строка + запись в журнале изменений;
   битые ссылки на файлы чинить сразу.
3. Синхронизируй README/WORKSPACE.md с фактом: явный список
   «сделано / осталось».
4. Дневник `harness-core#15`: краткая запись о прогоне дня (что гнал, что
   нашёл, какие run id).
5. Прogonяй suite перед push (`unittest discover` + `check_config.py`).
6. После каждого такого захода — коммит в `core` с осмысленным сообщением.

То же правило действует, когда задача «вся сделана, ждём внешнего» —
документация не должна ждать.
