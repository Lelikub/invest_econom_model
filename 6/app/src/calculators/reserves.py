"""Reserve sizing and paired financing counterfactuals for fixed sampled paths."""
from dataclasses import replace

import numpy as np
from scipy import stats

from ..models import PortfolioData, SimulationResult
from .cashflows import TaxCalculator, discount
from .financing import DebtWaterfall


def overrun_bases(actual, active, fixed):
    """Annual positive and net positive overruns, with two budget references."""
    result = {}
    for label, budget in (("active", active), ("fixed", fixed)):
        difference = actual - budget
        result[f"{label}_annual_positive"] = np.maximum(difference, 0).sum(axis=1)
        result[f"{label}_net_positive"] = np.maximum(difference.sum(axis=1), 0)
    return result


def _limits(dist, confidence):
    alpha = (1 - confidence) / 2
    finite = np.asarray(dist)[np.isfinite(dist)]
    if not len(finite):
        return None, None
    return tuple(map(float, np.quantile(finite, [alpha, 1 - alpha])))


def _quantile(values, q):
    finite = np.asarray(values)[np.isfinite(values)]
    return float(np.quantile(finite, q)) if len(finite) else np.nan


def _finite(value):
    return float(value) if np.isfinite(value) else None


def _interval_columns(row, name, interval):
    row[f"{name}_lo"] = _finite(interval[0]) if interval[0] is not None else None
    row[f"{name}_hi"] = _finite(interval[1]) if interval[1] is not None else None


def _sizing(data, base, sim, rng):
    rule, opts = data.reserve, data.settings
    actual = sim.projects.capex.sum(axis=1)
    active = sim.projects.active_base.sum(axis=1)
    fixed = base.projects.active_base[0].sum(axis=0)
    total = actual.sum(axis=1)
    budget = float(fixed.sum())
    all_gates = np.all(sim.projects.operating == 1, axis=1)
    pool = total[all_gates] if rule.quantile_conditioning == "conditional_on_stage_gate_pass" else total
    q = rule.target_coverage_quantile
    quantile = _quantile(pool, q)
    reserve = max(quantile - budget, 0.0) if len(pool) else None
    bases = overrun_bases(actual, active, fixed)
    pools = {"quantile_capex_unconditional": total}
    if len(pool):
        pools["quantile_capex"] = pool
    if np.any(all_gates):
        pools["quantile_capex_conditional"] = total[all_gates]
    samples = {
        label: np.array([_quantile(values[rng.integers(len(values), size=len(values))], q)
                         for _ in range(opts.bootstrap_samples)])
        for label, values in pools.items()
    }
    header = dict(n=len(total), seed=data.meta.random_seed, confidence=opts.confidence,
                  bootstrap_samples=opts.bootstrap_samples, n_all_gates=int(all_gates.sum()),
                  sizing_n=len(pool), sizing_condition=rule.quantile_conditioning, quantile=q,
                  budget=budget, reserve=reserve, quantile_capex=_finite(quantile),
                  status="PASS" if len(pool) else "BLOCKED",
                  reason=None if len(pool) else "No complete Stage-Gate scenarios for CAPEX sizing",
                  quantile_capex_conditional=_finite(_quantile(total[all_gates], q)),
                  quantile_capex_unconditional=_quantile(total, q),
                  excess_capex_unfloored=_finite(quantile - budget),
                  p_covered_at_budget_plus_reserve=(float(np.mean(pool <= budget + reserve))
                                                     if len(pool) else None),
                  standby_overrun_basis=rule.standby_overrun_basis)
    for label, replicas in samples.items():
        _interval_columns(header, label, _limits(replicas, opts.confidence))
    reserve_draws = np.maximum(samples.get("quantile_capex", np.array([])) - budget, 0)
    _interval_columns(header, "reserve", _limits(reserve_draws, opts.confidence))
    for label, values in bases.items():
        header[f"{label}_mean"] = float(values.mean())
        header[f"{label}_quantile"] = _quantile(values, q)
        header[f"{label}_quantile_all_gates"] = _finite(_quantile(values[all_gates], q))
    for reference in ("active", "fixed"):
        extra = bases[f"{reference}_annual_positive"] - bases[f"{reference}_net_positive"]
        header[f"{reference}_annual_minus_net_mean"] = float(extra.mean())
        header[f"{reference}_annual_minus_net_probability"] = float(np.mean(extra > 0))
    demand = {"annual_positive_overrun": "active_annual_positive", "net_positive_overrun": "active_net_positive"}
    return header, bases[demand[rule.standby_overrun_basis]]


def _deterministic_contingency(data, base, reserve):
    original = base.projects
    add_capex = reserve * original.active_base / original.active_base.sum()
    periods = np.arange(data.meta.horizon_years)
    opex_dates = [p.operations for p in data.projects]
    age = periods - np.array([o.start_year for o in opex_dates])[:, None]
    life = np.array([o.depreciation_years for o in opex_dates])[:, None]
    depreciable = (age >= 0) & (age < life)
    add_dep = add_capex.sum(axis=2)[:, :, None] * depreciable / life
    capex = original.capex + add_capex
    dep = original.depreciation + add_dep
    ebit = original.ebitda - dep
    tax = TaxCalculator.evaluate(ebit, data.meta.tax_rate)
    fcf = original.ebitda - tax - capex
    npv = discount(fcf, data.meta.wacc)
    project = replace(original, capex=capex, depreciation=dep, ebit=ebit, tax=tax, fcf=fcf, npv=npv)
    spv_tax = TaxCalculator.evaluate(ebit.sum(axis=1), data.meta.tax_rate)
    spv_npv = discount((original.ebitda - capex).sum(axis=1) - spv_tax, data.meta.wacc)
    finance = DebtWaterfall().calculate(data, project, contingency=reserve)
    return project.npv[0], float(spv_npv[0]), finance, add_capex.sum(axis=(0, 2))


def _metric_arrays(finance, cost, use, uncovered):
    return {
        "equity_npv": finance.equity_npv,
        "p_cash_gap": finance.cash_gap.astype(float),
        "p_default": finance.default.astype(float),
        "p_lockup": finance.lockup.astype(float),
        "p10_dscr": finance.minimum_dscr,
        "pv_cost": cost,
        "mean_used": use,
        "p_use": (use > 0).astype(float),
        "mean_uncovered": uncovered,
        "p_uncovered": (uncovered > 0).astype(float),
    }


def _summaries(array, rng, replicates):
    names = tuple(array[0])
    cube = np.stack([np.column_stack([case[name] for name in names]) for case in array])
    index_p10 = names.index("p10_dscr")

    def summarize(sample):
        values = sample.mean(axis=1)
        values[:, index_p10] = [_quantile(ds, .1) for ds in sample[:, :, index_p10]]
        return values

    estimate = summarize(cube)
    samples = np.stack([summarize(cube[:, rng.integers(cube.shape[1], size=cube.shape[1]), :])
                        for _ in range(replicates)])
    return names, estimate, samples


def _probability_interval(frequency, n, confidence):
    """Wilson interval remains informative at p=0 and p=1."""
    z = stats.norm.ppf((1 + confidence) / 2)
    denominator = 1 + z**2 / n
    center = (frequency + z**2 / (2 * n)) / denominator
    half = z * np.sqrt(frequency * (1 - frequency) / n + z**2 / (4 * n**2)) / denominator
    return max(0., center - half), min(1., center + half)


def analyze_reserves(data: PortfolioData, base: SimulationResult, simulation: SimulationResult):
    """Return size diagnostics, matched-case comparisons, and project-level NPV."""
    confidence = data.settings.confidence
    rng_sizing, rng_comparison = [np.random.Generator(np.random.PCG64(stream))
                                  for stream in np.random.SeedSequence([data.meta.random_seed, 64]).spawn(2)]
    header, requirement = _sizing(data, base, simulation, rng_sizing)
    blocked = header["reserve"] is None
    reserve = 0 if blocked else header["reserve"]
    risk_spv = simulation.portfolio_npv
    risk_project = simulation.projects.npv
    n = len(risk_spv)
    no_instrument = simulation.finance
    waterfall = DebtWaterfall()
    contingency = waterfall.calculate(data, simulation.projects, contingency=reserve)
    standby = waterfall.calculate(data, simulation.projects, facility=reserve)
    det_contingency_project, det_contingency_spv, det_contingency, allocation = \
        _deterministic_contingency(data, base, reserve)
    det_standby = waterfall.calculate(data, base.projects, facility=reserve)
    det_project = base.projects.npv[0]
    det_spv = float(base.portfolio_npv[0])
    rate = data.financing.cost_of_equity
    maturity = data.financing.dividend_policy.terminal_cash_sweep_year
    locked_equity_pv_cost = reserve * (1 - (1 + rate) ** -maturity)
    standby_fee_pv = discount(standby.fee, rate)
    standby_interest_pv = discount(standby.facility_interest, rate)
    shield = discount(no_instrument.operating_tax - standby.operating_tax, rate)
    standby_pv_cost = standby_fee_pv + standby_interest_pv - shield
    det_standby_pv_cost = discount(
        det_standby.fee + det_standby.facility_interest - base.finance.operating_tax + det_standby.operating_tax,
        rate,
    )[0]
    header.update(standby_mean_pv_fee=float(standby_fee_pv.mean()),
                  standby_mean_pv_interest=float(standby_interest_pv.mean()),
                  standby_mean_pv_tax_shield=float(shield.mean()),
                  contingency_nominal_pv_lockup=locked_equity_pv_cost)
    uses = (np.zeros(n), np.minimum(requirement, reserve), standby.facility_draw.sum(axis=1))
    costs = (np.zeros(n), np.full(n, locked_equity_pv_cost), standby_pv_cost)
    ledgers = (no_instrument, contingency, standby)
    metrics = [_metric_arrays(ledger, cost, used, np.maximum(requirement - used, 0))
               for ledger, cost, used in zip(ledgers, costs, uses, strict=True)]
    names, estimates, bootstrap = _summaries(metrics, rng_comparison, data.settings.bootstrap_samples)
    cases = (
        ("base", det_project, det_spv, base.finance, np.zeros_like(allocation), 0.0, "none"),
        ("contingency", det_contingency_project, det_contingency_spv, det_contingency, allocation,
         locked_equity_pv_cost, "nominal CAPEX overrun covered by prefunded reserve"),
        ("standby", det_project, det_spv, det_standby, np.zeros_like(allocation),
         det_standby_pv_cost, "actual contractual draw"),
    )
    comparison = []
    by_project = []
    z = stats.norm.ppf((1 + confidence) / 2)
    z_mean = z / np.sqrt(n)
    for i, (name, project_npv, spv, finance, allocated, det_cost, usage_definition) in enumerate(cases):
        limit = reserve if name != "base" else 0.0
        if blocked and i > 0:
            comparison.append(dict(case=name, status="BLOCKED", reason=header["reason"],
                                   n=n, seed=data.meta.random_seed))
            continue
        row = dict(case=name, status="PASS", n=n, seed=data.meta.random_seed, confidence=confidence,
                   project_npv=float(risk_project.sum(axis=1).mean()),
                   portfolio_npv=float(risk_spv.mean()),
                   det_project_npv=float(project_npv.sum()), det_portfolio_npv=spv,
                   det_equity_npv=float(finance.equity_npv[0]),
                   det_min_dscr=_finite(finance.minimum_dscr[0]),
                   det_cash_gap=bool(finance.cash_gap[0]),
                   det_pv_cost=float(det_cost), instrument_limit=limit,
                   mean_unused_limit=float(limit - uses[i].mean()), usage_definition=usage_definition)
        for key, values in (("project_npv", risk_project.sum(axis=1)), ("portfolio_npv", risk_spv)):
            half = float(np.std(values, ddof=1) * z_mean) if n > 1 else np.nan
            _interval_columns(row, key, (row[key] - half, row[key] + half))
        for j, key in enumerate(names):
            estimate = estimates[i, j]
            row[key] = _finite(estimate)
            interval = (_probability_interval(estimate, n, confidence) if key.startswith("p_")
                        else _limits(bootstrap[:, i, j], confidence))
            _interval_columns(row, key, interval)
            row[f"delta_{key}"] = _finite(estimate - estimates[0, j])
            _interval_columns(row, f"delta_{key}", _limits(bootstrap[:, i, j] - bootstrap[:, 0, j], confidence))
        comparison.append(row)
        for j, p in enumerate(data.projects):
            mean = float(risk_project[:, j].mean())
            half = float(np.std(risk_project[:, j], ddof=1) * z_mean) if n > 1 else np.nan
            by_project.append(dict(case=name, project=p.id, n=n, seed=data.meta.random_seed,
                                   confidence=confidence, allocated_reserve=float(allocated[j]),
                                   det_npv=float(project_npv[j]), det_delta_npv=float(project_npv[j] - det_project[j]),
                                   mc_npv=mean, mc_npv_lo=_finite(mean - half), mc_npv_hi=_finite(mean + half)))
    return header, comparison, by_project
