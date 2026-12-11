#!/usr/bin/env python3
"""Machine-readable report for a Harness² lab run (`runs/jb/**`).

Scans a `runs/jb` directory produced by `harness2 --bench jb` (+ `harness2-judge`,
`harness2-report`) and emits one JSON document:

    {
      "schema": "harness2-lab-report/v1",
      "status": "success | provider_error | no_score | error",
      "score": <float 0..1 | null>,       # mean of graded rows, null when unscored
      "unscored": <int>,                  # judged rows without a grade
      "wall_s": <float>,                  # wall clock span of the run, best effort
      "domain": "<domain[,domain...]>",
      "task": "<task_id[,task_id...]>",
      "solver_model": "...",
      "judge_model": "...",
      "k": 1,
      "rows": <int>, "graded": <int>,
      "errors": ["...redacted..."],
      "artifacts": {...}
    }

Inputs it understands (all optional, all under `--root`):
  - `**/judged.json`            rows written by `harness2-judge` (score source)
  - `**/summary.json`           per-task sweep summaries (domain/task/errors)
  - `**/config.json`            namespace identity (executor/judge model)
  - `**/judge.log`, `**/*.log`  judge/runner output scanned for failure reasons
  - `**/*.jsonl`                runner trajectories; min/max timestamps -> wall_s
  - `**/report.json`            optional pre-existing report (wall_s/score fallback)

Status semantics:
  success         at least one graded score; `score` is set
  provider_error  no score; runner/provider-side failure (429/quota/auth/5xx/timeout)
  no_score        no score; judge-side failure or missing evidence, with `reason`
                  derived from judge.log / judged rows (429/quota/auth/parse/...) —
                  retryable once the provider recovers
  error           the report itself could not be built (no artifacts / unreadable)

Secrets: any env var whose name contains KEY/TOKEN/SECRET/PASSWORD/CREDENTIAL
(plus HARNESS2_JUDGE_API_KEY / NVIDIA_API_KEY) is redacted *by value* from every
string in the output, and `--redact-file` rewrites a file in place the same way
(used by the lab wrapper on judge.log before it is uploaded as an artifact).

Exit codes: 0 always, unless --strict and status != "success" (then 1); 2 on
unexpected internal failure (with a redacted error document on stdout).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

SCHEMA = "harness2-lab-report/v1"
MAX_ERRORS = 20
MAX_ERROR_LEN = 300
MAX_LOG_SCAN_BYTES = 4 * 1024 * 1024  # per log file

_SECRET_NAME_RE = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL)", re.IGNORECASE)
_SHAPE_RES = [
    re.compile(r"nvapi-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"AIza[A-Za-z0-9_\-]{8,}"),
]

_REASON_PATTERNS = [
    ("429", re.compile(r"(\b429\b|rate[ _-]?limit|too many requests|throttl)", re.I)),
    ("quota", re.compile(r"(quota|resource[ _-]?exhausted|insufficient[^\n]{0,40}(quota|credit|balance|limit)|billing|exceeded[^\n]{0,40}(quota|limit))", re.I)),
    ("auth", re.compile(r"(\b401\b|\b403\b|unauthori[sz]ed|forbidden|authentication|invalid[^\n]{0,30}(api[ _-]?key|token|credential)|api[ _-]?key[^\n]{0,20}(invalid|expired|missing)|permission[ _-]?denied)", re.I)),
    ("parse", re.compile(r"(parse|json[d ]|decode|invalid[^\n]{0,30}(json|response|schema)|schema validation|could not extract)", re.I)),
    ("timeout", re.compile(r"(timed?[ _-]?out|deadline exceeded|timeout)", re.I)),
    ("connection", re.compile(r"(connection (reset|refused|error|aborted)|ECONNRESET|ENOTFOUND|5\d\d\b|service unavailable|bad gateway|overloaded)", re.I)),
]
_PROVIDER_REASONS = {"429", "quota", "auth", "timeout", "connection"}


# --------------------------------------------------------------------------- secrets
def collect_secrets(env: dict[str, str] | None = None) -> list[str]:
    env = os.environ if env is None else env
    secrets: set[str] = set()
    for name, value in env.items():
        if value and len(value) >= 8 and _SECRET_NAME_RE.search(name):
            secrets.add(value)
    for name in ("HARNESS2_JUDGE_API_KEY", "NVIDIA_API_KEY"):
        value = env.get(name)
        if value and len(value) >= 4:
            secrets.add(value)
    return sorted(secrets, key=len, reverse=True)


def redact_text(text: str, secrets: list[str] | None = None) -> str:
    if secrets is None:
        secrets = collect_secrets()
    out = text
    for secret in secrets:
        if secret:
            out = out.replace(secret, "***")
    for rex in _SHAPE_RES:
        out = rex.sub("***", out)
    return out


def _redact_obj(obj, secrets: list[str]):
    if isinstance(obj, str):
        return redact_text(obj, secrets)
    if isinstance(obj, list):
        return [_redact_obj(item, secrets) for item in obj]
    if isinstance(obj, dict):
        return {key: _redact_obj(value, secrets) for key, value in obj.items()}
    return obj


def redact_file(path: Path) -> int:
    """Rewrite `path` in place with secrets masked; returns number of replacements."""
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    secrets = collect_secrets()
    redacted = redact_text(text, secrets)
    if redacted != text:
        path.write_text(redacted, encoding="utf-8")
    return len(secrets)


# --------------------------------------------------------------------------- helpers
def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except FileNotFoundError:
        return None, f"missing: {path}"
    except json.JSONDecodeError as exc:
        return None, f"unreadable JSON {path}: {exc}"
    except OSError as exc:
        return None, f"unreadable {path}: {exc}"


def _read_log(path: Path) -> str:
    try:
        with path.open("rb") as fh:
            data = fh.read(MAX_LOG_SCAN_BYTES)
        return data.decode("utf-8", errors="replace")
    except OSError:
        return ""


def _truncate(text: str, limit: int = MAX_ERROR_LEN) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def classify_reason(text: str) -> str | None:
    for name, rex in _REASON_PATTERNS:
        if rex.search(text):
            return name
    return None


def _is_provider_reason(reason: str | None) -> bool:
    return reason in _PROVIDER_REASONS


def _criteria_breakdown(rows: list[dict], judge_by_model: dict[str, dict]) -> dict:
    """Per-criterion breakdown from judge detail files.

    Each judged row is matched to its judge detail file via
    ``run_id`` (``/`` replaced with ``__``) == ``evaluated_model``. Every
    criterion (rubric.index:criterion.index) accumulates passed/total over
    the tasks it was judged on, plus up to 10 failing task ids.
    """
    per: dict[str, dict] = {}
    for row in rows:
        task_id = str(row.get("task_id") or row.get("task") or "").strip()
        run_id = str(row.get("run_id") or "")
        detail = judge_by_model.get(run_id.replace("/", "__"))
        if not detail:
            continue
        for rubric in detail.get("rubrics") or []:
            if not isinstance(rubric, dict):
                continue
            res = rubric.get("result") or {}
            if not isinstance(res, dict):
                continue
            ridx = rubric.get("index")
            for crit in res.get("criteria_results") or []:
                if not isinstance(crit, dict):
                    continue
                key = f"{ridx}:{crit.get('index')}"
                entry = per.setdefault(
                    key,
                    {
                        "key": key,
                        "criterion": str(crit.get("criterion") or ""),
                        "passed": 0,
                        "total": 0,
                        "failed_tasks": [],
                    },
                )
                entry["total"] += 1
                if crit.get("passed") is True:
                    entry["passed"] += 1
                elif task_id and task_id not in entry["failed_tasks"]:
                    entry["failed_tasks"].append(task_id)

    out: list[dict] = []
    for key in sorted(per):
        entry = per[key]
        entry["failed_tasks"] = sorted(entry["failed_tasks"])[:10]
        entry["percent"] = (
            round(entry["passed"] / entry["total"] * 100, 1) if entry["total"] else 0.0
        )
        out.append(entry)
    fully_passed = sum(1 for e in out if e["passed"] == e["total"])
    return {
        "criteria_total": len(out),
        "criteria_fully_passed": fully_passed,
        "per_criterion": out,
    }


def _iter_files(root: Path):
    try:
        yield from (p for p in root.rglob("*") if p.is_file())
    except OSError:
        return


def _matched_lines(text: str, limit: int = 5):
    hits = []
    for line in text.splitlines():
        if classify_reason(line):
            hits.append(_truncate(line.strip()))
        if len(hits) >= limit:
            break
    return hits


# --------------------------------------------------------------------------- scanning
def scan(root: Path) -> dict:
    artifacts = {
        "judged": [],
        "summaries": [],
        "configs": [],
        "logs": [],
        "trajectories": [],
        "reports": [],
        "judge_details": [],
    }
    errors: list[str] = []

    for path in _iter_files(root):
        name = path.name.lower()
        if name == "judged.json":
            artifacts["judged"].append(path)
        elif name == "summary.json":
            artifacts["summaries"].append(path)
        elif name == "config.json":
            artifacts["configs"].append(path)
        elif name.endswith(".jsonl"):
            artifacts["trajectories"].append(path)
        elif name == "report.json":
            artifacts["reports"].append(path)
        elif name.endswith("_judge.json"):
            artifacts["judge_details"].append(path)
        elif name.endswith(".log") or name.startswith("hevo_"):
            artifacts["logs"].append(path)

    # --- judged rows (score source) --------------------------------------
    rows: list[dict] = []
    for path in artifacts["judged"]:
        data, err = _read_json(path)
        if err:
            errors.append(err)
            continue
        if not isinstance(data, list):
            errors.append(f"unexpected judged.json shape in {path} (expected list)")
            continue
        rows.extend(r for r in data if isinstance(r, dict))

    graded = [r for r in rows if _is_graded(r)]
    ungraded = [r for r in rows if not _is_graded(r)]
    score = round(sum(_frac(r) for r in graded) / len(graded), 4) if graded else None

    # --- judge detail files (per-criterion results) ----------------------
    judge_by_model: dict[str, dict] = {}
    for path in artifacts["judge_details"]:
        data, err = _read_json(path)
        if err or not isinstance(data, dict):
            continue
        model = str(data.get("evaluated_model") or "")
        if model and model not in judge_by_model:
            judge_by_model[model] = data
    criteria_breakdown = _criteria_breakdown(rows, judge_by_model)

    # --- summaries (domain/task/errors) ----------------------------------
    domains, tasks, summary_errors, selections = set(), set(), [], 0
    ks: set[int] = set()
    for path in artifacts["summaries"]:
        data, err = _read_json(path)
        if err:
            errors.append(err)
            continue
        if not isinstance(data, dict):
            errors.append(f"unexpected summary.json shape in {path} (expected object)")
            continue
        task_id = str(data.get("task_id") or "").strip()
        if task_id:
            tasks.add(task_id)
            domains.add(str(data.get("domain") or task_id.split("/", 1)[0]))
        if isinstance(data.get("k"), int):
            ks.add(data["k"])
        for e in data.get("errors") or []:
            summary_errors.append(str(e))
        for mode, rec in (data.get("modes") or {}).items():
            if not isinstance(rec, dict):
                continue
            for stage in rec.get("stages") or []:
                if isinstance(stage, dict):
                    if stage.get("error"):
                        summary_errors.append(f"{mode}/{stage.get('label', '?')}: {stage['error']}")
                    if stage.get("execution_failed") and not stage.get("error"):
                        summary_errors.append(f"{mode}/{stage.get('label', '?')}: execution failed")
            if rec.get("error"):
                summary_errors.append(f"{mode}: {rec['error']}")
        for mode, sel in (data.get("selections") or {}).items():
            if not isinstance(sel, dict):
                continue
            selections += 1
            if sel.get("error"):
                summary_errors.append(f"selection {mode}: {sel['error']}")

    if not tasks:  # fall back to judged rows
        for row in rows:
            task_id = str(row.get("task_id") or row.get("task") or "").strip()
            if task_id:
                tasks.add(task_id)
                domains.add(task_id.split("/", 1)[0])
            if isinstance(row.get("k"), int):
                ks.add(row["k"])

    # --- namespace identity (models) --------------------------------------
    solver_model = os.environ.get("HARNESS2_SOLVER_MODEL") or ""
    judge_model = os.environ.get("HARNESS2_JUDGE_MODEL") or ""
    for path in artifacts["configs"]:
        data, err = _read_json(path)
        if err or not isinstance(data, dict):
            continue
        solver_model = solver_model or str(data.get("executor") or "")
        judge_model = judge_model or str(data.get("judge") or "")

    # --- signal texts for failure classification ---------------------------
    judged_signals = [str(r.get("error") or "") for r in rows if r.get("error")]
    runner_signals = list(summary_errors)
    log_texts = []
    for path in artifacts["logs"]:
        text = _read_log(path)
        if text:
            log_texts.append((path, text))
    judge_logs = [(p, t) for p, t in log_texts if "judge" in p.name.lower()]
    runner_logs = [(p, t) for p, t in log_texts if "judge" not in p.name.lower()]
    judged_signals += [t for _, t in judge_logs]
    runner_signals += [t for _, t in runner_logs]

    judge_blob = "\n".join(judged_signals)
    runner_blob = "\n".join(runner_signals)
    judge_reason = classify_reason(judge_blob)
    runner_reason = classify_reason(runner_blob)

    # --- unscored count ----------------------------------------------------
    if rows:
        unscored = len(ungraded)
    else:
        unscored = selections  # selections exist but judge produced nothing

    # --- status --------------------------------------------------------------
    if score is not None:
        status = "success"
        reason = None
    elif judge_reason:
        status = "no_score"
        reason = judge_reason
    elif runner_reason and _is_provider_reason(runner_reason):
        status = "provider_error"
        reason = runner_reason
    elif rows or selections or artifacts["summaries"] or log_texts:
        status = "no_score"
        reason = judge_reason or "unknown"
    else:
        status = "error"
        reason = "no artifacts found under root"

    # --- wall clock ---------------------------------------------------------
    wall_s = _wall_seconds(root, artifacts)

    # optional pre-existing report.json fallbacks (never fatal)
    for path in artifacts["reports"]:
        data, err = _read_json(path)
        if err or not isinstance(data, dict):
            continue
        if wall_s is None and isinstance(data.get("wall_s"), (int, float)):
            wall_s = float(data["wall_s"])
        if score is None and isinstance(data.get("score"), (int, float)):
            score = float(data["score"])
            if status == "no_score":
                status = "success"

    # --- error strings --------------------------------------------------------
    for sig in judged_signals + runner_signals:
        for line in _matched_lines(sig):
            entry = f"signal: {line}"
            if entry not in errors:
                errors.append(entry)
    for e in summary_errors:
        entry = _truncate(str(e))
        if entry and entry not in errors:
            errors.append(entry)
    for e in (str(r.get("error")) for r in ungraded if r.get("error")):
        entry = f"judge row {e}"
        if entry not in errors:
            errors.append(entry)
    if status == "no_score" and reason:
        errors.append(f"no_score reason: {reason} (from judge output)")
    elif status == "provider_error" and reason:
        errors.append(f"provider_error reason: {reason} (from runner output)")
    elif status == "error":
        errors.append(reason or "unknown error")
    errors = errors[:MAX_ERRORS]

    report = {
        "schema": SCHEMA,
        "status": status,
        "score": score,
        "unscored": unscored,
        "wall_s": wall_s,
        "domain": ",".join(sorted(domains)) or "unknown",
        "task": ",".join(sorted(tasks)) or "unknown",
        "solver_model": solver_model or "unknown",
        "judge_model": judge_model or "unknown",
        "k": sorted(ks)[0] if len(ks) == 1 else (sorted(ks) or None),
        "rows": len(rows),
        "graded": len(graded),
        "reason": reason,
        "errors": errors,
        "criteria_breakdown": criteria_breakdown,
        "artifacts": {
            "judged": len(artifacts["judged"]),
            "summaries": len(artifacts["summaries"]),
            "logs": len(artifacts["logs"]),
            "trajectories": len(artifacts["trajectories"]),
        },
    }
    return _redact_obj(report, collect_secrets())


def _is_graded(row: dict) -> bool:
    n_passed, n_criteria = row.get("n_passed"), row.get("n_criteria")
    return isinstance(n_passed, (int, float)) and isinstance(n_criteria, (int, float)) and n_criteria > 0


def _frac(row: dict) -> float:
    return float(row["n_passed"]) / float(row["n_criteria"])


def _wall_seconds(root: Path, artifacts: dict) -> float | None:
    # 1) trajectory event timestamps (epoch ms) — most precise
    lo = hi = None
    for path in artifacts["trajectories"]:
        try:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if not line or '"timestamp"' not in line:
                        continue
                    try:
                        ts = json.loads(line).get("timestamp")
                    except json.JSONDecodeError:
                        continue
                    if isinstance(ts, (int, float)) and ts > 0:
                        lo = ts if lo is None else min(lo, ts)
                        hi = ts if hi is None else max(hi, ts)
        except OSError:
            continue
    if lo is not None and hi is not None:
        return round((hi - lo) / 1000.0, 1)
    # 2) mtime span of everything under root
    mtimes = []
    for path in _iter_files(root):
        try:
            mtimes.append(path.stat().st_mtime)
        except OSError:
            continue
    if len(mtimes) >= 2:
        return round(max(mtimes) - min(mtimes), 1)
    return 0.0 if mtimes else None


# --------------------------------------------------------------------------- output
def build_report(root: Path) -> dict:
    return scan(root)


def render_report(report: dict) -> str:
    return redact_text(json.dumps(report, indent=2, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path(os.environ.get("HARNESS2_RUNS_DIR", "runs/jb")),
                        help="path to the runs/jb directory (default: $HARNESS2_RUNS_DIR or ./runs/jb)")
    parser.add_argument("--out", type=Path, default=None,
                        help="also write the JSON report to this path")
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 unless status == success")
    parser.add_argument("--redact-file", type=Path, default=None, metavar="PATH",
                        help="rewrite PATH with secrets masked (values of KEY/TOKEN/SECRET env vars) and exit")
    args = parser.parse_args(argv)

    if args.redact_file is not None:
        try:
            redact_file(args.redact_file)
        except OSError as exc:
            print(f"redact-file failed: {exc}", file=sys.stderr)
            return 2
        return 0

    root = args.root
    if not root.is_dir():
        report = {
            "schema": SCHEMA,
            "status": "error",
            "score": None,
            "unscored": 0,
            "wall_s": None,
            "domain": "unknown",
            "task": "unknown",
            "solver_model": os.environ.get("HARNESS2_SOLVER_MODEL") or "unknown",
            "judge_model": os.environ.get("HARNESS2_JUDGE_MODEL") or "unknown",
            "k": None,
            "rows": 0,
            "graded": 0,
            "reason": "root not found",
            "errors": [f"runs root not found: {root}"],
            "artifacts": {"judged": 0, "summaries": 0, "logs": 0, "trajectories": 0},
        }
    else:
        try:
            report = build_report(root)
        except Exception as exc:  # never leak a traceback with secrets into CI logs
            report = _redact_obj({
                "schema": SCHEMA,
                "status": "error",
                "score": None,
                "unscored": 0,
                "wall_s": None,
                "domain": "unknown",
                "task": "unknown",
                "solver_model": "unknown",
                "judge_model": "unknown",
                "k": None,
                "rows": 0,
                "graded": 0,
                "reason": "internal error",
                "errors": [f"internal error: {_truncate(str(exc))}"],
                "artifacts": {"judged": 0, "summaries": 0, "logs": 0, "trajectories": 0},
            }, collect_secrets())

    rendered = render_report(report)
    if args.out:
        try:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(rendered + "\n", encoding="utf-8")
        except OSError as exc:
            print(f"cannot write --out {args.out}: {exc}", file=sys.stderr)
            return 2
    print(rendered)
    if args.strict and report.get("status") != "success":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
