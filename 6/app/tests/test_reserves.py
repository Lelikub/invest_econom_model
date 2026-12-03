import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from src.calculators.financing import DebtWaterfall
from src.calculators.monte_carlo import PortfolioMonteCarloEngine
from src.calculators.reserves import analyze_reserves, overrun_bases
from src.models import Scenarios
from src.repositories import DataRepository


APP = Path(__file__).resolve().parents[1]


class ReserveTests(unittest.TestCase):
    def setUp(self):
        data = DataRepository(APP).load()
        self.data = replace(data, settings=replace(data.settings, bootstrap_samples=30))
        self.engine = PortfolioMonteCarloEngine(self.data)
        self.base = self.engine.deterministic()

    def test_annual_positive_preserves_overrun_even_with_an_offsetting_underrun(self):
        values = overrun_bases(np.array([[120., 60.]]),
                               np.array([[80., 100.]]), np.array([100., 100.]))
        self.assertAlmostEqual(values["active_annual_positive"][0], 40)
        self.assertAlmostEqual(values["active_net_positive"][0], 0)
        self.assertAlmostEqual(values["fixed_annual_positive"][0], 20)
        self.assertAlmostEqual(values["fixed_net_positive"][0], 0)

    def test_sizing_conditions_on_every_gate_and_keeps_mc_capex_unchanged(self):
        base = self.base.scenarios
        factors = np.repeat(base.factors, 4, axis=0)
        factors[:, (0, 2)] = np.array([1.25, 1.5, 1.0, 1.0])[:, None]
        gates = np.repeat(base.gates, 4, axis=0)
        gates[2, 0, 0] = 0
        gates[3, 3, 1] = 0
        scenarios = Scenarios(factors, np.repeat(base.months, 4, axis=0), gates)
        sim = self.engine.evaluate(scenarios)
        sizing, comparison, projects = analyze_reserves(self.data, self.base, sim)
        budget = self.base.projects.active_base.sum()
        expected = np.quantile(sim.projects.capex[:2].sum(axis=(1, 2)),
                               self.data.reserve.target_coverage_quantile) - budget
        self.assertEqual(sizing["n_all_gates"], 2)
        self.assertAlmostEqual(sizing["reserve"], expected)
        rows = {r["case"]: r for r in comparison}
        self.assertAlmostEqual(rows["contingency"]["portfolio_npv"], rows["base"]["portfolio_npv"])
        self.assertAlmostEqual(rows["contingency"]["p10_dscr"], rows["base"]["p10_dscr"])
        self.assertLess(rows["contingency"]["det_portfolio_npv"], rows["base"]["det_portfolio_npv"])
        self.assertAlmostEqual(rows["standby"]["det_portfolio_npv"], rows["base"]["det_portfolio_npv"])
        self.assertAlmostEqual(sum(p["allocated_reserve"] for p in projects if p["case"] == "contingency"), expected)

    def test_standby_uses_undrawn_limit_after_draw_and_interest_on_opening(self):
        scenario = self.base.scenarios
        factors = scenario.factors.copy()
        factors[:, (0, 2)] = 2
        scenario = replace(scenario, factors=factors)
        ledger = DebtWaterfall().calculate(self.data, self.engine.evaluate(scenario).projects, facility=1500)
        rule = self.data.reserve
        draw0, draw1 = ledger.facility_draw[0, :2]
        self.assertGreater(draw0, 0)
        self.assertGreater(draw1, 0)
        self.assertLessEqual(draw0 + draw1, 1500)
        self.assertAlmostEqual(ledger.fee[0, 0], (1500 - draw0) * rule.standby_facility_commitment_fee)
        self.assertAlmostEqual(ledger.fee[0, 1], (1500 - draw0 - draw1) * rule.standby_facility_commitment_fee)
        self.assertEqual(ledger.facility_interest[0, 0], 0)
        self.assertAlmostEqual(ledger.facility_interest[0, 1], draw0 * rule.standby_facility_drawn_rate)
        self.assertAlmostEqual(ledger.facility_principal.sum(), draw0 + draw1)
