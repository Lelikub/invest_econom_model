import unittest
from pathlib import Path

import numpy as np

from src.repositories import DataRepository
from src.services.inputs import DataValidationService
from src.calculators.distributions import budget, loa, marginal, pert_law, pert_shapes


APP = Path(__file__).resolve().parents[1]


class InputTests(unittest.TestCase):
    def setUp(self):
        self.data = DataRepository(APP).load()

    def test_budget_and_stage_gate_controls(self):
        report = DataValidationService().validate(self.data)
        self.assertFalse(any(row.status == "FAIL" for row in report))
        np.testing.assert_allclose([budget(p) for p in self.data.projects],
                                   [800, 540, 950, 550])
        self.assertAlmostEqual(loa(self.data.projects[0]), .6375)
        self.assertAlmostEqual(loa(self.data.projects[3]), .544)

    def test_lognormal_uses_arithmetic_moments(self):
        driver = self.data.drivers[0]
        law = marginal(driver, False)
        self.assertAlmostEqual(law.mean(), driver.sample_mean)
        self.assertAlmostEqual(law.std(), driver.sample_std)
        self.assertNotAlmostEqual(law.ppf(.5), driver.sample_mean)

    def test_truncated_demand(self):
        driver = self.data.drivers[3]
        law = marginal(driver, False)
        self.assertAlmostEqual(law.ppf(0), driver.min_bound)
        self.assertAlmostEqual(law.ppf(1), driver.max_bound)

    def test_exact_pert(self):
        p = self.data.projects[0].pert
        alpha, beta = pert_shapes(p, self.data.settings.pert_lambda)
        self.assertAlmostEqual(alpha, 2)
        self.assertAlmostEqual(beta, 4)
        self.assertAlmostEqual(pert_law(p, 4).mean(), 40 / 3)
        self.assertAlmostEqual(pert_law(p, 4).var(), 512 / 63)
