import unittest
from pathlib import Path

import numpy as np

from src.calculators.correlations import CorrelationSanitizer
from src.calculators.monte_carlo import PortfolioMonteCarloEngine
from src.repositories import DataRepository


class SimulationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = DataRepository(Path(__file__).resolve().parents[1]).load()
        cls.engine = PortfolioMonteCarloEngine(cls.data)
        cls.result = CorrelationSanitizer().run(cls.data)

    def test_strict_pd_and_conflicting_pair(self):
        r = self.result
        self.assertIn("positive definite", r.raw_cholesky)
        self.assertEqual(len(r.triples), 10)
        self.assertIn(("F2_Petrochem_Monomer", "F3_EPC_Services"), r.corridors)
        for matrix in (r.target, r.shifted, r.latent):
            factor = np.linalg.cholesky(matrix)
            np.testing.assert_allclose(factor @ factor.T, matrix, atol=1e-12)
            np.testing.assert_allclose(matrix.diagonal(), 1)
        self.assertLess(np.linalg.norm(r.target - self.data.correlations.expert),
                        np.linalg.norm(r.shifted - self.data.correlations.expert))

    def test_randomness_and_gate_frequency(self):
        a = self.engine.draw(self.result.latent)
        b = self.engine.draw(self.result.latent)
        for name in ("factors", "months", "gates"):
            np.testing.assert_array_equal(getattr(a, name), getattr(b, name))
        d = self.data.drivers[3]
        self.assertTrue(np.all((a.factors[:, 3] >= d.min_bound) & (a.factors[:, 3] <= d.max_bound)))
        self.assertTrue(np.all(a.factors > 0))
        for j, p in enumerate(self.data.projects):
            for i, stage in enumerate(p.stages):
                proportion = a.gates[:, j, i].mean()
                q = stage.pass_probability
                self.assertLessEqual(abs(proportion - q), 4 * np.sqrt(q * (1-q) / len(a.gates)))
        np.testing.assert_allclose(np.corrcoef(a.factors, rowvar=False), self.result.expected, atol=.035)

    def test_simulation_ledger(self):
        r = self.engine.evaluate(self.engine.draw(self.result.latent))
        f = r.finance
        p = r.projects
        capex = p.capex.sum(axis=1)
        opening_cash = np.column_stack((np.zeros(len(capex)), f.cash[:, :-1]))
        np.testing.assert_allclose(f.cash, opening_cash + f.draw + f.equity +
                                   p.ebitda.sum(axis=1) - f.operating_tax - capex -
                                   f.service - f.dividends, atol=1e-9)
        np.testing.assert_allclose(f.closing_debt, f.opening_debt + f.draw - f.principal, atol=1e-9)
        self.assertTrue(np.all(np.isfinite(r.portfolio_npv)))
        self.assertTrue(np.all(p.utilization <= 1))
        self.assertTrue(np.all(p.tax >= 0))
        self.assertTrue(np.all(p.depreciation.sum(axis=-1)[p.operating == 0] == 0))
