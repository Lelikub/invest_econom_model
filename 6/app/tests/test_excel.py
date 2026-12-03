import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook

from src.calculators.monte_carlo import PortfolioMonteCarloEngine
from src.reporting.excel import generate, reconcile
from src.repositories import DataRepository


APP = Path(__file__).resolve().parents[1]


class GroundTruthTests(unittest.TestCase):
    def setUp(self):
        self.data = DataRepository(APP).load()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "Ground_Truth.xlsx"
        generate(self.path, self.data)

    def test_book_links_annual_formulas_to_sources_in_both_modes(self):
        workbook = load_workbook(self.path)
        self.addCleanup(workbook.close)
        self.assertEqual(workbook.sheetnames,
                         ["Base", "Weighted", "Debt", "Inputs", "Drivers", "Expert Pearson", "Comparison"])
        for sheet in ("Base", "Weighted"):
            cells = [cell for row in workbook[sheet] for cell in row if cell.data_type == "f"]
            self.assertTrue(any("Drivers!" in cell.value for cell in cells))
            self.assertTrue(any("Inputs!" in cell.value for cell in cells))
        with ZipFile(self.path) as archive:
            charts = [item for item in archive.namelist() if item.startswith("xl/charts/chart")]
            self.assertEqual(len(charts), 2)

    def test_no_native_caches_are_recorded_as_not_executed(self):
        engine = PortfolioMonteCarloEngine(self.data)
        base, weighted = engine.deterministic(), engine.deterministic(weighted=True)
        skipped = reconcile(self.path, self.data, base, weighted, recalculated=False)
        self.assertEqual({row["status"] for row in skipped}, {"NOT_EXECUTED"})
        self.assertEqual(len([row for row in skipped if row["reference"] == "PDF p.5"]), 21)
        unchecked = reconcile(self.path, self.data, base, weighted, recalculated=True)
        self.assertTrue(any(row["metric"] == "npv" and row["status"] == "FAIL" for row in unchecked))
