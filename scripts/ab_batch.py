#!/usr/bin/env python3
"""P1.4: последовательный A/B-батч памяти (baseline vs retrieved) через Actions.

Запускает пары `harness-core` issues против `work / agent` строго
последовательно: baseline agent → publish dry-run → retrieved agent →
publish dry-run. GitHub Actions сам ничего не ждёт и не сравнивает — этот
скрипт держит весь цикл: dispatch, ожидание run, publish, сбор метрик,
запись `ab_batch_report.json`.

Переменные окружения (сохраняются и восстанавливаются в finally, даже при
ошибке — старые значения не затираются безвозвратно):

- ``HARNESS_DRY_RUN`` в issue-репозитории (harness-core): ``true`` по умолчанию
  (publish создаёт PR без merge); ``--no-dry-run`` выставляет ``false``;
- ``HERMES_DISABLED_ROUTES`` в work-репозитории (harness-work): все маршруты
  из цепочки, кроме ``--model-route`` (pin одной модели на пару).

Идемпотентность: отчёт (``--report``) перечитывается перед стартом; пары со
статусом ``done`` пропускаются целиком, режимы (baseline/retrieved) со статусом
``success`` внутри недоделанной пары не перезапускаются. Перезапуск не
дублирует прогоны.

Остановка батча (fail-fast): любой failed agent-run останавливает батч;
429/перегруз/квота провайдера распознаются по meta.json артефакта и дают
статус ``provider_error``. Ни одна неудавшаяся пара не считается выполненной.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.common import GitHub, HarnessError, load_target  # noqa: E402
from scripts.usage import aggregate  # noqa: E402

DRY_RUN_VAR = "HARNESS_DRY_RUN"
PIN_VAR = "HERMES_DISABLED_ROUTES"
MODES = ("baseline", "retrieved")

# Копия work/scripts/model_chain.json на 2026-12-11. Используется только если
# живой список не прочитался из work-репо; pin не должен молча сузиться.
DEFAULT_CHAIN = (
    "kimi-k31-pro-nvidia",
    "glm-5.3-flash-nvidia",
    "minimax-m3.1-flash-nvidia",
    "inkling-2-small-nvidia",
    "mistral-large-4-nvidia",
    "nemotron-super-vl-nvidia",
)

AGENT_WORKFLOW = "agent.yml"
PUBLISH_WORKFLOW = "publish.yml"
PREFLIGHT_WORKFLOW = "check-models.yml"
ARTIFACT_NAME = "harness-output"

PROVIDER_ERROR_RE = re.compile(
    r"(429|rate[ _-]?limit|too many requests|overloaded|quota|capacity)",
    re.IGNORECASE,
)


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log(message: str) -> None:
    print(f"[ab-batch] {message}", flush=True)


# ---------------------------------------------------------------- pairs
def parse_pairs_spec(spec: str) -> list[dict[str, Any]]:
    """`pair11=46:47,pair12=70:71` → [{pair, baseline, retrieved}, ...]."""
    pairs: list[dict[str, Any]] = []
    for chunk in spec.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)=(\d+):(\d+)", chunk)
        if not match:
            raise HarnessError(f"некорректная пара {chunk!r}: ожидается pairN=BASELINE:RETRIEVED, напр. pair11=46:47")
        name, baseline, retrieved = match.groups()
        pairs.append({"pair": name, "baseline": int(baseline), "retrieved": int(retrieved)})
    if not pairs:
        raise HarnessError("пустой список пар")
    return pairs


def load_pairs_file(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Прочитать манифест (YAML или JSON) → (pairs, defaults)."""
    text = path.read_text(encoding="utf-8")
    data: Any
    if path.suffix == ".json" or text.lstrip().startswith(("{", "[")):
        data = json.loads(text)
    else:
        try:
            import yaml
        except ImportError as exc:  # pragma: no cover
            raise HarnessError("для YAML-манифеста нужен pyyaml (pip install -r requirements.txt)") from exc
        data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise HarnessError(f"манифест {path}: ожидается mapping верхнего уровня")
    raw_pairs = data.get("pairs")
    if isinstance(raw_pairs, str):
        pairs = parse_pairs_spec(raw_pairs)
    elif isinstance(raw_pairs, list):
        pairs = []
        for item in raw_pairs:
            if not isinstance(item, dict):
                raise HarnessError(f"манифест {path}: элемент pairs должен быть mapping, есть {item!r}")
            try:
                pairs.append({
                    "pair": str(item["pair"]),
                    "baseline": int(item["baseline"]),
                    "retrieved": int(item["retrieved"]),
                })
            except (KeyError, TypeError, ValueError) as exc:
                raise HarnessError(f"манифест {path}: пара должна иметь pair/baseline/retrieved: {item!r}") from exc
    else:
        raise HarnessError(f"манифест {path}: нет ключа pairs (строка или список)")
    if not pairs:
        raise HarnessError(f"манифест {path}: пустой список pairs")
    defaults = {k: v for k, v in data.items() if k != "pairs"}
    return pairs, defaults


def disabled_routes(chain: list[str] | tuple[str, ...], pinned: str) -> str:
    """HERMES_DISABLED_ROUTES для pin: все маршруты кроме pinned."""
    if pinned not in chain:
        raise HarnessError(
            f"model-route {pinned!r} нет в цепочке ({', '.join(chain)}); pin невозможен"
        )
    return ",".join(route for route in chain if route != pinned) or "none"


# ---------------------------------------------------------------- report
def load_report(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"version": 1, "pairs": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "pairs": []}
    if not isinstance(data, dict) or not isinstance(data.get("pairs"), list):
        return {"version": 1, "pairs": []}
    return data


def write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def pair_entry(report: dict[str, Any], name: str) -> dict[str, Any] | None:
    for entry in report.get("pairs") or []:
        if entry.get("pair") == name:
            return entry
    return None


# ---------------------------------------------------------------- runner
class Batch:
    def __init__(self, api: GitHub, config: dict[str, Any]) -> None:
        self.api = api
        self.cfg = config
        self.report_path = Path(config["report"])
        self.report = load_report(self.report_path)
        self.report.update({
            "version": 1,
            "target": config["target"],
            "model_route": config["model_route"],
            "dry_run": bool(config["dry_run"]),
        })
        self._saved_vars: list[tuple[str, str, str | None]] = []
        self._default_branch_cache: dict[str, str] = {}
        self.status = "completed"

    # ---- переменные окружения (save/restore) --------------------------
    def _set_var(self, repo: str, name: str, value: str) -> None:
        old = self.api.get_variable(repo, name)
        self._saved_vars.append((repo, name, old))
        self.api.set_variable(repo, name, value)
        log(f"{repo}: {name}={value!r} (было {old!r})")

    def save_and_set_variables(self) -> None:
        dry_value = "true" if self.cfg["dry_run"] else "false"
        pin_value = disabled_routes(self.cfg["chain"], self.cfg["model_route"])
        # Сначала читаем оба старых значения, потом пишем — чтобы не оставить
        # половину применённым при ошибке чтения.
        self._set_var(self.cfg["issue_repo"], DRY_RUN_VAR, dry_value)
        self._set_var(self.cfg["work_repo"], PIN_VAR, pin_value)

    def restore_variables(self) -> None:
        for repo, name, old in reversed(self._saved_vars):
            try:
                if old is None:
                    self.api.delete_variable(repo, name)
                    log(f"{repo}: {name} удалена (не было до батча)")
                else:
                    self.api.set_variable(repo, name, old)
                    log(f"{repo}: {name} восстановлена в {old!r}")
            except HarnessError as exc:
                log(f"WARN: не удалось восстановить {name} в {repo}: {exc}")
        self._saved_vars.clear()

    # ---- workflow runs ------------------------------------------------
    def _list_runs(self, repo: str, workflow: str) -> list[dict[str, Any]]:
        data = self.api.get(
            f"/repos/{repo}/actions/workflows/{quote(workflow, safe='')}/runs"
            "?event=workflow_dispatch&per_page=20"
        ) or {}
        runs = data.get("workflow_runs") if isinstance(data, dict) else []
        return [r for r in runs or [] if isinstance(r, dict)]

    def dispatch_and_wait(
        self,
        repo: str,
        workflow: str,
        inputs: dict[str, Any],
        *,
        timeout: int,
        label: str,
    ) -> dict[str, Any]:
        known = {int(r["id"]) for r in self._list_runs(repo, workflow) if r.get("id")}
        self.api.dispatch_workflow(repo, workflow, self._default_branch(repo), inputs)
        deadline = time.monotonic() + timeout
        run_id = None
        while time.monotonic() < deadline:
            for run in self._list_runs(repo, workflow):
                rid = run.get("id")
                if rid and int(rid) not in known:
                    created = str(run.get("created_at") or "")
                    # created_at не сравниваем строго: id не было в known — наш.
                    run_id = int(rid)
                    break
            if run_id is not None:
                break
            time.sleep(self.cfg["poll_interval"])
        if run_id is None:
            raise HarnessError(f"{label}: run не появился в {repo}/{workflow} за {timeout}s после dispatch")
        log(f"{label}: run {run_id}")
        while time.monotonic() < deadline:
            run = self.api.get_workflow_run(repo, run_id)
            if str(run.get("status")) == "completed":
                run["id"] = int(run.get("id") or run_id)
                return run
            time.sleep(self.cfg["poll_interval"])
        raise HarnessError(f"{label}: run {run_id} не завершился за {timeout}s")

    def _default_branch(self, repo: str) -> str:
        if repo not in self._default_branch_cache:
            self._default_branch_cache[repo] = self.api.default_branch(repo)
        return self._default_branch_cache[repo]

    # ---- preflight -----------------------------------------------------
    def preflight(self) -> bool:
        log(f"preflight: {self.cfg['model_route']} через work/check-models")
        try:
            run = self.dispatch_and_wait(
                self.cfg["work_repo"],
                PREFLIGHT_WORKFLOW,
                {"mode": "preflight", "route": self.cfg["model_route"]},
                timeout=self.cfg["preflight_timeout"],
                label="preflight",
            )
        except HarnessError as exc:
            log(f"preflight не завершился: {exc}")
            return False
        conclusion = str(run.get("conclusion") or "")
        if conclusion != "success":
            log(f"preflight FAILED (conclusion={conclusion}) — батч не стартует")
            return False
        log("preflight OK")
        return True

    # ---- метрики из артефакта ------------------------------------------
    def collect_metrics(self, run_id: int) -> dict[str, Any]:
        metrics: dict[str, Any] = {
            "attempts": None,
            "wall_s": None,
            "cost_usd": None,
            "lessons": None,
            "meta_status": None,
            "provider_error": False,
            "error": None,
        }
        import tempfile

        with tempfile.TemporaryDirectory(prefix=f"ab-run-{run_id}-") as tmp:
            dest = Path(tmp) / "harness-output"
            try:
                self.api.download_artifact_named(self.cfg["work_repo"], run_id, ARTIFACT_NAME, dest)
            except Exception as exc:  # noqa: BLE001 — артефакта может не быть
                metrics["error"] = f"artifact: {exc}"
                return metrics
            meta_path = dest / "meta.json"
            meta: dict[str, Any] = {}
            if meta_path.exists():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    metrics["error"] = "artifact: meta.json не парсится"
            if meta:
                attempts = [a for a in meta.get("attempts") or [] if a.get("kind") != "preflight"]
                metrics["attempts"] = len(attempts)
                route_time = sum(float(a.get("duration_s") or 0) for a in attempts)
                metrics["wall_s"] = round(route_time, 1) if route_time else None
                metrics["meta_status"] = meta.get("status")
                blob = json.dumps(meta, ensure_ascii=False)
                if PROVIDER_ERROR_RE.search(blob):
                    metrics["provider_error"] = True
                if meta.get("error"):
                    metrics["error"] = str(meta["error"])[:500]
            memory_path = dest / "memory.json"
            if memory_path.exists():
                try:
                    memory = json.loads(memory_path.read_text(encoding="utf-8"))
                    metrics["lessons"] = len(memory.get("lesson_ids") or [])
                except json.JSONDecodeError:
                    pass
            totals = aggregate(dest).get("totals") or {}
            metrics["cost_usd"] = round(float(totals.get("estimated_cost_usd") or 0.0), 6)
        return metrics

    # ---- один прогон agent + publish -----------------------------------
    def find_pr(self, target_repo: str, branch: str) -> int | None:
        for state in ("open", "all"):
            for pr in self.api.list_pulls(target_repo, state=state, base=self._default_branch(target_repo)):
                head = str((pr.get("head") or {}).get("ref") or "")
                if head == branch or head.endswith(f":{branch}"):
                    return int(pr["number"])
        return None

    def run_mode(self, pair: dict[str, Any], mode: str, issue: int, base_sha: str, entry: dict[str, Any]) -> dict[str, Any]:
        target_repo = self.cfg["target_repo"]
        result = entry.get(mode) or {}
        if result.get("status") == "success" and result.get("run_id"):
            log(f"{pair['pair']}/{mode}: уже успешно (issue #{issue}, run {result['run_id']}) — пропуск")
            return result
        log(f"{pair['pair']}/{mode}: issue #{issue}, base {base_sha[:12]}")
        run = self.dispatch_and_wait(
            self.cfg["work_repo"],
            AGENT_WORKFLOW,
            {
                "target": self.cfg["target"],
                "issue": issue,
                "base_sha": base_sha,
                "issue_repo": self.cfg["issue_repo"],
                "target_repo": target_repo,
                "memory_mode": mode,
                "key_slot": "",
            },
            timeout=self.cfg["run_timeout"],
            label=f"{pair['pair']}/{mode} agent",
        )
        run_id = int(run["id"])
        conclusion = str(run.get("conclusion") or "")
        created = str(run.get("created_at") or "")
        updated = str(run.get("updated_at") or "")
        metrics = self.collect_metrics(run_id)
        if metrics.get("wall_s") is None and created and updated:
            try:
                t0 = datetime.fromisoformat(created.replace("Z", "+00:00"))
                t1 = datetime.fromisoformat(updated.replace("Z", "+00:00"))
                metrics["wall_s"] = round((t1 - t0).total_seconds(), 1)
            except ValueError:
                pass
        result = {
            "issue": issue,
            "run_id": run_id,
            "conclusion": conclusion,
            "attempts": metrics.get("attempts"),
            "wall_s": metrics.get("wall_s"),
            "cost_usd": metrics.get("cost_usd"),
            "lessons": metrics.get("lessons"),
        }
        if metrics.get("error"):
            result["artifact_error"] = metrics["error"]
        if conclusion != "success":
            result["status"] = "provider_error" if metrics.get("provider_error") else "failed"
            result["error"] = metrics.get("error") or f"agent run conclusion={conclusion}"
            entry[mode] = result
            return result
        # publish dry-run
        publish_run = self.dispatch_and_wait(
            self.cfg["issue_repo"],
            PUBLISH_WORKFLOW,
            {
                "target": self.cfg["target"],
                "issue": issue,
                "run_id": str(run_id),
                "work_repo": self.cfg["work_repo"],
                "force_merge": "false",
            },
            timeout=self.cfg["publish_timeout"],
            label=f"{pair['pair']}/{mode} publish",
        )
        publish_conclusion = str(publish_run.get("conclusion") or "")
        result["publish_run_id"] = int(publish_run["id"])
        result["publish_conclusion"] = publish_conclusion
        if publish_conclusion != "success":
            result["status"] = "failed"
            result["error"] = f"publish run conclusion={publish_conclusion}"
            entry[mode] = result
            return result
        pr = self.find_pr(target_repo, f"harness/issue-{issue}-{run_id}")
        result["pr"] = pr
        result["status"] = "success"
        result["error"] = None
        entry[mode] = result
        return result

    # ---- главный цикл ---------------------------------------------------
    def run(self) -> dict[str, Any]:
        self.report["started_at"] = utcnow()
        self.report.setdefault("pairs", [])
        processed = 0
        stopped_by_limit = False
        failed_pair = False
        try:
            if not self.cfg.get("skip_preflight"):
                if not self.preflight():
                    self.status = "preflight_failed"
            if self.status != "preflight_failed":
                self.save_and_set_variables()
                for pair in self.cfg["pairs"]:
                    if self.cfg["max_pairs"] is not None and processed >= self.cfg["max_pairs"]:
                        log(f"--max-pairs {self.cfg['max_pairs']} достигнут — стоп")
                        stopped_by_limit = True
                        break
                    entry = pair_entry(self.report, pair["pair"])
                    if entry is None:
                        entry = {"pair": pair["pair"], "baseline": None, "retrieved": None, "status": "pending"}
                        self.report["pairs"].append(entry)
                    if entry.get("status") == "done":
                        log(f"{pair['pair']}: уже done в отчёте — пропуск")
                        continue
                    processed += 1
                    # base_sha — текущий main target'а на старте пары (общий для обоих режимов)
                    target_repo = self.cfg["target_repo"]
                    base_sha = entry.get("base_sha") or self.api.branch_sha(
                        target_repo, self._default_branch(target_repo)
                    )
                    entry["base_sha"] = base_sha
                    self._flush()
                    failed = None
                    for mode in MODES:
                        result = self.run_mode(pair, mode, int(pair[mode]), base_sha, entry)
                        entry[mode] = result
                        if result.get("status") != "success":
                            failed = result
                            break
                        self._flush()
                    if failed:
                        entry["status"] = "provider_error" if failed.get("status") == "provider_error" else "failed"
                        entry["error"] = failed.get("error")
                        self.status = entry["status"]
                        failed_pair = True
                        self._flush()
                        log(f"{pair['pair']}: {entry['status']} — батч остановлен (пара не засчитана)")
                        break
                    entry["status"] = "done"
                    entry["error"] = None
                    self._flush()
                    log(f"{pair['pair']}: done")
                if not failed_pair:
                    if stopped_by_limit:
                        self.status = "partial"
                    elif all(e.get("status") == "done" for e in self.report["pairs"]):
                        self.status = "completed"
                    else:
                        self.status = "partial"
        except HarnessError as exc:
            self.status = "failed"
            self.report["error"] = str(exc)
            log(f"ошибка: {exc}")
        except Exception as exc:  # noqa: BLE001 — restore в finally обязан выполниться
            self.status = "failed"
            self.report["error"] = f"unexpected: {exc}"
            log(f"непредвиденная ошибка: {exc}")
        finally:
            try:
                self.restore_variables()
            except Exception as exc:  # noqa: BLE001 — restore не должен маскировать исходную ошибку
                log(f"WARN: restore variables: {exc}")
                self.report.setdefault("warnings", []).append(f"restore: {exc}")
            self.report["status"] = self.status
            self.report["finished_at"] = utcnow()
            self._flush()
        return self.report

    def _flush(self) -> None:
        self.report["status"] = self.status
        write_report(self.report_path, self.report)

def build_config(args: argparse.Namespace) -> dict[str, Any]:
    manifest: dict[str, Any] = {}
    if args.pairs_file:
        pairs, manifest = load_pairs_file(Path(args.pairs_file))
    elif args.pairs:
        pairs = parse_pairs_spec(args.pairs)
    else:
        default_manifest = Path(__file__).with_name("ab_batch.yml")
        if default_manifest.exists():
            pairs, manifest = load_pairs_file(default_manifest)
        else:
            raise HarnessError("нужны --pairs или --pairs-file (scripts/ab_batch.yml не найден)")

    target = args.target or manifest.get("target") or "fain"
    model_route = args.model_route or manifest.get("model_route")
    if not model_route:
        raise HarnessError("нужен --model-route (или model_route в манифесте)")
    issue_repo = (
        args.issue_repo
        or manifest.get("issue_repo")
        or os.environ.get("HARNESS_CORE_REPO", "").strip()
        or os.environ.get("GITHUB_REPOSITORY", "").strip()
    )
    if not issue_repo:
        raise HarnessError("issue repo не задан: --issue-repo, model в манифесте или env HARNESS_CORE_REPO/GITHUB_REPOSITORY")
    owner = issue_repo.split("/", 1)[0]
    work_repo = args.work_repo or manifest.get("work_repo") or os.environ.get("WORK_REPO", "").strip() or f"{owner}/harness-work"
    target_manifest = load_target(target)
    target_repo = target_manifest["repo"]

    chain: list[str] = list(DEFAULT_CHAIN)
    if args.routes:
        chain = [r.strip() for r in args.routes.split(",") if r.strip()]
    elif manifest.get("routes"):
        chain = [str(r) for r in manifest["routes"]]

    return {
        "pairs": pairs,
        "target": target,
        "target_repo": target_repo,
        "issue_repo": issue_repo,
        "work_repo": work_repo,
        "model_route": model_route,
        "chain": chain,
        "dry_run": bool(args.dry_run),
        "max_pairs": args.max_pairs,
        "report": args.report,
        "poll_interval": args.poll_interval,
        "run_timeout": args.run_timeout,
        "publish_timeout": args.publish_timeout,
        "preflight_timeout": args.preflight_timeout,
        "skip_preflight": bool(args.skip_preflight),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", help="пары: 'pair11=46:47,pair12=70:71'")
    parser.add_argument("--pairs-file", help="YAML/JSON манифест (см. scripts/ab_batch.yml)")
    parser.add_argument("--target", default=None, help="alias target'а (по умолчанию fain)")
    parser.add_argument("--model-route", default=None, help="маршрут модели для pin, напр. glm-5.3-flash-nvidia")
    parser.add_argument("--issue-repo", default=None, help="owner/harness-core (env HARNESS_CORE_REPO/GITHUB_REPOSITORY)")
    parser.add_argument("--work-repo", default=None, help="owner/harness-work (по умолчанию <owner>/harness-work)")
    parser.add_argument("--routes", default=None, help="цепочка маршрутов через запятую (по умолчанию встроенная копия model_chain.json)")
    parser.add_argument("--dry-run", dest="dry_run", action=argparse.BooleanOptionalAction, default=True,
                        help="HARNESS_DRY_RUN=true на время батча (по умолчанию включён; --no-dry-run выключает)")
    parser.add_argument("--max-pairs", type=int, default=None, help="максимум пар за один запуск")
    parser.add_argument("--report", default="ab_batch_report.json", help="путь к отчёту (по умолчанию ./ab_batch_report.json)")
    parser.add_argument("--poll-interval", type=int, default=30)
    parser.add_argument("--run-timeout", type=int, default=7200, help="таймаут одного agent run, сек")
    parser.add_argument("--publish-timeout", type=int, default=1800)
    parser.add_argument("--preflight-timeout", type=int, default=900)
    parser.add_argument("--skip-preflight", action="store_true", help="не гонять work/check-models перед батчем")
    args = parser.parse_args(argv)

    try:
        config = build_config(args)
    except HarnessError as exc:
        print(f"ошибка: {exc}", file=sys.stderr)
        return 2

    api = GitHub()
    batch = Batch(api, config)
    report = batch.run()
    print(json.dumps({"status": report.get("status"), "report": str(batch.report_path)}, ensure_ascii=False))
    return 0 if report.get("status") in {"completed", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
