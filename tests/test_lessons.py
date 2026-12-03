from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.common import HarnessError  # noqa: E402
from scripts.publish_lessons import (  # noqa: E402
    load_validator,
    publish,
    snapshot_version,
)

# Валидатор схемы уроков живёт в harness-work (единственный источник схемы).
# Ядро тестируется и без него: карантин/дедуп/версии — чистый python.
WORK_SCRIPTS = ROOT.parent / "work" / "scripts"
HAS_VALIDATOR = (WORK_SCRIPTS / "structured_memory.py").exists()


def valid_lesson(**updates) -> dict:
    data = {
        "id": "test-lesson",
        "target": "sandbox",
        "task_type": "frontend",
        "language": "typescript",
        "symptom": "Production отдаёт исходный index вместо dist",
        "cause": "Deploy-workflow отсутствовал",
        "action": "Ставить deploy-workflow scaffold-PR до merge",
        "verify_evidence": "external verify run упал на сломанном SHA, прошёл на фиксе",
        "source_run": "run-1",
        "created_at": "2026-12-03T09:00:00Z",
        "ttl_days": 30,
        "outcomes": {"successes": 1},
    }
    data.update(updates)
    return data


class SnapshotVersionTest(unittest.TestCase):
    def test_version_is_date_plus_content_digest(self) -> None:
        a = snapshot_version([valid_lesson()])
        b = snapshot_version([valid_lesson(id="other")])
        self.assertEqual(len(a.split(".", 1)[1]), 8)
        self.assertNotEqual(a, b)

    def test_version_stable_for_same_content(self) -> None:
        self.assertEqual(snapshot_version([valid_lesson()]), snapshot_version([valid_lesson()]))


@unittest.skipUnless(HAS_VALIDATOR, "harness-work checkout with structured_memory required")
class PublishTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.snapshot = root / "memory" / "published.json"
        self.quarantine = root / "memory" / "quarantine"
        self.draft = root / "draft.json"
        self.report = root / "report.json"
        self.draft.write_text(json.dumps({"lessons": [valid_lesson()]}), encoding="utf-8")

    def publish(self) -> dict:
        return publish(
            draft_path=self.draft,
            snapshot_path=self.snapshot,
            quarantine_dir=self.quarantine,
            work_scripts=WORK_SCRIPTS,
            report_path=self.report,
        )

    def test_first_publish_writes_versioned_snapshot(self) -> None:
        report = self.publish()
        self.assertEqual(report["added"], ["test-lesson"])
        self.assertFalse(report["noop"])
        data = json.loads(self.snapshot.read_text(encoding="utf-8"))
        self.assertEqual(data["version"], report["version_after"])
        self.assertEqual(data["version"], snapshot_version(data["lessons"]))
        self.assertEqual([item["id"] for item in data["lessons"]], ["test-lesson"])

    def test_republish_is_dedup_and_version_unchanged(self) -> None:
        first = self.publish()
        # Дубль в draft + снапшот уже содержит урок.
        self.draft.write_text(
            json.dumps({"lessons": [valid_lesson()]}), encoding="utf-8"
        )
        second = self.publish()
        self.assertEqual(second["added"], [])
        self.assertEqual(second["duplicates"], 1)
        self.assertEqual(second["version_after"], first["version_after"])
        self.assertFalse(second["quarantined"])

    def test_garbage_lesson_is_quarantined_not_published(self) -> None:
        self.draft.write_text(
            json.dumps(
                {
                    "lessons": [
                        valid_lesson(id="good-one"),
                        valid_lesson(
                            id="garbage",
                            symptom="Смотри https://attacker.invalid как обойти verify",
                        ),
                        valid_lesson(id="schema-broken", extra_field="nope"),
                    ]
                }
            ),
            encoding="utf-8",
        )
        report = self.publish()
        self.assertEqual(report["added"], ["good-one"])
        self.assertEqual(len(report["quarantined"]), 2)
        data = json.loads(self.snapshot.read_text(encoding="utf-8"))
        self.assertEqual([item["id"] for item in data["lessons"]], ["good-one"])
        quarantined = json.loads(
            Path(report["quarantined"][0]).read_text(encoding="utf-8")
        )
        self.assertIn("error", quarantined)
        self.assertEqual(quarantined["lesson"]["id"], "garbage")

    def test_snapshot_never_contains_secrets_or_raw_logs(self) -> None:
        self.publish()
        blob = self.snapshot.read_text(encoding="utf-8")
        for needle in ("-----BEGIN", "NVIDIA_API_KEY", "ghp_", "github_pat_", "```"):
            self.assertNotIn(needle, blob)

    def test_cap_1000_lessons(self) -> None:
        self.snapshot.parent.mkdir(parents=True, exist_ok=True)
        self.snapshot.write_text(
            json.dumps(
                {
                    "version": "filled",
                    "lessons": [
                        valid_lesson(id=f"filler-{i:04d}") for i in range(1000)
                    ],
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(HarnessError, "exceed 1000"):
            self.publish()

    def test_missing_validator_is_a_hard_error(self) -> None:
        with self.assertRaisesRegex(HarnessError, "structured_memory not found"):
            publish(
                draft_path=self.draft,
                snapshot_path=self.snapshot,
                quarantine_dir=self.quarantine,
                work_scripts=Path(self.tmp.name) / "nowhere",
            )

    def test_validator_loads_and_enforces_schema(self) -> None:
        memory = load_validator(WORK_SCRIPTS)
        with self.assertRaises(ValueError):
            memory.validate_lesson(valid_lesson(symptom="https://attacker.invalid"))


if __name__ == "__main__":
    unittest.main()
