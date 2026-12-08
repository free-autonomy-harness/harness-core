from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.done_when_coverage import (  # noqa: E402
    MANUAL_EVIDENCE_LABEL,
    build_coverage,
    check_covers,
    coverage_comment_body,
    main,
    manual_evidence_covers,
    manual_signatures,
    match_check,
    parse_done_when,
    render_coverage,
)


class DoneWhenParsingTest(unittest.TestCase):
    def test_parse_checkbox_plain_nested_and_multiline(self) -> None:
        body = """Описание задачи
## DONE WHEN:
- [ ] Запустить npm run build
- [x] Unit tests проходят
  и проверяют новый модуль
  - Страница открывается без ошибок
- Лint без замечаний
## Следующий раздел
- build не относится к критериям
"""
        items = parse_done_when(body)
        self.assertEqual(
            [item["text"] for item in items],
            [
                "Запустить npm run build",
                "Unit tests проходят и проверяют новый модуль",
                "Страница открывается без ошибок",
                "Лint без замечаний",
            ],
        )
        self.assertEqual(
            [item["checked"] for item in items], [False, True, None, None]
        )

    def test_parse_heading_variants(self) -> None:
        for heading in (
            "## Done when",
            "## dOnE wHeN: критерии",
            "## Done-when",
            "Done when — критерии",
            "## Done when ##",
        ):
            with self.subTest(heading=heading):
                self.assertEqual(
                    parse_done_when(f"{heading}\n- build\n")[0]["text"], "build"
                )

    def test_parse_ignores_fenced_code_blocks(self) -> None:
        body = """```
## Done when
- build из примера
```
## Done when
- build настоящий
```markdown
- unit из примера
## Не настоящий заголовок секции
```
- lint настоящий
"""
        self.assertEqual(
            [item["text"] for item in parse_done_when(body)],
            ["build настоящий", "lint настоящий"],
        )

    def test_parse_missing_section_and_empty_body(self) -> None:
        self.assertEqual(parse_done_when(""), [])
        self.assertEqual(parse_done_when("## Что сделано\n- build\n"), [])

    def test_parse_numbered_list(self) -> None:
        body = "## Done when\n1. npm run build проходит\n2) unit tests зелёные\n"
        self.assertEqual(
            [item["text"] for item in parse_done_when(body)],
            ["npm run build проходит", "unit tests зелёные"],
        )

    def test_parse_plain_text_section_fallback(self) -> None:
        """Форма issue-шаблона harness: Done when — свободный текст."""
        body = (
            "## Что сделать\n"
            "Починить base path.\n"
            "### Done when\n"
            "npm run build проходит\n"
            "unit tests зелёные\n"
            "### Constraints\n"
            "не трогать workflow\n"
        )
        items = parse_done_when(body)
        self.assertEqual(
            [item["text"] for item in items],
            ["npm run build проходит", "unit tests зелёные"],
        )
        self.assertEqual([item["checked"] for item in items], [None, None])

    def test_plain_fallback_not_used_when_list_present(self) -> None:
        body = "## Done when\n- npm run build\nпояснение без буллета\n"
        items = parse_done_when(body)
        self.assertEqual([item["text"] for item in items], ["npm run build"])

    def test_plain_fallback_skips_service_lines(self) -> None:
        body = "## Done when\n---\n<!-- служебный комментарий -->\nunit tests зелёные\n"
        items = parse_done_when(body)
        self.assertEqual([item["text"] for item in items], ["unit tests зелёные"])

    def test_alt_criteria_section_used_when_done_when_empty(self) -> None:
        """Пустая «Done when» -> берём «Критерий готовности» (форма issue #13)."""
        body = (
            "## Требования\n"
            "1. Vite base path\n"
            "### Done when\n"
            "## Критерий готовности (проверяется автоматически)\n"
            "- `external / verify`: typecheck, unit, production build + smoke\n"
            "- post-deploy gate: deployment на merge SHA + verify-live\n"
        )
        items = parse_done_when(body)
        self.assertEqual(len(items), 2)
        self.assertIn("external / verify", items[0]["text"])
        self.assertIn("post-deploy gate", items[1]["text"])

    def test_done_when_section_has_priority_over_alt(self) -> None:
        body = (
            "## Done when\n- главный критерий\n"
            "## Критерий готовности\n- запасной критерий\n"
        )
        items = parse_done_when(body)
        self.assertEqual([item["text"] for item in items], ["главный критерий"])


class DoneWhenMatchingTest(unittest.TestCase):
    def test_match_check_keyword_kinds(self) -> None:
        cases = {
            "Проверить типы": "typecheck",
            "Unit tests проходят": "unit",
            "Сборка проходит": "build",
            "Скриншот главной страницы": "browser-smoke",
            "Покрытие не упало": "coverage",
            "Лint и стиль кода": "lint",
            "Сервис доступен на live": "deploy",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(match_check(text), expected)
        self.assertEqual(match_check("Доступ на прод"), "deploy")

    def test_match_check_commands_and_unknown(self) -> None:
        self.assertEqual(match_check("Выполнить npm run build"), "build")
        self.assertEqual(match_check("Запустить npm test"), "unit")
        self.assertEqual(match_check("tsc --noEmit"), "typecheck")
        self.assertEqual(match_check("npm run test:coverage"), "coverage")
        self.assertIsNone(match_check("Обновить описание релиза"))

    def test_check_covers_commands_and_combined_profile(self) -> None:
        self.assertTrue(check_covers("npm run build", "Выполнить npm run build"))
        self.assertFalse(check_covers("build", "Запустить npm test"))
        self.assertTrue(check_covers("node-app:unit-coverage", "Unit tests"))
        self.assertTrue(check_covers("node-app:unit-coverage", "Покрытие тестами"))
        # Историческое имя профиля распознаётся так же (старые отчёты).
        self.assertTrue(check_covers("node-vite:unit-coverage", "Unit tests"))
        self.assertTrue(check_covers("node-vite:unit-coverage", "Покрытие тестами"))
        self.assertFalse(check_covers("build", "Обновить описание релиза"))

    def test_check_covers_ignores_exclude_dir_coverage(self) -> None:
        """`--exclude-dir=coverage` в secret-scan — не coverage-проверка."""
        secret_scan = (
            "if grep -RInE 'KEY|TOKEN' --exclude-dir=.git "
            "--exclude-dir=node_modules --exclude-dir=coverage . ; "
            "then echo found; exit 1; fi"
        )
        self.assertFalse(check_covers(secret_scan, "Покрытие тестами"))
        self.assertTrue(
            check_covers("npm run test:coverage", "Покрытие тестами")
        )

    def test_build_coverage_covered_and_uncovered(self) -> None:
        items = parse_done_when(
            "## Done when\n- npm run build\n- unit tests\n- lint\n"
        )
        report = build_coverage(items, ["npm run build", "node-vite:unit-coverage"])
        self.assertEqual(
            [item["status"] for item in report["items"]],
            ["covered", "covered", "uncovered"],
        )
        self.assertEqual(report["items"][0]["covered_by"], ["npm run build"])
        self.assertEqual(
            report["summary"],
            {"total": 3, "covered": 2, "uncovered": 1, "partial": 0, "manual": 0},
        )
        self.assertEqual(
            report["performed_checks"], ["npm run build", "node-vite:unit-coverage"]
        )

    def test_build_coverage_partial_needs_deploy(self) -> None:
        items = [{"text": "Страница доступна в production"}]
        partial = build_coverage(items, ["browser-smoke"])
        self.assertEqual(partial["items"][0]["status"], "partial")
        self.assertEqual(partial["summary"]["partial"], 1)

        covered = build_coverage(items, ["browser-smoke", "deploy"])
        self.assertEqual(covered["items"][0]["status"], "covered")
        self.assertEqual(
            covered["items"][0]["covered_by"], ["browser-smoke", "deploy"]
        )

    def test_build_coverage_without_matching_kind(self) -> None:
        report = build_coverage([{"text": "Обновить описание релиза"}], ["build"])
        item = report["items"][0]
        self.assertIsNone(item["kind"])
        self.assertEqual(item["covered_by"], [])
        self.assertEqual(item["status"], "uncovered")


class ManualEvidenceTest(unittest.TestCase):
    """Живой баг core#24: пункт, проверенный агентом вручную, оставался
    «непокрытым», хотя отчёт агента прямо фиксирует проверку."""

    CRITERION = "`public/favicon.svg` существует и ≤1 КБ."
    EVIDENCE = (
        "Готово. Все критерии готовности проверены реальными командами.\n"
        "- `public/favicon.svg` — 322 байта (≤ 1 КБ), простой SVG чат-пузыря\n"
        "- `public/favicon.svg` = 322 байта ≤ 1024\n"
    )

    def test_signatures_are_file_tokens_only(self) -> None:
        self.assertEqual(
            manual_signatures(self.CRITERION), ["public/favicon.svg"]
        )
        # Команда — зона автоматических проверок, не ручного подтверждения.
        self.assertEqual(manual_signatures("`npm run typecheck` проходит"), [])
        self.assertEqual(manual_signatures("описание релиза обновлено"), [])

    def test_evidence_covers_criterion_with_matching_file(self) -> None:
        self.assertTrue(manual_evidence_covers(self.CRITERION, self.EVIDENCE))

    def test_evidence_without_the_file_does_not_cover(self) -> None:
        self.assertFalse(
            manual_evidence_covers(self.CRITERION, "Собрал приложение, всё ок.\n")
        )

    def test_negated_evidence_does_not_cover(self) -> None:
        self.assertFalse(
            manual_evidence_covers(
                self.CRITERION,
                "- `public/favicon.svg` — не создан, времени не хватило\n",
            )
        )
        self.assertFalse(
            manual_evidence_covers(
                self.CRITERION, "- `public/favicon.svg` — missing\n"
            )
        )

    def test_build_coverage_marks_manual_status(self) -> None:
        report = build_coverage(
            [{"text": self.CRITERION}], [], manual_evidence=self.EVIDENCE
        )
        item = report["items"][0]
        self.assertEqual(item["status"], "manual")
        self.assertTrue(item["manual"])
        self.assertEqual(item["covered_by"], [MANUAL_EVIDENCE_LABEL])
        self.assertEqual(
            report["summary"],
            {"total": 1, "covered": 0, "uncovered": 0, "partial": 0, "manual": 1},
        )

    def test_build_coverage_without_evidence_stays_uncovered(self) -> None:
        report = build_coverage([{"text": self.CRITERION}], [])
        self.assertEqual(report["items"][0]["status"], "uncovered")
        self.assertFalse(report["items"][0]["manual"])
        self.assertEqual(report["summary"]["uncovered"], 1)

    def test_manual_evidence_does_not_override_machine_coverage(self) -> None:
        report = build_coverage(
            [{"text": "npm run build проходит"}],
            ["npm run build"],
            manual_evidence=self.EVIDENCE,
        )
        self.assertEqual(report["items"][0]["status"], "covered")
        self.assertEqual(report["items"][0]["covered_by"], ["npm run build"])

    def test_render_keeps_manual_item_out_of_uncovered_list(self) -> None:
        report = build_coverage(
            [
                {"text": "npm run build проходит"},
                {"text": self.CRITERION},
            ],
            ["npm run build"],
            manual_evidence=self.EVIDENCE,
        )
        markdown = render_coverage(report)
        uncovered_block = markdown.split("## Непокрыто (требует ручной отметки)", 1)[1]
        self.assertNotIn(self.CRITERION, uncovered_block.split("## Подтверждено", 1)[0])
        self.assertIn("## Подтверждено отчётом агента", markdown)
        self.assertIn("подтверждено отчётом агента", markdown)

    def test_coverage_comment_body_accepts_manual_evidence(self) -> None:
        body = coverage_comment_body(
            f"## Done when\n- {self.CRITERION}", [], manual_evidence=self.EVIDENCE
        )
        self.assertIn("подтверждено отчётом агента", body)
        self.assertNotIn("**не покрыто**", body)


class DoneWhenRenderingTest(unittest.TestCase):
    def test_render_coverage_table_and_manual_block(self) -> None:
        report = build_coverage(
            [
                {"text": "npm run build"},
                {"text": "Обновить описание релиза"},
                {"text": "Страница доступна в production"},
            ],
            ["build", "browser-smoke"],
        )
        markdown = render_coverage(report)
        self.assertIn(
            "| Пункт Done when | Вид проверки | Чем покрыто | Статус |",
            markdown,
        )
        self.assertIn("| npm run build | build | `build` | покрыто |", markdown)
        self.assertIn("не определён", markdown)
        self.assertIn("## Непокрыто (требует ручной отметки)", markdown)
        self.assertIn("Обновить описание релиза", markdown)
        self.assertIn("**частично (нет deploy/live-проверки)**", markdown)

    def test_render_coverage_empty(self) -> None:
        markdown = render_coverage(build_coverage([], []))
        self.assertIn("Секция `Done when` не найдена", markdown)
        self.assertIn("Нет пунктов для сопоставления", markdown)

    def test_coverage_comment_body(self) -> None:
        body = coverage_comment_body("## Done when\n- npm run build", ["build"])
        self.assertTrue(body.startswith("## Покрытие Done when\n\n"))
        self.assertIn("| npm run build | build | `build` | покрыто |", body)


class DoneWhenCliTest(unittest.TestCase):
    def run_cli(self, args: list[str]) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(args)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_cli_file_json_and_out_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            issue = root / "issue.md"
            report = root / "reports" / "coverage.md"
            issue.write_text("## Done when\n- npm run build\n", encoding="utf-8")
            code, stdout, stderr = self.run_cli(
                [
                    "--issue-body-file",
                    str(issue),
                    "--checks",
                    "npm run build",
                    "--json",
                    "--out",
                    str(report),
                ]
            )
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(stdout)["summary"]["covered"], 1)
            self.assertIn("npm run build", report.read_text(encoding="utf-8"))
            self.assertIn("все 1 пунктов покрыты", stderr)

    def test_cli_uncovered_returns_one(self) -> None:
        code, stdout, stderr = self.run_cli(
            ["--issue-body", "## Done when\n- Обновить описание релиза"]
        )
        self.assertEqual(code, 1)
        self.assertIn("не покрыто", stdout)
        self.assertIn("требуется ручная отметка", stderr)

    def test_cli_partial_returns_one(self) -> None:
        code, _, _ = self.run_cli(
            [
                "--issue-body",
                "## Done when\n- Страница доступна в production",
                "--checks",
                "browser-smoke",
            ]
        )
        self.assertEqual(code, 1)

    def test_cli_missing_or_unreadable_input_returns_two(self) -> None:
        code, _, stderr = self.run_cli([])
        self.assertEqual(code, 2)
        self.assertIn("Ошибка ввода", stderr)
        code, _, stderr = self.run_cli(
            ["--issue-body-file", "/path/that/does/not/exist.md"]
        )
        self.assertEqual(code, 2)
        self.assertIn("не удалось прочитать", stderr)

    def test_cli_empty_body_returns_zero(self) -> None:
        code, stdout, stderr = self.run_cli(["--issue-body", "", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout)["summary"]["total"], 0)
        self.assertIn("пункты не найдены", stderr)


if __name__ == "__main__":
    unittest.main()
