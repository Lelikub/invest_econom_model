import unittest

import numpy as np

from src.calculators.risk import tail_risk, probability_interval


class RiskTests(unittest.TestCase):
    def test_fractional_atom(self):
        x = np.array([-100, -30, -30, 0, 100])
        m = tail_risk(x, .30)
        self.assertAlmostEqual(m["var"], 30)
        self.assertAlmostEqual(m["cvar"], 230 / 3)
        self.assertAlmostEqual(m["cvar_ru"], 230 / 3)
        self.assertAlmostEqual(m["cvar_naive"], 160 / 3)

    def test_absolutely_profitable_tail_is_negative_loss(self):
        m = tail_risk(np.arange(1, 21), .05)
        self.assertEqual(m["var"], -1)
        self.assertEqual(m["cvar"], -1)
        self.assertEqual(m["var_relative"], 9.5)

    def test_wilson_rare_event_is_finite(self):
        p, lo, hi, method = probability_interval(0, 20000, .95)
        self.assertEqual(p, 0)
        self.assertAlmostEqual(lo, 0)
        self.assertGreater(hi, 0)
        self.assertEqual(method, "Wilson")
