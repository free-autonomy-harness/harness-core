"""Профили verify: static-site против node-app (план P4.5).

Живой баг (владелец, 2026-12-08): один профиль `node-vite` на все target'ы —
статическому сайту (`harness-fain`) приходилось держать npm-сборку, хотя
node-зависимостей у него нет. Профили разведены: `static-site` (структура и
ссылки, без `npm ci`) и `node-app` (полный node-vite набор). Неизвестный
профиль = ошибка, а не «всё зелёное».
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from publish.pr import attempts_count, pr_body, refresh_pr_body
from scripts.common import HarnessError, TARGETS_DIR, load_target
from verify.profiles import (
    NODE_APP,
    STATIC_SITE,
    detect_profile,
    expand_profiles,
    manifest_profiles,
    node_app_checks,
    normalize_profile,
    profile_checks,
)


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

    def static_site(self, root: Path) -> None:
        """fain-подобный сайт: package.json без зависимостей, сборка на node."""
        (root / "package.json").write_text(json.dumps({
            "name": "harness-fain",
            "scripts": {
                "typecheck": "node --check js/main.js",
                "test": "node --test test/",
                "build": "node scripts/build.mjs",
            },
        }))
        (root / "package-lock.json").write_text("{}")
        (root / "index.html").write_text(
            "<!DOCTYPE html><html><head><title>fain</title></head>"
            "<body><script src=\"./js/main.js\"></script></body></html>"
        )

    def test_node_profile_uses_package_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.package(root)
            checks = node_app_checks(root, {})
            self.assertEqual(
                [item["name"] for item in checks],
                ["node-app:npm-ci", "node-app:typecheck", "node-app:unit-coverage", "node-app:build"],
            )
            (root / "package-lock.json").unlink()
            failed = node_app_checks(root, {})[0]
            self.assertTrue(failed["fail_guard"])
            self.assertIn("exit 1", failed["run"])

    def test_legacy_node_vite_profile_is_still_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.package(root)
            self.assertEqual(normalize_profile("node-vite"), NODE_APP)
            legacy = profile_checks(root, "node-vite", {})
            current = profile_checks(root, NODE_APP, {})
            self.assertEqual(
                [item["name"] for item in legacy],
                [item["name"] for item in current],
            )

    def test_unknown_profile_is_error(self) -> None:
        with self.assertRaisesRegex(HarnessError, "unknown verification profile"):
            normalize_profile("react-app")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(HarnessError, "unknown verification profile"):
                profile_checks(Path(tmp), "react-app", {})

    def test_static_site_profile_does_not_require_npm_ci(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.static_site(root)
            checks = profile_checks(root, STATIC_SITE, {"strict": True})
            names = [item["name"] for item in checks]
            self.assertEqual(names, ["static-site:structure", "static-site:links"])
            for item in checks:
                self.assertNotIn("npm ci", item["run"])
                self.assertNotIn("npm run", item["run"])

    def test_detect_profile_picks_static_site_for_fain_like_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.static_site(root)
            self.assertEqual(detect_profile(root), STATIC_SITE)

    def test_detect_profile_picks_node_app_for_sandbox_like_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.package(root)
            self.assertEqual(detect_profile(root), NODE_APP)

    def test_expand_profiles_auto_detects_when_profile_not_declared(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.static_site(root)
            checks = expand_profiles(root, {"verify": []})
            self.assertEqual(
                [item["name"] for item in checks],
                ["static-site:structure", "static-site:links"],
            )

    def test_expand_profiles_unknown_profile_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            checks = expand_profiles(root, {"profile": "react-app"})
            self.assertTrue(checks)
            for item in checks:
                self.assertTrue(item["fail_guard"])
                self.assertIn("exit 1", item["run"])

    def test_declared_static_site_on_node_app_is_conflict(self) -> None:
        """Явный static-site на Vite-проекте тихо выключил бы npm ci."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.package(root)
            checks = expand_profiles(root, {"profile": STATIC_SITE})
            self.assertTrue(checks)
            for item in checks:
                self.assertTrue(item["fail_guard"])
                self.assertIn("declare profile node-app", item["run"])

    def test_declared_static_site_on_static_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.static_site(root)
            checks = expand_profiles(root, {"profile": STATIC_SITE})
            self.assertEqual(
                [item["name"] for item in checks],
                ["static-site:structure", "static-site:links"],
            )
            for item in checks:
                self.assertNotIn("fail_guard", item)

    def test_manifest_profiles_merges_field_and_list(self) -> None:
        self.assertEqual(
            manifest_profiles({"profile": "node-app", "profiles": ["node-vite"]}),
            ["node-app", "node-vite"],
        )
        self.assertEqual(manifest_profiles({}), [])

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
            {"kind": "preflight"},
            {"kind": "route"},
            {"route": "legacy"},
        ]}), 2)


class ManifestProfileTest(unittest.TestCase):
    def write_manifest(self, alias: str, body: str) -> Path:
        path = TARGETS_DIR / f"{alias}.yml"
        path.write_text(body, encoding="utf-8")
        self.addCleanup(path.unlink)
        return path

    def test_manifest_profile_must_be_known(self) -> None:
        self.write_manifest(
            "test-unknown-profile",
            "alias: test-unknown-profile\nrepo: o/r\nbranch: main\nprofile: react-app\n",
        )
        with self.assertRaisesRegex(HarnessError, "unknown verification profile"):
            load_target("test-unknown-profile")

    def test_manifest_profile_is_accepted(self) -> None:
        self.write_manifest(
            "test-known-profile",
            "alias: test-known-profile\nrepo: o/r\nbranch: main\nprofile: static-site\n",
        )
        manifest = load_target("test-known-profile")
        self.assertEqual(manifest["profile"], "static-site")


if __name__ == "__main__":
    unittest.main()
