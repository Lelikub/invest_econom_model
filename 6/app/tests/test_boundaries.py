"""Valid boundary inputs retain independent calculations and explicit N/A."""
from dataclasses import replace
from pathlib import Path
import unittest

import numpy as np

from src.calculators.correlations import CorrelationSanitizer
from src.calculators.monte_carlo import PortfolioMonteCarloEngine
from src.calculators.reserves import analyze_reserves
from src.calculators.risk import RiskMetrics
from src.calculators.stress_test import reverse_stress
from src.repositories import DataRepository
from src.services.simulation import npv_comparison


class BoundariesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = DataRepository(Path(__file__).resolve().parents[1]).load()

    def test_no_passes_preserve_unconditional_results(self):
        p, *other = self.data.projects
        stopped = replace(p, stages=(replace(p.stages[0], pass_probability=0), *p.stages[1:]))
        data = replace(self.data, projects=(stopped,*other),
                       settings=replace(self.data.settings,bootstrap_samples=4))
        model = PortfolioMonteCarloEngine(data)
        base = model.deterministic()
        r = model.evaluate(model.draw(np.eye(len(data.drivers)), n=100))
        output = npv_comparison(data,base,model.deterministic(weighted=True),r)
        empty = next(row for row in output if row["object"]=="SPV" and row["sample"]=="Ворота пройдены")
        self.assertEqual(empty["n"],0)
        self.assertIsNone(empty["mean"])
        size, rows, _ = analyze_reserves(data,base,r)
        self.assertEqual(size["status"],"BLOCKED")
        self.assertIsNone(size["reserve"])
        self.assertGreater(size["quantile_capex_unconditional"],0)
        self.assertEqual([row["status"] for row in rows],["PASS","BLOCKED","BLOCKED"])

    def test_cash_analysis_survives_no_base_debt(self):
        data = replace(self.data, financing=replace(self.data.financing, debt_share_of_total_base_capex=0))
        model = PortfolioMonteCarloEngine(data)
        r = model.evaluate(model.draw(np.eye(len(data.drivers)), n=100))
        covenants, _, profile = RiskMetrics().covenants(data,r)
        self.assertIsNone(profile["p10"])
        self.assertEqual(profile["n"],0)
        self.assertEqual(covenants[0]["status"],"NOT_APPLICABLE")
        self.assertEqual(covenants[2]["status"],"PASS")
        stress = reverse_stress(data,model,CorrelationSanitizer().run(data))
        self.assertTrue(all(row["status"]=="NOT_APPLICABLE" for row in stress))
