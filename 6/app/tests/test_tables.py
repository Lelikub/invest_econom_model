"""Regression tests for the verified output tables."""
import csv
from pathlib import Path
import tempfile
import unittest

from src.reporting.tables import export_input_tables
from src.repositories import DataRepository
from src.services.inputs import DataValidationService


class TableTests(unittest.TestCase):
    def test_budget_csv_preserves_annual_and_total_columns(self):
        app = Path(__file__).resolve().parents[1]
        data = DataRepository(app).load()
        service = DataValidationService()
        with tempfile.TemporaryDirectory(dir=app) as folder:
            out = Path(folder)
            (out / "tables").mkdir()
            export_input_tables(out, data, service, service.validate(data))
            with (out / "tables" / "budget.csv").open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(float(rows[0]["non_indexed_year"]), 320)
            self.assertEqual(float(rows[1]["non_indexed_year"]), 0)
            self.assertEqual(float(rows[1]["non_indexed"]), 320)
