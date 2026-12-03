import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from src.calculators.correlations import CorrelationSanitizer
from src.calculators.monte_carlo import PortfolioMonteCarloEngine
from src.calculators.stress_test import reverse_stress
from src.repositories import DataRepository


class ReverseStressTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = DataRepository(Path(__file__).resolve().parents[1]).load()
        cls.engine = PortfolioMonteCarloEngine(cls.data)
        cls.correlation = CorrelationSanitizer().run(cls.data)

    def test_selected_points_are_feasible_when_recomputed(self):
        rows = reverse_stress(self.data, self.engine, self.correlation)
        best = {row["metric"]: row for row in rows if row["selected"]}
        self.assertEqual(set(best), {"mahalanobis", "diagonal"})
        self.assertGreater(rows[0]["baseline_min_dscr"], self.data.financing.default_dscr_threshold)
        self.assertEqual(len(rows), 4)
        self.assertLess(rows[0]["threshold_probe_below_dscr"], rows[0]["threshold_probe_above_dscr"])
        for row in best.values():
            factors = np.array([row[f"factor_{d.driver_id.split('_')[0]}"] for d in self.data.drivers])
            self.assertTrue(all(d.min_bound <= x <= d.max_bound for d, x in zip(self.data.drivers, factors)))
            scenario = self.engine.benchmark_scenarios()
            flows = self.engine.evaluate(replace(scenario, factors=factors[None, :])).finance
            self.assertLessEqual(flows.minimum_dscr[0], self.data.financing.default_dscr_threshold)
            self.assertAlmostEqual(row["minimum_dscr"], flows.minimum_dscr[0], places=12)
            self.assertEqual(row["year"], int(flows.minimum_year[0]))
            self.assertTrue(np.isfinite(row["joint_log_density"]))
            self.assertAlmostEqual(row["cfads_mln"] / row["debt_service_mln"], row["minimum_dscr"])
        self.assertLessEqual(best["mahalanobis"]["norm_mahalanobis"],
                             best["diagonal"]["norm_mahalanobis"] + 1e-6)
        self.assertLessEqual(best["diagonal"]["norm_diagonal"],
                             best["mahalanobis"]["norm_diagonal"] + 1e-6)

    def test_base_already_below_default_threshold_has_zero_distance(self):
        data = replace(self.data, financing=replace(self.data.financing,
            default_dscr_threshold=3.0, covenant_dscr_lockup=3.1))
        rows = reverse_stress(data, PortfolioMonteCarloEngine(data), self.correlation)
        best = [row for row in rows if row["selected"]]
        self.assertEqual(len(best), 2)
        for row in best:
            self.assertEqual(row["status"], "BASE_DEFAULT")
            self.assertEqual(row["norm_diagonal"], 0)
            self.assertEqual(row["norm_mahalanobis"], 0)
