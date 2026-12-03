"""Marginals following lecture 11, slides 16–19 and 22–23."""
import numpy as np
from scipy import stats

from ..models import Driver, Pert


class TruncatedLognormal:
    def __init__(self, law, low, high):
        self.law, self.low, self.high = law, low, high
        self.left = law.cdf(low)
        self.width = law.cdf(high) - self.left

    def ppf(self, u):
        return self.law.ppf(self.left + self.width * u)

    def cdf(self, x):
        return np.clip((self.law.cdf(x) - self.left) / self.width, 0, 1)

    def logpdf(self, x):
        return np.where((x >= self.low) & (x <= self.high),
                        self.law.logpdf(x) - np.log(self.width), -np.inf)


def marginal(d: Driver, truncate: bool):
    if d.dist_type == "truncated_normal":
        a, b = (np.array([d.min_bound, d.max_bound]) - d.sample_mean) / d.sample_std
        return stats.truncnorm(a, b, loc=d.sample_mean, scale=d.sample_std)
    sigma2 = np.log1p((d.sample_std / d.sample_mean) ** 2)
    law = stats.lognorm(np.sqrt(sigma2), scale=np.exp(np.log(d.sample_mean) - sigma2 / 2))
    return TruncatedLognormal(law, d.min_bound, d.max_bound) if truncate else law


def pert_shapes(p: Pert, lam: float):
    width = p.max_b - p.min_a
    return (1 + lam * (p.mode_m - p.min_a) / width,
            1 + lam * (p.max_b - p.mode_m) / width)


def pert_law(p: Pert, lam: float):
    return stats.beta(*pert_shapes(p, lam), loc=p.min_a, scale=p.max_b - p.min_a)


def budget(project):
    return sum(s.capex_base for s in project.stages)


def loa(project):
    return float(np.prod([s.pass_probability for s in project.stages]))
