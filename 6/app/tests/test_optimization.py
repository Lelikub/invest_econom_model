import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from src.calculators.correlations import CorrelationSanitizer
from src.calculators.monte_carlo import PortfolioMonteCarloEngine
from src.calculators.optimization import optimize_weights
from src.repositories import DataRepository


class OptimizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = DataRepository(Path(__file__).resolve().parents[1]).load()
        cls.data = replace(source, settings=replace(source.settings, cloud_size=40,
                                                   portfolio_starts=7))
        engine = PortfolioMonteCarloEngine(cls.data)
        latent = CorrelationSanitizer().run(cls.data).latent
        cls.training = engine.evaluate(engine.draw(latent, n=1007))
        cls.validation = engine.evaluate(engine.draw(latent, seed=1907, n=913))
        cls.comparison, cls.cloud = optimize_weights(cls.data, cls.training, cls.validation)

    def test_base_preserves_sum_of_project_values(self):
        base = next(r for r in self.comparison if r["sample"] == "training" and r["case"] == "base")
        straight_sum = self.training.projects.npv.sum(axis=1)
        self.assertAlmostEqual(base["mean"], np.mean(straight_sum), places=9)
        self.assertAlmostEqual(base["std"], np.std(straight_sum, ddof=1), places=9)
        self.assertEqual(list(self.training.projects.npv.shape), [1007, 4])
        tail_count = len(straight_sum) * self.data.settings.tail_probability
        integral = int(tail_count)
        ordered = np.sort(straight_sum)
        lower_tail = (ordered[:integral].sum() + (tail_count-integral)*ordered[integral]) / tail_count
        self.assertAlmostEqual(base["cvar"], -lower_tail, places=9)
        self.assertAlmostEqual(base["cvar_relative"], base["mean"]-lower_tail, places=9)

    def test_simplex_and_candidates(self):
        train = {r["case"]: r for r in self.comparison if r["sample"] == "training"}
        self.assertEqual(len(self.cloud), self.data.settings.cloud_size)
        self.assertEqual(len(train), 7)
        for r in [*train.values(), *self.cloud]:
            weights = [r[p.id] for p in self.data.projects]
            self.assertAlmostEqual(sum(weights), 1.0, places=9)
            self.assertGreaterEqual(min(weights), 0.0)
        for criterion in ("sharpe", "rorac"):
            competitors = [train["base"], *[v for k, v in train.items() if k.startswith("corner_")],
                           *self.cloud]
            self.assertGreaterEqual(train[criterion][criterion] + 1e-10,
                                    max(r[criterion] for r in competitors))

    def test_out_of_sample_evaluates_same_weights(self):
        for case in ("base", "sharpe", "rorac"):
            train, validation = (next(r for r in self.comparison if r["case"] == case and
                                      r["sample"] == name) for name in ("training", "validation"))
            self.assertEqual(validation["n"], 913)
            self.assertEqual(train["n"], 1007)
            for p in self.data.projects:
                self.assertEqual(train[p.id], validation[p.id])
            self.assertNotEqual(train["mean"], validation["mean"])

    def test_out_of_sample_paired_intervals(self):
        baseline = next(r for r in self.comparison if r["sample"] == "validation" and r["case"] == "base")
        for key in ("mean", "std", "cvar", "sharpe", "rorac"):
            self.assertEqual(baseline[f"delta_{key}_lo"], 0)
            self.assertEqual(baseline[f"delta_{key}_hi"], 0)
        fitted = next(r for r in self.comparison if r["sample"] == "validation" and r["case"] == "sharpe")
        self.assertAlmostEqual(fitted["delta_mean"], fitted["mean"]-baseline["mean"])
        self.assertLess(fitted["delta_mean_lo"], fitted["delta_mean_hi"])
        self.assertLess(fitted["sharpe_lo"], fitted["sharpe_hi"])

    def test_undefined_ratios_for_constant_payouts(self):
        values = np.full_like(self.training.projects.npv, 5)
        constant = replace(self.training, projects=replace(self.training.projects, npv=values))
        training, _ = optimize_weights(self.data, constant, self.validation)
        base = next(r for r in training if r["case"] == "base" and r["sample"] == "training")
        self.assertIsNone(base["sharpe"])
        self.assertIsNone(base["rorac"])
