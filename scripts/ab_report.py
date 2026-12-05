#!/usr/bin/env python3
"""P1.3: A/B-отчёт по режимам памяти (baseline/shadow/playbook/retrieved).

Вход — каталог с выгрузками артефактов прогонов: один подкаталог на прогон,
внутри `meta.json` и опционально `memory.json`/`usage.json`. Факт публикации
(merge/revert/итерации) — опциональный `outcomes.json` рядом с отчётом,
заполняется оператором по факту PR.

Скрипт ничего не решает: он строит таблицу и агрегаты. Вердикт по совокупности
метрик (verified PR rate, revert rate, iterations, wall-time, cost) принимает
и фиксирует в плане оператор — план явно запрещает вывод по одному прогону.

Режим прогона выводится из `memory.json` (его пишет fetch_issue):
- `retrieved` — enabled=true (уроки в промпте);
- `playbook`  — playbook=true, shadow=false, enabled=false (статические правила
  в промпте, снапшот не читается);
- `shadow`    — shadow=true, enabled=false (отчёт пишется, prompt не менялся;
  это также playbook+shadow, где правила намеренно не попали в prompt);
- `baseline`  — все режимы выключены или memory.json отсутствует.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.usage import aggregate, number  # noqa: E402

MODES = ("baseline", "shadow", "playbook", "retrieved")


def derive_mode(memory: dict[str, Any]) -> str:
    enabled = bool(memory.get("enabled"))
    shadow = bool(memory.get("shadow"))
    playbook = bool(memory.get("playbook"))
    if enabled:
        return "retrieved"
    # playbook+shadow не меняет prompt и поэтому остаётся shadow-прогоном,
    # а не отдельным экспериментальным режимом.
    if playbook and not shadow:
        return "playbook"
    if shadow:
        return "shadow"
    return "baseline"


def load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def summarize_run(run_dir: Path, outcomes: dict[str, Any]) -> dict[str, Any] | None:
    meta = load_json(run_dir / "meta.json")
    if not meta:
        return None
    memory = load_json(run_dir / "memory.json")
    usage = aggregate(run_dir)
    filtered = memory.get("filtered") or {}
    skipped = filtered.get("skipped") or {}
    row = {
        "run": run_dir.name,
        "mode": derive_mode(memory),
        "status": meta.get("status"),
        "route": meta.get("route"),
        "model": meta.get("model"),
        "attempts": len([a for a in (meta.get("attempts") or []) if a.get("kind") == "route"]),
        "wall_time_s": round(
            sum(number(a.get("duration_s")) for a in (meta.get("attempts") or [])), 1
        ),
        "api_calls": usage["totals"]["api_calls"],
        "tokens": usage["totals"]["input_tokens"] + usage["totals"]["output_tokens"],
        "cost_usd": usage["totals"]["estimated_cost_usd"],
        "lessons_selected": len(memory.get("lesson_ids") or []),
        "lessons_skipped": sum(int(v) for v in skipped.values()),
        "playbook": bool(memory.get("playbook")),
        "playbook_sha256": str(memory.get("playbook_sha256") or ""),
        "merged": outcomes.get(run_dir.name, {}).get("merged"),
        "reverted": outcomes.get(run_dir.name, {}).get("reverted"),
        "pr_iterations": outcomes.get(run_dir.name, {}).get("iterations"),
        "memory_error": memory.get("error"),
    }
    return row


def build_report(artifact_dir: Path, outcomes_path: Path | None) -> dict[str, Any]:
    outcomes: dict[str, Any] = {}
    if outcomes_path and outcomes_path.exists():
        raw = load_json(outcomes_path)
        if isinstance(raw, dict):
            outcomes = raw
    rows: list[dict[str, Any]] = []
    for run_dir in sorted(p for p in artifact_dir.iterdir() if p.is_dir()):
        row = summarize_run(run_dir, outcomes)
        if row:
            rows.append(row)
    by_mode: dict[str, list[dict[str, Any]]] = {mode: [] for mode in MODES}
    for row in rows:
        by_mode.setdefault(row["mode"], []).append(row)

    def merge_rate(items: list[dict[str, Any]]) -> float | None:
        known = [i for i in items if isinstance(i.get("merged"), bool)]
        if not known:
            return None
        return sum(1 for i in known if i["merged"]) / len(known)

    def revert_rate(items: list[dict[str, Any]]) -> float | None:
        # Знаменатель — только прогоны с известным исходом: иначе неполный
        # outcomes.json занижает долю откатов (2 unknown + 1 revert = 33%).
        known = [i for i in items if isinstance(i.get("reverted"), bool)]
        if not known:
            return None
        return sum(1 for i in known if i["reverted"]) / len(known)

    def avg(items: list[dict[str, Any]], field: str) -> float | None:
        values = [number(i.get(field)) for i in items if i.get(field) is not None]
        return round(sum(values) / len(values), 2) if values else None

    summary: dict[str, Any] = {}
    for mode in MODES:
        items = by_mode.get(mode) or []
        summary[mode] = {
            "runs": len(items),
            "merged_rate": merge_rate(items),
            "revert_rate": revert_rate(items),
            "avg_attempts": avg(items, "attempts"),
            "avg_wall_time_s": avg(items, "wall_time_s"),
            "total_cost_usd": round(sum(number(i.get("cost_usd")) for i in items), 4),
            "avg_lessons_selected": avg(items, "lessons_selected"),
        }
    return {"rows": rows, "by_mode": summary}


def render_markdown(report: dict[str, Any]) -> str:
    lines = ["# A/B: память агента (baseline vs shadow vs playbook vs retrieved)", ""]
    lines.append("| режим | прогонов | merge rate | revert rate | avg attempts | avg wall, с | cost, $ | уроков в промпте |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for mode, agg in report["by_mode"].items():
        merged = agg["merged_rate"]
        reverted = agg["revert_rate"]
        lessons = agg["avg_lessons_selected"]
        lines.append(
            f"| {mode} | {agg['runs']} "
            f"| {'—' if merged is None else f'{merged:.0%}'} "
            f"| {'—' if reverted is None else f'{reverted:.0%}'} "
            f"| {agg['avg_attempts'] if agg['avg_attempts'] is not None else '—'} "
            f"| {agg['avg_wall_time_s'] if agg['avg_wall_time_s'] is not None else '—'} "
            f"| {agg['total_cost_usd']} "
            f"| {'—' if lessons is None else lessons} |"
        )
    lines += [
        "",
        "Вердикт по совокупности метрик принимает оператор (не по одному прогону)",
        "и фиксирует его в HARNESS_RECOVERY_AND_MEMORY_PLAN.md (раздел P1.3).",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", required=True, type=Path,
                        help="каталог: подкаталог на прогон с meta.json/memory.json")
    parser.add_argument("--outcomes", type=Path, default=None,
                        help="JSON: run -> {merged, reverted, iterations}")
    parser.add_argument("--report", type=Path, default=None,
                        help="куда записать JSON-отчёт")
    parser.add_argument("--markdown", type=Path, default=None,
                        help="куда записать markdown-таблицу")
    args = parser.parse_args(argv)

    if not args.artifacts.is_dir():
        print(f"error: {args.artifacts} is not a directory", file=sys.stderr)
        return 1
    report = build_report(args.artifacts, args.outcomes)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    markdown = render_markdown(report)
    if args.markdown:
        args.markdown.write_text(markdown, encoding="utf-8")
    print(markdown, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
