"""Tail risk and covenant inference with explicit loss signs and sample mass."""
import math

import numpy as np
from scipy import stats

from .statistics import summarize_mean


def tail_risk(npv, tail_probability):
    ordered = np.sort(npv)
    if not len(ordered) or not np.isfinite(ordered).all() or not 0 < tail_probability < 1:
        raise ValueError("A finite sample and tail probability in (0, 1) are required")
    mass = tail_probability * len(ordered)
    whole = int(mass)
    fraction = mass - whole
    cutoff = ordered[math.ceil(mass)-1]
    absolute = -cutoff
    average = (ordered[:whole].sum() + fraction * ordered[whole]) / mass
    cvar = -average
    ru = absolute + np.maximum(cutoff - ordered, 0).sum() / mass
    return dict(cutoff_npv=float(cutoff), var=float(absolute), var_relative=float(npv.mean()+absolute),
                cvar=float(cvar), cvar_relative=float(npv.mean()+cvar), cvar_ru=float(ru),
                cvar_naive=float(-ordered[ordered <= cutoff].mean()),
                boundary_count=int((ordered == cutoff).sum()))


def probability_interval(events, n, confidence):
    p = events/n
    z = stats.norm.ppf((1+confidence)/2)
    if min(events, n-events) >= 10:
        margin = z*np.sqrt(p*(1-p)/n)
        return p, float(max(0, p-margin)), float(min(1, p+margin)), "Wald"
    correction = 1+z*z/n
    center = (p+z*z/(2*n))/correction
    margin = z*np.sqrt(p*(1-p)/n+z*z/(4*n*n))/correction
    return p, float(max(0, center-margin)), float(min(1, center+margin)), "Wilson"


def intervals(x, rng, settings, estimator):
    estimates = {name: [] for name in estimator(x)}
    for _ in range(settings.bootstrap_samples):
        sample = x[rng.integers(len(x), size=len(x))]
        for name, value in estimator(sample).items():
            estimates[name].append(value)
    alpha = (1 - settings.confidence)/2
    return {f"{name}_{suffix}": float(q)
            for name, observations in estimates.items()
            for suffix, q in zip(("lo", "hi"), np.quantile(observations, [alpha, 1-alpha]))}


class RiskMetrics:
    def evaluate(self, data, simulation):
        settings = data.settings
        bootstrap_seed = np.random.SeedSequence(data.meta.random_seed).spawn(4)[3]
        rng = np.random.Generator(np.random.PCG64(bootstrap_seed))
        outcomes = [
            *((p.id, simulation.projects.npv[:, j]) for j, p in enumerate(data.projects)),
            ("SPV", simulation.portfolio_npv),
            ("Акционер", simulation.finance.equity_npv),
        ]

        def estimator(x):
            p10, p50, p90 = np.quantile(x, [.1, .5, .9])
            risk = tail_risk(x, settings.tail_probability)
            return dict(p10=float(p10), p50=float(p50), p90=float(p90),
                        **{k: risk[k] for k in ("var", "var_relative", "cvar", "cvar_relative")})

        rows = []
        for name, x in outcomes:
            p, lo, hi, method = probability_interval(int((x < 0).sum()), len(x), settings.confidence)
            estimate = estimator(x)
            estimate.update(tail_risk(x, settings.tail_probability))
            rows.append(dict(object=name, sample="Все", seed=data.meta.random_seed,
                             **summarize_mean(x, settings.confidence), p_negative=p,
                             probability_lo=lo, probability_hi=hi, interval_method=method,
                             **estimate, **intervals(x, rng, settings, estimator)))
        return rows

    def covenants(self, data, result):
        f = result.finance
        debt = data.financing
        n = len(f.cash)
        years = np.arange(data.meta.horizon_years)
        window = (years >= debt.grace_period_years) & (
            years < debt.grace_period_years+debt.repayment_years)
        dscr = f.minimum_dscr[np.isfinite(f.minimum_dscr)]
        configs = (
            ("Lock-up", f.lockup, (f.dscr < debt.covenant_dscr_lockup) & window),
            ("Дефолт", f.default, (f.dscr < debt.default_dscr_threshold) & window),
            ("Кассовый разрыв", f.cash_gap, f.cash < 0),
        )
        rows, first_years = [], []
        for name, indicator, annual in configs:
            p, lo, hi, method = probability_interval(int(indicator.sum()), n, data.settings.confidence)
            applicable = bool(len(dscr) or name == "Кассовый разрыв")
            rows.append(dict(event=name, n=n, count=int(indicator.sum()), probability=p,
                             status="PASS" if applicable else "NOT_APPLICABLE",
                             lo=lo, hi=hi, interval_method=method))
            first = np.where(indicator, annual.argmax(axis=1), -1)
            for t in range(-1, data.meta.horizon_years):
                count = int((first == t).sum())
                p, lo, hi, method = probability_interval(count, n, data.settings.confidence)
                first_years.append(dict(event=name, t="нет" if t == -1 else t, n=n,
                                        count=count, probability=p, lo=lo, hi=hi, method=method))
        negative = result.portfolio_npv < 0
        for name, indicator in (("Дефолт и NPV<0", f.default & negative),
                                ("Разрыв и NPV<0", f.cash_gap & negative),
                                ("Дефолт и разрыв", f.default & f.cash_gap)):
            p, lo, hi, method = probability_interval(int(indicator.sum()), n, data.settings.confidence)
            rows.append(dict(event=name, n=n, count=int(indicator.sum()), probability=p,
                             lo=lo, hi=hi, interval_method=method))
        rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence(
            [data.meta.random_seed, 58])))
        def q10(x):
            return dict(p10=float(np.quantile(x, .1)))
        if len(dscr):
            profile = dict(n=len(dscr), status="PASS", **q10(dscr),
                           **intervals(dscr, rng, data.settings, q10))
        else:
            profile = dict(n=0, status="NOT_APPLICABLE", p10=None, p10_lo=None, p10_hi=None)
        return rows, first_years, profile


def dependence_tests(data, engine, result, corr):
    n = len(data.drivers)
    rho = data.settings.high_correlation
    cases = (
        ("Исходная модель", result),
        ("Единичная латентная R", engine.evaluate(engine.draw(np.eye(n)))),
        ("Латентная ρ=0,99", engine.evaluate(engine.draw((1-rho)*np.eye(n)+rho*np.ones((n,n))))),
    )
    rows = []
    for case, r in cases:
        np.testing.assert_array_equal(result.scenarios.gates, r.scenarios.gates)
        np.testing.assert_array_equal(result.scenarios.months, r.scenarios.months)
        x = r.portfolio_npv
        driver_rho = np.corrcoef(r.scenarios.factors, rowvar=False)[np.triu_indices(n,1)]
        proj_rho = np.corrcoef(r.projects.npv, rowvar=False)[np.triu_indices(len(data.projects),1)]
        rows.append(dict(case=case, n=len(x), mean=float(x.mean()), variance=float(x.var(ddof=1)),
                         std=float(x.std(ddof=1)), p_negative=float(np.mean(x < 0)),
                         avg_project_rho=float(proj_rho.mean()),
                         min_diff_driver_rho=float(driver_rho.min()), max_diff_driver_rho=float(driver_rho.max()),
                         **tail_risk(x, data.settings.tail_probability)))
    return rows
