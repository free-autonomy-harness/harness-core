from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ab_report import build_report, derive_mode, render_markdown  # noqa: E402


def make_run(root: Path, name: str, *, status: str, memory: dict | None, cost: float = 0.5) -> Path:
    run = root / name
    run.mkdir(parents=True)
    (run / "meta.json").write_text(
        json.dumps(
            {
                "status": status,
                "route": "nemotron",
                "model": "nvidia/nemotron-3.5-super-vl-120b-a12b",
                "attempts": [
                    {"kind": "preflight", "duration_s": 1},
                    {"kind": "route", "duration_s": 60},
                    {"kind": "route", "duration_s": 30},
                ],
            }
        ),
        encoding="utf-8",
    )
    if memory is not None:
        (run / "memory.json").write_text(json.dumps(memory), encoding="utf-8")
    (run / "usage.json").write_text(
        json.dumps({"api_calls": 3, "input_tokens": 100, "output_tokens": 50,
                    "estimated_cost": cost}),
        encoding="utf-8",
    )
    return run


class AbReportTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "artifacts"
        self.dir.mkdir()

    def test_mode_derivation(self) -> None:
        self.assertEqual(derive_mode({}), "baseline")
        self.assertEqual(derive_mode({"enabled": False, "shadow": False}), "baseline")
        self.assertEqual(derive_mode({"enabled": False, "shadow": True}), "shadow")
        self.assertEqual(derive_mode({"enabled": True, "shadow": True}), "retrieved")
        self.assertEqual(
            derive_mode({"playbook": True, "shadow": False, "enabled": False}),
            "playbook",
        )
        # Shadow означает «prompt не менять»: даже включённый playbook не должен
        # превращать такой прогон в отдельный экспериментальный режим.
        self.assertEqual(
            derive_mode({"playbook": True, "shadow": True, "enabled": False}),
            "shadow",
        )
        self.assertEqual(
            derive_mode({"playbook": True, "shadow": False, "enabled": True}),
            "retrieved",
        )

    def test_report_groups_modes_and_aggregates(self) -> None:
        make_run(self.dir, "run-baseline", status="success", memory={})
        make_run(self.dir, "run-shadow", status="success",
                 memory={"enabled": False, "shadow": True, "lesson_ids": ["a"],
                         "filtered": {"skipped": {"expired": 2}}})
        make_run(self.dir, "run-retrieved", status="partial",
                 memory={"enabled": True, "lesson_ids": ["a", "b"]})
        outcomes = {"run-baseline": {"merged": True, "reverted": False, "iterations": 1},
                    "run-shadow": {"merged": True, "reverted": False, "iterations": 1},
                    "run-retrieved": {"merged": False, "reverted": True, "iterations": 2}}
        (self.dir.parent / "outcomes.json").write_text(json.dumps(outcomes))
        report = build_report(self.dir, self.dir.parent / "outcomes.json")
        self.assertEqual([r["run"] for r in report["rows"]],
                         ["run-baseline", "run-retrieved", "run-shadow"])
        self.assertEqual(report["by_mode"]["baseline"]["runs"], 1)
        self.assertEqual(report["by_mode"]["shadow"]["runs"], 1)
        self.assertEqual(report["by_mode"]["retrieved"]["runs"], 1)
        self.assertEqual(report["by_mode"]["shadow"]["avg_lessons_selected"], 1)
        self.assertEqual(report["rows"][2]["lessons_skipped"], 2)
        self.assertEqual(report["by_mode"]["baseline"]["merged_rate"], 1.0)
        self.assertEqual(report["by_mode"]["retrieved"]["merged_rate"], 0.0)
        self.assertEqual(report["by_mode"]["retrieved"]["revert_rate"], 1.0)
        self.assertEqual(report["rows"][0]["api_calls"], 3)
        self.assertEqual(report["rows"][0]["wall_time_s"], 91.0)

    def test_playbook_mode_has_own_aggregate_and_digest(self) -> None:
        make_run(
            self.dir,
            "run-playbook",
            status="success",
            memory={"playbook": True, "shadow": False, "enabled": False,
                    "playbook_sha256": "abc123"},
        )
        report = build_report(self.dir, None)
        self.assertEqual(report["rows"][0]["mode"], "playbook")
        self.assertEqual(report["rows"][0]["playbook_sha256"], "abc123")
        self.assertEqual(report["by_mode"]["playbook"]["runs"], 1)
        self.assertEqual(report["by_mode"]["baseline"]["runs"], 0)
        markdown = render_markdown(report)
        self.assertIn("| playbook | 1 |", markdown)

    def test_empty_memory_json_is_baseline_and_missing_run_skipped(self) -> None:
        make_run(self.dir, "run-1", status="success", memory=None)
        (self.dir / "run-2").mkdir()  # без meta.json — пропускается
        report = build_report(self.dir, None)
        self.assertEqual(len(report["rows"]), 1)
        self.assertEqual(report["rows"][0]["mode"], "baseline")
        self.assertIsNone(report["by_mode"]["baseline"]["merged_rate"])

    def test_revert_rate_uses_known_outcomes_only(self) -> None:
        """Неполный outcomes.json не разбавляет долю откатов unknown-прогонами."""
        make_run(self.dir, "run-1", status="success", memory={"enabled": True})
        make_run(self.dir, "run-2", status="success", memory={"enabled": True})
        make_run(self.dir, "run-3", status="success", memory={"enabled": True})
        outcomes = {"run-1": {"reverted": True, "merged": False}}
        (self.dir.parent / "outcomes.json").write_text(json.dumps(outcomes))
        report = build_report(self.dir, self.dir.parent / "outcomes.json")
        self.assertEqual(report["by_mode"]["retrieved"]["revert_rate"], 1.0)
        self.assertEqual(report["by_mode"]["retrieved"]["merged_rate"], 0.0)
        # Без исходов метрика не определена, а не 0%.
        self.assertIsNone(
            build_report(self.dir, None)["by_mode"]["retrieved"]["revert_rate"]
        )

    def test_markdown_table_renders(self) -> None:
        make_run(self.dir, "run-shadow", status="success",
                 memory={"shadow": True, "lesson_ids": ["a"]})
        text = render_markdown(build_report(self.dir, None))
        self.assertIn("| режим | прогонов |", text)
        self.assertIn("| baseline |", text)
        self.assertIn("| shadow | 1 |", text)
        self.assertIn("Вердикт", text)


if __name__ == "__main__":
    unittest.main()
