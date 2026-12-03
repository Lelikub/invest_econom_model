"""Paired experiments and diagnostics on one scenario population."""
from dataclasses import fields, replace
from itertools import combinations

import numpy as np
from ..calculators.distributions import marginal, pert_law
from ..calculators.correlations import CopulaPearson
from ..calculators.monte_carlo import PortfolioMonteCarloEngine
from ..calculators.statistics import summarize_mean
from ..models import ScenarioOptions


def npv_comparison(data, base, weighted, simulation):
    s = simulation
    rows = []
    active = s.projects.operating == 1
    for name, a, b, x, mask in (
        *((p.id, base.projects.npv[0, j], weighted.projects.npv[0, j],
           s.projects.npv[:, j], active[:, j]) for j, p in enumerate(data.projects)),
        ("SPV", base.portfolio_npv[0], weighted.portfolio_npv[0], s.portfolio_npv,
         active.all(axis=1)),
        ("Акционер", base.finance.equity_npv[0], weighted.finance.equity_npv[0],
         s.finance.equity_npv, active.all(axis=1)),
    ):
        for label, sample in (("Все", x), ("Ворота пройдены", x[mask])):
            rows.append(dict(object=name, sample=label, base=a, weighted=b,
                             **summarize_mean(sample, data.settings.confidence)))
    return rows


def decomposition(data, engine, base, weighted, simulation):
    """Use matched binary gate paths to isolate nonlinearities from gate sampling noise."""
    scenarios = simulation.scenarios
    n = len(scenarios.factors)
    benchmark = engine.benchmark_scenarios()
    base_gate = engine.evaluate(replace(scenarios,
        factors=np.broadcast_to(benchmark.factors, scenarios.factors.shape),
        months=np.broadcast_to(benchmark.months, scenarios.months.shape)))
    means = engine.benchmark_scenarios(means=True)
    mean_gate = engine.evaluate(replace(scenarios,
        factors=np.broadcast_to(means.factors, scenarios.factors.shape),
        months=np.broadcast_to(means.months, scenarios.months.shape)))
    base_unconsolidated = base.projects.npv[0].sum()
    base_tax_interaction = base.portfolio_npv[0] - base_unconsolidated
    rows = []
    for j, label in enumerate([p.id for p in data.projects] + ["SPV"]):
        if j == len(data.projects):
            v0 = base.portfolio_npv[0]
            a, b, c = [r.projects.npv.sum(axis=1) for r in (base_gate, mean_gate, simulation)]
            d = simulation.portfolio_npv - c - base_tax_interaction
            end = simulation.portfolio_npv
            control = weighted.portfolio_npv[0]
        else:
            v0 = base.projects.npv[0, j]
            a, b, c = [r.projects.npv[:, j] for r in (base_gate, mean_gate, simulation)]
            d = np.zeros(n)
            end = c
            control = weighted.projects.npv[0, j]
            base_unconsolidated = v0
        changes = [a-base_unconsolidated, b-a, c-b, d]
        np.testing.assert_allclose(v0+sum(changes), end, atol=1e-8, rtol=0)
        level = v0
        for effect, change in zip(("Stage-Gate", "Сдвиг входов", "Нелинейность", "Консолидация"), changes):
            metrics = summarize_mean(change, data.settings.confidence)
            level += metrics["mean"]
            rows.append(dict(object=label, effect=effect, base=v0, level=level, weighted=control,
                             **metrics))
        # Restore the portfolio sum for the final object.
        base_unconsolidated = base.projects.npv[0].sum()
    return rows


def nonlinearities(data, engine, simulation):
    cases = (
        ("Без потолка мощности", ScenarioOptions(capacity_ceiling=False)),
        ("Без штрафа P3", ScenarioOptions(semifixed_penalty=False)),
        ("Плоский налог", ScenarioOptions(flat_tax=True)),
    )
    rows = []
    for name, options in cases:
        alternative = engine.evaluate(simulation.scenarios, options)
        diff = alternative.portfolio_npv - simulation.portfolio_npv
        rows.append(dict(case=name, mean_npv=alternative.portfolio_npv.mean(),
                         **summarize_mean(diff, data.settings.confidence)))
    return rows


def convention_sensitivities(data, engine, result, latent):
    """Toggle one source flag at a time with the same PCG64 primitives."""
    conventions = data.meta.model_conventions
    configured_alternatives = {
        "stage_gate_position": "beginning_of_stage" if conventions.stage_gate_position == "end_of_stage"
                               else "end_of_stage",
        "price_pass_through_formula": "additive" if conventions.price_pass_through_formula == "multiplicative"
                                      else "multiplicative",
    }
    rows = []
    for field in fields(conventions):
        k = field.name
        old = getattr(conventions, k)
        new = configured_alternatives[k] if k in configured_alternatives else not old
        variant = replace(conventions, **{k: new})
        alternative_engine = PortfolioMonteCarloEngine(replace(
            data, meta=replace(data.meta, model_conventions=variant)))
        inputs = (alternative_engine.draw(latent) if k == "truncate_lognormals_in_mc"
                  else result.scenarios)
        changed = alternative_engine.evaluate(inputs)
        delta = changed.portfolio_npv - result.portfolio_npv
        rows.append(dict(convention=k, source=old, toggled=new, changed_paths=int((abs(delta)>1e-8).sum()),
                         max_abs_delta=float(abs(delta).max()),
                         **summarize_mean(delta, data.settings.confidence)))
    return rows


def simulation_diagnostics(data, result, corr):
    x = result.scenarios.factors
    n = len(x)
    observed = np.corrcoef(x, rowvar=False)
    z = (x - x.mean(axis=0)) / x.std(axis=0)
    converter = CopulaPearson(data)
    pairs = []
    for i, j in combinations(range(x.shape[1]), 2):
        sample_rho = observed[i, j]
        linearized = z[:, i]*z[:, j] - sample_rho/2*(z[:, i]**2+z[:, j]**2)
        se = float(linearized.std(ddof=1) / np.sqrt(n))
        pairs.append(dict(left=data.drivers[i].driver_id, right=data.drivers[j].driver_id,
                          expert=data.correlations.expert[i, j], pearson_target=corr.target[i, j],
                          shift=corr.shifted[i, j], latent_pairwise=corr.pairwise_latent[i, j],
                          latent=corr.latent[i, j], expected_pearson=corr.expected[i, j],
                          physical_lower=converter.physical(i,j,-1),
                          physical_upper=converter.physical(i,j,1),
                          empirical=sample_rho, mc_se=se, sampling_delta=sample_rho-corr.expected[i,j],
                          systematic_delta=corr.expected[i,j]-corr.target[i,j]))
    marginals = []
    for j, driver in enumerate(data.drivers):
        law = marginal(driver, data.meta.model_conventions.truncate_lognormals_in_mc)
        for q in (.1, .5, .9):
            marginals.append(dict(variable=driver.driver_id, statistic=f"P{int(100*q)}",
                                  theory=law.ppf(q), empirical=np.quantile(x[:, j], q), n=n))
        if hasattr(law, "mean"):
            for name in ("mean", "std"):
                marginals.append(dict(variable=driver.driver_id, statistic=name,
                                      theory=getattr(law, name)(),
                                      empirical=getattr(np, name)(x[:, j]), n=n))
    masks = []
    for j, p in enumerate(data.projects):
        if p.pert:
            law = pert_law(p.pert, data.settings.pert_lambda)
            marginals.append(dict(variable=p.id, statistic="PERT mean",
                                  theory=law.mean(), empirical=result.scenarios.months[:, j].mean(), n=n))
            for k, stage in enumerate(p.stages):
                active = (result.scenarios.gates[:,j,:k] == 1).all(axis=1)
                eligible = int(active.sum())
                masks.append(dict(project=p.id, gate=k+1, eligible=eligible,
                                  expected_probability=stage.pass_probability,
                                  observed_probability=(result.scenarios.gates[active,j,k].mean()
                                                        if eligible else None)))
    return observed, pairs, marginals, masks


def convergence(data, result):
    x = result.portfolio_npv
    ns = sorted({len(x)//10, len(x)//4, len(x)//2, len(x)})
    return [dict(**summarize_mean(x[:n], data.settings.confidence), n_negative=int((x[:n]<0).sum()),
                 n_tail=int(data.settings.tail_probability*n), p_negative=np.mean(x[:n]<0),
                 p90=np.quantile(x[:n], .9)) for n in ns]


def stage_gate_groups(data, result):
    names = [p.id for p in data.projects if p.has_stage_gate]
    active = result.projects.operating[:, [p.has_stage_gate for p in data.projects]] == 1
    rows = []
    for state in np.unique(active, axis=0):
        mask = (active == state).all(axis=1)
        x = result.portfolio_npv[mask]
        rows.append(dict(group=" / ".join(f"{n} {'да' if a else 'нет'}" for n,a in zip(names,state)),
                         n=len(x), weight=mask.mean(), p_negative=(x<0).mean(),
                         portfolio_exact_repeats=len(x)-len(np.unique(x))))
    return rows
