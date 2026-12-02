from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from publish.pr import attempts_count, pr_body, refresh_pr_body
from verify.profiles import node_vite_checks


class FakeAPI:
    def __init__(self):
        self.calls = []

    def update_pull(self, repo, number, **fields):
        self.calls.append((repo, number, fields))


class ProfilesAndMetadataTest(unittest.TestCase):
    def package(self, root: Path) -> None:
        (root / "package.json").write_text(json.dumps({
            "scripts": {"typecheck": "tsc", "test:coverage": "vitest", "build": "vite build"},
            "devDependencies": {"vite": "1"},
        }))
        (root / "package-lock.json").write_text("{}")

    def test_node_profile_uses_package_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.package(root)
            checks = node_vite_checks(root, {})
            self.assertEqual(
                [item["name"] for item in checks],
                ["node-vite:npm-ci", "node-vite:typecheck", "node-vite:unit-coverage", "node-vite:build"],
            )
            (root / "package-lock.json").unlink()
            failed = node_vite_checks(root, {})[0]
            self.assertTrue(failed["fail_guard"])
            self.assertIn("exit 1", failed["run"])

    def test_pr_body_and_refresh_have_current_iteration(self) -> None:
        body = pr_body(
            issue_repo="o/harness-core",
            issue=10,
            target="sandbox",
            route="mistral-large-4-nvidia",
            model="mistralai/mistral-large-4-1t-a52b",
            attempts=2,
            base_sha="base",
            head="head",
        )
        self.assertIn("https://github.com/o/harness-core/issues/10", body)
        self.assertIn("mistral-large-4-nvidia", body)
        self.assertIn("Head SHA: `head`", body)
        api = FakeAPI()
        self.assertTrue(refresh_pr_body(api, "o/target", {"number": 8}, body))
        self.assertEqual(api.calls[0][2]["body"], body)

    def test_attempts_exclude_preflight(self) -> None:
        self.assertEqual(attempts_count({"attempts": [
            {"kind": "preflight"}, {"kind": "route"}, {"route": "legacy"},
        ]}), 2)


if __name__ == "__main__":
    unittest.main()
