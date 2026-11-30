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

1. `core/dispatch` (cron 15m или manual):
   - проверяет `HARNESS_PAUSED` (если `true` — выход без обработки issue);
   - не запускает второй прогон, если есть `harness:active`;
   - берёт старейший `harness:task` или `harness:continue`, ставит `harness:active`;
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
   - multi-run: `finished=false` → `harness:continue` ожидание следующего прогона;
   - dry-run: PR без merge (`force_merge=true` обходит);
   - kernel core: PR + `harness:needs-approval`, без merge;
   - иначе wait CI -> squash merge -> post-merge verify;
   - ошибка: revert PR + issue + `harness:failed`; две подряд -> `harness:blocked`
     и `HARNESS_PAUSED=true`; ветка `-continue` при ошибке не удаляется.
5. `core/resume` снимает pause, сбрасывает failures и возвращает blocked -> task.

## Модели

Chain в `work/scripts/model_chain.json` (все NVIDIA через NIM, один ключ `NVIDIA_API_KEY`):

1. `z-ai/glm-5.3-flash` — primary, маршрут `glm-5.3-flash-nvidia`, 2400 с.
2. `nvidia/nemotron-3-ultra-550b-a55b` — fallback, маршрут `nemotron-ultra-nvidia`, 1800 с.
3. `nvidia/nemotron-3.5-super-vl-120b-a12b` — fallback, маршрут `nemotron-super-vl-nvidia`, 1200 с.

`validate_chain()` разрешает только эти три NVIDIA-модели. Точные ID подставляются
в prompt агента: если код задачи использует модель харнеса, он обязан взять
строку отсюда, а не придуманный вариант.

## Живой статус задачи

`<!-- harness-progress v1 -->` — один обновляемый комментарий в issue, который
показывает текущий этап конвейера (очередь → dispatch → агент → патч → verify →
PR → внешняя проверка → merge → итог). Обновляется dispatch'ом, work/notify и
core/publish; детали короткие и проходят редукцию секретов. State-комментарий
`<!-- harness-state v1 -->` по-прежнему отдельный — это план итераций.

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
