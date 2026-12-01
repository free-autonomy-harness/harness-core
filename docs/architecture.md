# Architecture

Один issue = одна многошаговая задача: до 7 прогонов агента, состояние между
ними хранится в комментарии `<!-- harness-state v1 -->`, а накопленный код —
в ветке `harness/issue-N-continue`. Каждая итерация с изменениями даёт свой PR.

## Роли

- `work` — Hermes worker. Read-only checkout target, патч как artifact. GitHub-токен
  в контейнер не передаётся; контейнер получает только ключ выбранного маршрута.
- `core` — диспетчер, guard/verify, PR, merge, revert. Единственный репозиторий
  с write/merge.
- target (`sandbox`, позже проектные repos) — код, который меняет агент.

## Цепочка

1. `core/dispatch` (cron 15m, manual, `issues:labeled` для task/continue/publish
   или доверенная команда `/harness …` в issue):
   - проверяет `HARNESS_PAUSED` (если `true` — выход без обработки issue);
   - не запускает второй прогон, если есть `harness:active`;
   - берёт старейший `harness:task` или `harness:continue`, ставит `harness:active`;
   - явный retry лейблом `harness:task` снимает `harness:failed`, но не обходит
     `harness:blocked`; обычная ошибка оставляет только `harness:failed`, без
     неоднозначной пары queue-label + failed;
   - для continue берёт base SHA ветки `harness/issue-N-continue`, иначе
     `harness/issue-N` / `main`;
   - читает `targets/<alias>.yml`, dispatch `work/agent`.
2. `work/agent`:
   - checkout target на base SHA с `persist-credentials: false`;
   - host забирает title/body issue, последний state-комментарий, точные ID
     моделей из `model_chain.json` и команды verify из манифеста, затем рендерит prompt;
   - `run_chain.py` по очереди запускает Hermes в Docker для каждого маршрута;
   - workspace сбрасывается перед попыткой; ключ передаётся только в свой контейнер;
   - `node_modules/`, `dist/`, `build/`, `coverage/` исключаются при сборке патча;
   - патч прогоняет verify-команды манифеста до того, как маршрут считается успешным;
   - успешный патч собирается в чистом worktree на base SHA;
   - artifact `harness-output` (`meta.json`, `patch.diff`, `usage*.json`, логи).
3. `work/notify` (workflow_run):
   - скачивает `meta.json`;
   - dispatch `core/publish` с target/issue/run_id.
4. `core/publish`:

   - скачивает artifact из `work` по `actions/download-artifact` (cross-repo token);
   - чистый clone target на base SHA;
   - `git apply --index --binary`;
   - guard (пути, сгенерированные каталоги, клиентские секреты, режимы, binary,
     размеры, labels, gitleaks);
   - verify (команды манифеста в отдельной копии дерева);
   - commit + push ветки (`-continue` для итераций), PR, status `harness/verify`;
   - при `require_external_verify` и заданном `HARNESS_VERIFY_REPO` dispatch'ит
     `harness-verify`; тот применяет патч к `base_sha` и ставит `external/verify`
     на head PR — без него merge не произойдёт;
   - state итерации публикуется комментарием всегда, включая `finished=true`;
   - multi-run: `finished=false` → поставить `harness:continue`, завершить cleanup
     active/task/failed и после записи state/progress явно dispatch'ить следующий
     `core/dispatch`. Ранний label-event видит active и выходит, поэтому следующий
     прогон не стартует до готовности state; cron остаётся резервным wake-up;
   - dry-run: PR без merge (`force_merge=true` обходит);
   - kernel core: PR + `harness:needs-approval`, без merge;
   - иначе wait CI -> squash merge -> post-merge verify;
   - ошибка: revert PR + issue + `harness:failed`; две подряд -> `harness:blocked`
     и `HARNESS_PAUSED=true`; ветка `-continue` при ошибке не удаляется.
5. `core/resume` снимает pause, сбрасывает failures и возвращает failed/blocked в
   task/continue по сохранённому state, затем явно будит dispatch.

## Модели и watchdog

Актуальные ID и порядок chain находятся в `work/scripts/model_chain.json`. Для
расчёта core watchdog используются пять маршрутов (MiniMax — между GLM и Nemotron):

| Маршрут | Model call timeout |
|---|---:|
| Kimi K3.1 Pro | 7200 с |
| Mistral Large 4 | 5400 с |
| GLM 5.3 Flash | 3600 с |
| MiniMax M3.1 Flash | 3600 с |
| Nemotron Super VL 120B A12B | 3600 с |

Перед каждым основным вызовом выполняется отдельный `2+2` preflight с жёстким
лимитом 300 секунд; failed/empty/timeout пропускает модель без запуска Hermes.
После failed main-route накопленные правки не сбрасываются: следующая модель
получает workspace, `harness-state` и ограниченный redacted handoff. Сабагенты
читают тот же `model_chain.json` и идут в том же порядке fallback, но используют
таймаут конкретного subagent-запроса, а не многочасовой main timeout.

Сумма model calls — 390 минут; пять preflight по 300 секунд добавляют 25 минут,
итого **415 минут до setup/verify**. GitHub-hosted job принудительно ограничен
360 минутами, поэтому `work/notify` обязан очистить `harness:active` и при таком
принудительном завершении. Core watchdog по умолчанию равен **450 минутам** и
служит резервом на потерянный notify, а не способом продлить GitHub job. Запас
35 минут сверх теоретических 415 покрывает setup/verify; при изменении chain или
общего timeout work согласуйте repo variable `WATCHDOG_MINUTES` в core.

## Живой статус задачи

`<!-- harness-progress v1 -->` — один обновляемый комментарий в issue, который
показывает текущий этап конвейера (очередь → dispatch → агент → патч → verify →
PR → внешняя проверка → merge → итог). Обновляется dispatch'ом, work/notify и
core/publish; детали короткие и проходят редукцию секретов. Каждый upsert ставит
`heartbeat_at`; `core/health` обновляет тот же комментарий для активного агента.
State-комментарий `<!-- harness-state v1 -->` по-прежнему отдельный — это план
итераций; краткая summary между `harness-summary`-маркерами живёт в теле issue.
Оба state-upsert выполняются через одну реализацию и не подписаны на
`issues:edited`, поэтому обновление summary не создаёт цикл запусков.

## Границы

- Патч применяется в чистый clone на base SHA; рабочее дерево агента копируется
  без `.git`.
- `guard/`, `verify/`, `publish/`, `.github/`, `targets/`, dispatch/publish scripts,
  `scripts/common.py` — kernel core: PR + ручной approve.
- Остальной core (docs, tests, helpers) может мержиться автоматически.
- Verify всегда берёт манифест из base-версии core, не из патча.

## Dry-run

`HARNESS_DRY_RUN=true` (repo variable core) доводит прогон до PR и status, но не
мержит и не закрывает issue. Используется в phase 0.
