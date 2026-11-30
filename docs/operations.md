# Operations

## Живой статус в issue

В каждой issue с задачей бот ведёт **один** комментарий с маркером
`<!-- harness-progress v1 -->` и обновляет его на месте:

```
Issue в очереди → Диспетчер → work/agent → Агент и модель →
Патч и guard → Проверки target → Pull request → Внешняя проверка → Merge → Итог
```

Каждый шаг имеет состояние `pending / running / done / failed / skipped` и
короткую деталь (base SHA, маршрут, модель, номер PR, итог проверок).
Комментарий создаётся dispatcher'ом, обновляется `work/agent`, `work/notify` и
`core/publish`. Старый state-комментарий `<!-- harness-state v1 -->` остаётся
отдельно — он используется как план следующей итерации.

## Ежедневно

- Проверить `harness:blocked` и `HARNESS_PAUSED`.
- Посмотреть `core / selftest` и `work / check-models`.
- Проверить usage/стоимость: `python scripts/usage.py --dir <artifact>`.
- Убедиться, что dispatch не пропускает cron (история `core / dispatch`).

## Ручные workflow

| Workflow | Когда |
|---|---|
| `core / dispatch` | запустить очередь вне cron |
| `core / publish` | повторить публикацию artifact (target, issue, run_id, work_repo, при необходимости `force_merge=true`) |
| `core / resume` | снять pause, сбросить failures, вернуть открытые blocked в очередь |
| `core / selftest` | тесты, config check, guard dry-run |
| `work / check-models` | smoke трёх маршрутов |
| `external / verify` (в `harness-verify`) | вручную перепроверить патч; нужен target, target_repo, work_repo, run_id, head_sha |

Повтор publish вручную (UI: Actions → `core / publish` → Run workflow,
`force_merge=true` обходит `HARNESS_DRY_RUN`):

```bash
GH_TOKEN=... python scripts/notify.py \
  --repo OWNER/harness-core \
  --target sandbox --issue 12 --run-id 123456789 \
  --work-repo OWNER/harness-work
```

Для многошаговой задачи лейбл `harness:publish` **не подходит**: он ищет ветку
`harness/issue-N-<run_id>`, а continue-задача живёт в `harness/issue-N-continue`.
Используйте ручной `core / publish` с известным run_id из `work/agent`.

## Инциденты

| Симптом | Действие |
|---|---|
| Вторая ошибка подряд | issue -> `harness:blocked`, `HARNESS_PAUSED=true`; разобрать лог, затем `core / resume` |
| Post-merge verify упал | auto-revert PR + issue; проверить target и manifest |
| Revert не удался | harness ставит pause; вручную откатить main и разобрать |
| Модель 429/5xx | wrapper идёт по chain; проверить `work / check-models` |
| Все маршруты упали | issue `harness:failed`; смотреть `route-*.log` в artifact |
| Guard отклонил патч | issue `harness:failed`; при необходимости добавить `allow-tests`/`allow-deps` |
| Guard: только `requires label …` | issue `harness:needs-labels`; добавить лейбл и повторить `core / publish` с тем же `run_id` (счётчик ошибок не растёт). Для sandbox лейблы `allow-deps`/`allow-assets` выставляются автоматически из манифеста — вручную не нужны |
| Сводка прошлого прогона пропала после рестарта | в issue есть отдельный комментарий `<!-- harness-run-ledger v1 -->`: `core / dispatch` дописывает туда резюме перед сбросом stage-ов |
| Guard: `node_modules`/`dist`/client secret | агент вёл сгенерированные файлы или ключ в бандл; переписать задачу/промпт, повторить прогон |
| `external / verify` failure | смотреть job в `harness-verify`: токен, `base_sha`, проверки из `verify/checks.yml`; статус не выставлен — PR останется в pending |
| Dispatch молчит при живом `harness:task` | проверить `HARNESS_PAUSED`; снять `core / resume`, затем перевешать лейбл `harness:task` |
| Kernel PR ждёт approve | merge вручную, затем закрыть issue |
| Dry-run PR | проверить diff, перезапустить publish с `force_merge=true` |

## Переменные состояния

- `HARNESS_PAUSED` — `true` останавливает dispatch.
- `HARNESS_FAILURES` — число ошибок подряд; success сбрасывает в 0.
- `HARNESS_DRY_RUN` — `true` запрещает merge.

## Очистка

- Ветки `harness/issue-*` удаляются при ошибке publish, **кроме** `-continue`:
  в ней лежит накопленный патч многошаговой задачи. Успешные ветки можно
  удалять после merge (GitHub делает это автоматически при настройке).
- Artifact `harness-output` хранится 7 дней.
- `HARNESS_PAUSED`/`HARNESS_FAILURES` можно сбросить `core / resume`.

## TODO phase 3

- браузерные проверки «Done when» (сейчас харнес доверяет статическим командам);
- scout;
- cost dashboard;
- multi-target onboarding.
