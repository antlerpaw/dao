import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path


SCRIPT = Path(__file__).with_name("waliduj-rejestr.py")
SPEC = importlib.util.spec_from_file_location("waliduj_rejestr", SCRIPT)
validator = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = validator
SPEC.loader.exec_module(validator)


class RegistryValidatorTests(unittest.TestCase):
    def test_plan_filters_owner_but_validates_all_entries(self):
        body = ("| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
                "|---|---|---|---|---|---|\n"
                "| 1 | A | Pex | 2027-01-01 | test | ⏳ |\n"
                "| 2 | B | senis | 2027-02-30 | test | ⏳ |\n"
                "| 3 | C | pex i senis | 2027-01-01 | test | ⏳ |\n")
        result = self.run_cli(body, "--plan", "--wlasciciel", " pEx ", "--json")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual([row["id"] for row in report["groups"]["today"]], ["1"])
        self.assertTrue(any("nieprawidłowa data" in error for error in report["errors"]))
        empty = self.run_cli(body.replace("2027-02-30", "2027-02-28"), "--plan", "--wlasciciel", "brak", "--json")
        self.assertEqual(empty.returncode, 0)
        self.assertTrue(all(not rows for rows in json.loads(empty.stdout)["groups"].values()))
        self.assertEqual(self.run_cli(body, "--wlasciciel", "pex").returncode, 2)
        self.assertEqual(self.run_cli(body, "--plan", "--wlasciciel", "  ").returncode, 2)

    def test_each_input_file_must_contain_entries_in_overdue_report(self):
        with tempfile.TemporaryDirectory() as directory:
            valid = Path(directory) / "valid.md"
            missing = Path(directory) / "missing-table.md"
            valid.write_text("| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
                             "|---|---|---|---|---|---|\n"
                             "| 1 | Praca | pex | 2027-02-01 | test | ⏳ |\n", encoding="utf-8")
            missing.write_text("Brak tabeli\n", encoding="utf-8")
            result = subprocess.run([sys.executable, str(SCRIPT), "--zaleglosci", "--json",
                                     "--dzis", "2027-01-01", str(valid), str(missing)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            report = json.loads(result.stdout)
            self.assertEqual(report["summary"]["entry_count"], 1)
            self.assertEqual(report["summary"]["error_count"], 1)
            self.assertIn(str(missing), report["errors"][0])

    def test_escaped_pipes_keep_fields_in_their_columns(self):
        body = ("| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
                "|---|---|---|---|---|---|\n"
                r"| 1 | pex \| senis | pex | 2026-12-30 | test \| raport | ⏳ |" "\n"
                r"| 2 | Zamknięte | senis | 2026-12-30 | test | ✅ |" "\n")
        result = self.run_cli(body, "--plan", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["errors"], [])
        self.assertEqual(len(report["groups"]["overdue"]), 1)
        row = report["groups"]["overdue"][0]
        self.assertEqual((row["id"], row["title"], row["owner"], row["date"]),
                         ("1", "pex | senis", "pex", "2026-12-30"))

    def test_split_row_distinguishes_escaped_and_unescaped_pipes(self):
        self.assertEqual(validator.split_row(r"| a\|b | c |"), ["a|b", "c"])
        self.assertEqual(validator.split_row(r"| a\\| b |"), [r"a\\", "b"])
        self.assertEqual(validator.split_row(r"| a | b\|"), ["a", "b|"])
        self.assertEqual(validator.split_row("| a | |"), ["a", ""])

    def test_work_plan_groups_open_entries_and_respects_horizon(self):
        body = (
            "| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
            "|---|---|---|---|---|---|\n"
            "| 1 | Zaległe | pex | 2026-12-30 | raport | ⏳ |\n"
            "| 2 | Na dziś | senis | 2027-01-01 | raport | ⏳ |\n"
            "| 3 | Granica | pex | 2027-01-08 | raport | ⏳ |\n"
            "| 4 | Później | pex | 2027-01-09 | raport | ⏳ |\n"
            "| 5 | Bez daty | senis | kolejka | raport | ⏳ |\n"
            "| 6 | Zamknięte | pex | 2026-01-01 | raport | ✅ |\n"
        )
        result = self.run_cli(body, "--plan", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual({key: [row["id"] for row in rows] for key, rows in report["groups"].items()},
                         {"overdue": ["1"], "today": ["2"], "upcoming": ["3"], "without_date": ["5"]})
        self.assertEqual(report["groups"]["overdue"][0]["days_until"], -2)
        self.assertEqual(report["groups"]["today"][0]["title"], "Na dziś")
        self.assertEqual(report["errors"], [])
        text = self.run_cli(body, "--plan", "--dni", "0")
        self.assertEqual(text.returncode, 0)
        self.assertIn("Dzisiaj (1):", text.stdout)
        self.assertIn("Nadchodzące (0):", text.stdout)
        self.assertIn("Bez daty ISO (1):", text.stdout)

    def test_work_plan_reports_invalid_data_and_rejects_conflicting_options(self):
        body = ("| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
                "|---|---|---|---|---|---|\n"
                "| 1 | X | pex | 2027-02-30 | raport | ⏳ |\n")
        result = self.run_cli(body, "--plan", "--json")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual(report["groups"]["without_date"][0]["id"], "1")
        self.assertTrue(any("nieprawidłowa data" in error for error in report["errors"]))
        self.assertEqual(self.run_cli(body, "--plan", "--dni", "-1").returncode, 2)
        self.assertEqual(self.run_cli(body, "--plan", "--raport").returncode, 2)
        self.assertEqual(self.run_cli("brak tabeli\n", "--plan").returncode, 1)

    def parse(self, body):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "WDROZENIA.md"
        path.write_text(body, encoding="utf-8")
        return validator.parse_table(path, date(2027, 1, 1))

    def test_valid_closed_and_future_open_entries(self):
        entries, errors = self.parse(
            "| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
            "|---|---|---|---|---|---|\n"
            "| 10 | X | zespół | 2026-12-01 | testy zielone | ✅ gotowe |\n"
            "| 11 | Y | zespół | 2027-02-01 | raport | ⏳ otwarte |\n"
        )
        self.assertEqual(len(entries), 2)
        self.assertEqual(errors, [])

    def test_reports_missing_fields_duplicate_and_past_open_deadline(self):
        _, errors = self.parse(
            "| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
            "|---|---|---|---|---|---|\n"
            "| 7 | X |  | 2026-12-30 | - | ⏳ |\n"
            "| 7 | Y | zespół | 2027-02-01 | raport | ⏳ |\n"
        )
        joined = "\n".join(errors)
        self.assertIn("brak właściciela", joined)
        self.assertIn("brak kryterium done", joined)
        self.assertIn("zduplikowane ID 7", joined)
        self.assertIn("termin 2026-12-30 minął", joined)

    def test_truncated_rows_report_missing_required_fields_in_text_and_json(self):
        body = ("| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
                "|---|---|---|---|---|---|\n"
                "| 1 | Pełny | pex | 2027-02-01 | test | ✅ |\n"
                "| 2 | Niepełny |\n")
        for options in ((), ("--json",), ("--zaleglosci", "--json")):
            with self.subTest(options=options):
                result = self.run_cli(body, *options)
                self.assertEqual(result.returncode, 1)
                if "--json" in options:
                    report = json.loads(result.stdout)
                    self.assertEqual(report["summary"]["entry_count"], 2)
                    errors = "\n".join(report["errors"])
                else:
                    errors = result.stdout
                for message in ("brak właściciela", "brak terminu", "brak kryterium done"):
                    self.assertIn(message, errors)
                self.assertIn(":4: wpis 2", errors)

    def run_cli(self, body, *options):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "WDROZENIA.md"
        path.write_text(body, encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--dzis", "2027-01-01", *options, str(path)],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_json_report_has_stable_schema_for_success(self):
        result = self.run_cli(
            "| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
            "|---|---|---|---|---|---|\n"
            "| 1 | X | zespół | 2027-02-01 | raport | ✅ gotowe |\n",
            "--json",
        )
        self.assertEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        self.assertEqual(set(report), {"errors", "warnings", "summary"})
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["warnings"], [])
        self.assertEqual(report["summary"], {"error_count": 0, "warning_count": 0, "entry_count": 1})

    def test_json_report_includes_duplicate_error_and_keeps_failure_exit_code(self):
        result = self.run_cli(
            "| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
            "|---|---|---|---|---|---|\n"
            "| 7 | X | zespół | 2027-02-01 | raport | ⏳ |\n"
            "| 7 | Y | zespół | 2027-03-01 | raport | ⏳ |\n",
            "--json",
        )
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertTrue(any("zduplikowane ID 7" in error for error in report["errors"]))
        self.assertEqual(report["summary"]["error_count"], len(report["errors"]))
        self.assertEqual(report["summary"]["entry_count"], 2)

    def test_overdue_report_sorts_days_and_excludes_closed_and_non_dates(self):
        body = (
            "| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
            "|---|---|---|---|---|---|\n"
            "| 1 | A | zespół-a | 2026-12-30 | raport | ⏳ |\n"
            "| 2 | B | zespół-b | 2026-12-29 | raport | ✅ gotowe |\n"
            "| 3 | C | zespół-c | kolejka | raport | ⏳ |\n"
            "| 4 | D | zespół-d | 2026-12-31 | raport | ⏳ |\n"
        )
        result = self.run_cli(body, "--zaleglosci", "--json")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual([row["id"] for row in report["overdue"]], ["1", "4"])
        self.assertEqual([row["days_overdue"] for row in report["overdue"]], [2, 1])
        self.assertEqual(report["summary"], {"overdue_count": 2, "error_count": 0, "entry_count": 4})

    def test_overdue_report_success_exit_code_when_no_deadlines_are_late(self):
        result = self.run_cli(
            "| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
            "|---|---|---|---|---|---|\n"
            "| 1 | X | zespół | 2027-01-01 | raport | ⏳ |\n",
            "--zaleglosci", "--json",
        )
        self.assertEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        self.assertEqual(report["overdue"], [])
        self.assertEqual(report["summary"]["overdue_count"], 0)

    def test_owner_report_groups_only_overdue_open_entries(self):
        body = (
            "| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
            "|---|---|---|---|---|---|\n"
            "| 1 | A | zespół-b | 2026-12-31 | raport | ⏳ |\n"
            "| 2 | B | zespół-a | 2026-12-30 | raport | ⏳ |\n"
            "| 3 | C | zespół-a | 2026-12-29 | raport | ⏳ |\n"
            "| 4 | D | zespół-a | 2026-12-01 | raport | ✅ |\n"
            "| 5 | E | zespół-b | 2027-01-01 | raport | ⏳ |\n"
            "| 6 | F | zespół-b | kolejka | raport | ⏳ |\n"
        )
        result = self.run_cli(body, "--wlasciciele", "--json")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual(report["summary"], {"overdue_count": 3, "owner_count": 2,
                                              "entry_count": 6, "error_count": 0})
        self.assertEqual([row["owner"] for row in report["owners"]], ["zespół-a", "zespół-b"])
        self.assertEqual(report["owners"][0]["max_days_overdue"], 3)
        self.assertEqual([row["id"] for row in report["owners"][0]["entries"]], ["3", "2"])
        self.assertEqual(report["owners"][0]["entries"][0]["line"], 5)
        self.assertEqual(report["errors"], [])
        text = self.run_cli(body, "--wlasciciele")
        self.assertEqual(text.returncode, 1)
        self.assertIn("zespół-a: 2 zaległości", text.stdout)
        self.assertIn("3: 2026-12-29, 3 dni po terminie", text.stdout)

    def test_owner_report_empty_and_validation_errors(self):
        header = ("| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
                  "|---|---|---|---|---|---|\n")
        clean = self.run_cli(header + "| 1 | A | zespół | 2027-01-01 | raport | ⏳ |\n",
                             "--wlasciciele", "--json")
        self.assertEqual(clean.returncode, 0)
        self.assertEqual(json.loads(clean.stdout)["owners"], [])
        invalid = self.run_cli(header + "| 1 | A | - | 2026-12-30 | raport | ⏳ |\n",
                               "--wlasciciele", "--json")
        self.assertEqual(invalid.returncode, 1)
        report = json.loads(invalid.stdout)
        self.assertEqual(report["owners"][0]["owner"], "")
        self.assertTrue(any("brak właściciela" in error for error in report["errors"]))
        self.assertEqual(report["summary"]["error_count"], 1)
        empty = self.run_cli("brak tabeli\n", "--wlasciciele", "--json")
        self.assertEqual(empty.returncode, 1)
        self.assertTrue(json.loads(empty.stdout)["errors"])
        conflict = self.run_cli(header, "--wlasciciele", "--raport")
        self.assertEqual(conflict.returncode, 2)

    def test_registry_report_counts_statuses_owners_and_limits_upcoming(self):
        body = (
            "| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
            "|---|---|---|---|---|---|\n"
            "| 1 | A | zespół-a | 2027-01-03 | raport | ⏳ otwarte |\n"
            "| 2 | B | zespół-a | 2027-01-02 | raport | ⏳ otwarte |\n"
            "| 3 | C | zespół-b | 2026-12-30 | raport | ✅ gotowe |\n"
            "| 4 | D | zespół-b | kolejka | raport | 🔄 w toku |\n"
        )
        result = self.run_cli(body, "--raport", "--json", "--limit", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["summary"], {
            "entry_count": 4, "closed_count": 1, "open_count": 3,
            "overdue_count": 0, "open_without_iso_deadline_count": 1,
        })
        self.assertEqual(report["by_owner"], {"zespół-a": 2, "zespół-b": 2})
        self.assertEqual(len(report["upcoming"]), 1)
        self.assertEqual(report["upcoming"][0]["id"], "2")

    def test_registry_report_text_and_invalid_limit(self):
        body = (
            "| # | Wdrożenie | Właściciel | Termin | Kryterium done | Status |\n"
            "|---|---|---|---|---|---|\n"
            "| 1 | A | zespół | kolejka | raport | ⏳ |\n"
        )
        result = self.run_cli(body, "--raport")
        self.assertEqual(result.returncode, 0)
        self.assertIn("otwarte bez daty ISO 1", result.stdout)
        self.assertIn("Najbliższe terminy:\n- brak", result.stdout)
        invalid = self.run_cli(body, "--raport", "--limit", "-1")
        self.assertEqual(invalid.returncode, 2)


if __name__ == "__main__":
    unittest.main()
