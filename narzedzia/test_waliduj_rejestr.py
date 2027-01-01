import importlib.util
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


if __name__ == "__main__":
    unittest.main()
