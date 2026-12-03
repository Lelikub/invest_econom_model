import unittest
from pathlib import Path

import numpy as np

from src.calculators.cashflows import irr
from src.calculators.monte_carlo import PortfolioMonteCarloEngine
from src.repositories import DataRepository


class FinanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = DataRepository(Path(__file__).resolve().parents[1]).load()
        cls.engine = PortfolioMonteCarloEngine(cls.data)

    def test_pdf_ground_truth(self):
        r = self.engine.deterministic()
        np.testing.assert_allclose(r.projects.capex.sum(axis=1)[0, :3], [1240, 1600, 0])
        np.testing.assert_allclose(r.finance.draw[0, :3], [744, 960, 0])
        np.testing.assert_allclose(r.finance.interest[0, :3], [0, 93, 213])
        np.testing.assert_allclose(r.finance.principal[0, :3], [0, 0, 1704 / 7])
        np.testing.assert_allclose(r.finance.service[0, :3], [0, 93, 213 + 1704 / 7])
        np.testing.assert_allclose(r.projects.depreciation.sum(axis=1)[0, :3], [0, 60, 347.5])
        np.testing.assert_allclose(r.consolidated_fcf[0, :3], [-1240, -1448.5, 953.125])
        self.assertAlmostEqual(r.finance.equity.sum(), 1136 + 120)

    def test_weighted_capex(self):
        r = self.engine.deterministic(weighted=True)
        self.assertAlmostEqual(r.projects.active_base.sum(), 2553.8)
        self.assertAlmostEqual(r.projects.operating[0, 0], .6375)

    def test_stage_one_failure_keeps_first_capex(self):
        from dataclasses import replace
        s = self.engine.benchmark_scenarios()
        gates = s.gates.copy()
        gates[0, 0, 0] = 0
        r = self.engine.evaluate(replace(s, gates=gates))
        self.assertEqual(r.projects.capex[0, 0].sum(), 180)
        self.assertEqual(r.projects.revenue[0, 0].sum(), 0)
        self.assertEqual(r.projects.depreciation[0, 0].sum(), 0)
        self.assertIsNone(irr(r.projects.fcf[0, 0]))

    def test_stage_two_failure_keeps_both_capex(self):
        from dataclasses import replace
        s = self.engine.benchmark_scenarios()
        gates = s.gates.copy()
        gates[0, 0, 1] = 0
        r = self.engine.evaluate(replace(s, gates=gates))
        self.assertEqual(r.projects.capex[0, 0].sum(), 800)
        self.assertEqual(r.projects.depreciation[0, 0].sum(), 0)

    def test_dividend_policy_and_balance(self):
        r = self.engine.deterministic()
        f = r.finance
        self.assertTrue(np.isnan(f.dscr[0, 0]))
        np.testing.assert_allclose(f.dividends[0, :2], 0)
        self.assertAlmostEqual(f.cash[0, -1], 0)
        self.assertAlmostEqual(f.closing_debt[0, -1], 0)
        self.assertAlmostEqual(f.equity_npv[0], sum(
            v/(1+self.data.financing.cost_of_equity)**t for t, v in enumerate(f.fcfe[0])))

    def test_irr_with_zero_first_period(self):
        self.assertAlmostEqual(irr(np.array([0., -100., 110.])), .1)

    def test_capacity_penalty_and_commissioning_boundaries(self):
        from dataclasses import replace
        s = self.engine.benchmark_scenarios()
        factors = np.repeat(s.factors, 3, axis=0)
        p3 = self.data.projects[2].operations
        trigger = p3.nominal_capacity * p3.semi_fixed_threshold_pct / p3.base_demand
        factors[:, 3] = [trigger, trigger - 1e-8, 2]
        months = np.repeat(s.months, 3, axis=0)
        months[2, 0] += 14
        r = self.engine.evaluate(replace(s, factors=factors, months=months,
                                         gates=np.repeat(s.gates, 3, axis=0)))
        self.assertEqual(r.projects.penalty[0, 2, 2], 0)
        self.assertGreater(r.projects.penalty[1, 2, 2], 0)
        self.assertEqual(r.projects.volume[2, 0, 2], 0)
        self.assertEqual(r.projects.volume[2, 0, 3], self.data.projects[0].operations.nominal_capacity)
        self.assertGreater(r.projects.fixed[2, 0, 2], 0)
        self.assertGreater(r.projects.depreciation[2, 0, 2], 0)
        self.assertTrue(np.all(r.projects.tax >= 0))
