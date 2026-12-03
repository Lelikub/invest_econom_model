"""Machine-readable tables and scenario arrays used by the reporting layer."""
from dataclasses import asdict, fields

import numpy as np

from ..calculators.cashflows import irr
from ..repositories import write_csv, write_json
from ..services.simulation import (
    convention_sensitivities, convergence, decomposition, nonlinearities, npv_comparison,
    simulation_diagnostics, stage_gate_groups,
)


def export_input_tables(output, data, validation_service, validation):
    folder = output / "tables"
    write_csv(folder / "validation.csv", (asdict(v) for v in validation))
    calibration = validation_service.calibration(data)
    passport = validation_service.passport(data)
    write_csv(folder / "calibration.csv", calibration)
    write_csv(folder / "passport.csv", passport)
    finance = data.financing
    stages = [s for p in data.projects for s in p.stages]
    capex = sum(s.capex_base for s in stages)
    basic = dict(capex=capex, non_indexed=sum(s.capex_base for s in stages if s.capex_driver_weights is None),
                 debt=capex*finance.debt_share_of_total_base_capex,
                 equity=capex*(1-finance.debt_share_of_total_base_capex),
                 equity_buffer=finance.initial_cash_equity_buffer)
    basic["non_indexed_share"] = basic["non_indexed"]/capex
    annual = []
    for t in range(data.meta.horizon_years):
        year = [s for s in stages if s.year == t]
        annual.append(dict(t=t, base=sum(s.capex_base for s in year),
                           non_indexed_year=sum(s.capex_base for s in year if s.capex_driver_weights is None)))
    write_csv(folder / "budget.csv", [dict(**row, **basic) for row in annual])
    return basic, calibration, passport


def number_or_none(value):
    return float(value) if np.isfinite(value) else None


def export_baseline(output, data, base, weighted):
    annual, bench = [], []
    for label, result in (("base", base), ("weighted", weighted)):
        flows = result.projects
        metric = tuple(f.name for f in fields(flows) if f.name not in {"operating", "npv"})
        for j, p in enumerate(data.projects):
            for t in range(data.meta.horizon_years):
                values = {name: float(getattr(flows,name)[0,j,t]) for name in metric}
                annual.append(dict(mode=label, object=p.id, t=t, **values))
            bench.append(dict(mode=label, object=p.id, npv=float(flows.npv[0,j]),
                              irr=irr(flows.fcf[0,j]), active_base=float(flows.active_base[0,j].sum())))
        finance = result.finance
        annual_finance = tuple(f.name for f in fields(finance)
                               if getattr(finance, f.name).ndim == 2)
        for t in range(data.meta.horizon_years):
            values = {k: float(getattr(flows,k)[0,:,t].sum()) for k in metric
                      if k not in {"price", "utilization", "tax", "fcf"}}
            annual.append(dict(mode=label, object="SPV", t=t, **values,
                               tax=float(result.consolidated_tax[0,t]),
                               fcf=float(result.consolidated_fcf[0,t]),
                               **{k: number_or_none(getattr(finance,k)[0,t]) for k in annual_finance}))
        bench.append(dict(mode=label, object="SPV", npv=float(result.portfolio_npv[0]),
                          irr=irr(result.consolidated_fcf[0]), active_base=float(flows.active_base.sum()),
                          equity_npv=float(finance.equity_npv[0]),
                          irr_equity=irr(finance.fcfe[0]), minimum_dscr=number_or_none(finance.minimum_dscr[0]),
                          minimum_year=int(finance.minimum_year[0]) if finance.minimum_year[0] >= 0 else None))
    write_csv(output / "tables" / "annual.csv", annual)
    write_csv(output / "tables" / "benchmarks.csv", bench)
    return bench


def export_simulation(output, data, engine, base, weighted, simulation, correlation):
    tables = output / "tables"
    empirical, pairs, marginals, gates = simulation_diagnostics(data, simulation, correlation)
    bridge = decomposition(data, engine, base, weighted, simulation)
    switching = convention_sensitivities(data, engine, simulation, correlation.latent)
    comparisons = npv_comparison(data, base, weighted, simulation)
    nonlin = nonlinearities(data, engine, simulation)
    conv = convergence(data, simulation)
    groups = stage_gate_groups(data, simulation)
    correlations = dict(expert=data.correlations.expert, target=correlation.target, shifted=correlation.shifted,
                        latent_pairwise=correlation.pairwise_latent, latent=correlation.latent,
                        expected=correlation.expected, empirical=empirical)
    names = data.correlations.names
    for name, matrix in correlations.items():
        write_csv(tables / f"correlation_{name}.csv",
                  [dict(driver=key, **dict(zip(names, row))) for key,row in zip(names,matrix)])
    corridors = []
    for pair, bound in correlation.corridors.items():
        i, j = (names.index(driver) for driver in pair)
        other = [k for k in range(len(names)) if k not in (i, j)]
        raw_matrix = data.correlations.expert
        block = raw_matrix[np.ix_(other, other)]
        left, right = raw_matrix[i,other], raw_matrix[j,other]
        row = dict(left=pair[0], right=pair[1], lower=bound[0], upper=bound[1])
        if np.linalg.eigvalsh(block)[0] > 0:
            left_solved = np.linalg.solve(block, left)
            right_solved = np.linalg.solve(block, right)
            center = left @ right_solved
            spread_sq = (1 - left @ left_solved) * (1 - right @ right_solved)
            if min(1 - left @ left_solved, 1 - right @ right_solved) > 0:
                spread = np.sqrt(spread_sq)
                row.update(full_lower=float(center-spread), full_upper=float(center+spread))
        corridors.append(row)
    matrix_checks = [dict(matrix=key, eigen_min=float(np.linalg.eigvalsh(matrix)[0]),
                          fro_from_expert=float(np.linalg.norm(matrix-correlations["expert"],"fro")))
                     for key, matrix in correlations.items()]
    raw = dict(cholesky=correlation.raw_cholesky,
               eigenvalues=correlation.eigenvalues.tolist(),
               eigenvector=dict(zip(names, correlation.eigenvector.tolist())),
               corridors=corridors, diagnostics=matrix_checks,
               higham_iterations=correlation.target_iterations,
               higham_delta=correlation.target_error,
               latent_iterations=correlation.latent_iterations,
               latent_delta=correlation.latent_error,
               max_systematic_pearson=max(abs(r["systematic_delta"]) for r in pairs),
               max_sampling_pearson=max(abs(r["sampling_delta"]) for r in pairs))
    write_json(tables / "correlation_diagnostics.json", raw)
    for name, rows in (
        ("correlation_triples", correlation.triples), ("correlation_pairs", pairs),
        ("marginals", marginals), ("gates", gates), ("npv_comparison", comparisons),
        ("bridge", bridge), ("nonlinearities", nonlin), ("convergence", conv),
        ("conventions", switching), ("stage_gate_groups", groups),
    ):
        write_csv(tables / f"{name}.csv", rows)

    s, p, f = simulation.scenarios, simulation.projects, simulation.finance
    finance_arrays = {item.name: getattr(f, item.name) for item in fields(f)}
    project_arrays = {f"project_{item.name}": getattr(p, item.name) for item in fields(p)
                      if item.name != "operating"}
    structured = dict(scenario_id=np.arange(len(s.factors)), factors=s.factors, pert_months=s.months,
                      gates=s.gates.astype(bool), operating=p.operating == 1,
                      mask_all_gates=(p.operating == 1).all(axis=1),
                      portfolio_npv=simulation.portfolio_npv,
                      consolidated_fcf=simulation.consolidated_fcf,
                      consolidated_tax=simulation.consolidated_tax)
    matrices = {f"correlation_{name}": matrix for name,matrix in correlations.items()}
    for key, value in {**finance_arrays, **project_arrays, **structured, **matrices}.items():
        if key not in {"dscr", "minimum_dscr"} and not np.isfinite(value).all():
            raise ValueError(f"Nonfinite output: {key}")
        if key in {"dscr", "minimum_dscr"} and np.isinf(value).any():
            raise ValueError(f"Infinite DSCR: {key}")
    np.savez_compressed(output / "scenarios.npz", **structured, **project_arrays, **finance_arrays, **matrices)
    write_json(output / "scenario_schema.json", dict(
        scenario_axis="scenario_id (0 … N−1)", project_axis=[p.id for p in data.projects],
        driver_axis=list(names), year_axis=list(range(data.meta.horizon_years)),
        gates_axis="project, stage; True for non-applicable gates",
        currency=data.meta.currency, seed=data.meta.random_seed,
        statistical_unit="one scenario, one factor vector across projects and years",
        shapes={k:list(value.shape) for k,value in
                {**structured, **project_arrays, **finance_arrays, **matrices}.items()}))
    atoms = []
    for j, project in enumerate(data.projects):
        values, counts = np.unique(p.npv[:,j],return_counts=True)
        for value, count in zip(values[counts > 1], counts[counts > 1]):
            atoms.append(dict(object=project.id, npv=float(value), count=int(count), n=len(s.factors),
                              mass=float(count/len(s.factors))))
    equity_values, equity_counts = np.unique(f.equity_npv, return_counts=True)
    for value, count in zip(equity_values[equity_counts > 1], equity_counts[equity_counts > 1]):
        atoms.append(dict(object="Акционер", npv=float(value), count=int(count), n=len(s.factors),
                          mass=float(count/len(s.factors))))
    if atoms:
        write_csv(tables / "repeated_npv.csv", atoms)
    idx = np.arange(data.meta.horizon_years)
    cash = np.quantile(f.cash, [.1, .5, .9], axis=0)
    dscr = np.full((3,len(idx)),np.nan)
    for t in idx:
        sample = f.dscr[np.isfinite(f.dscr[:,t]),t]
        if len(sample):
            dscr[:,t] = np.quantile(sample, [.1,.5,.9])
    write_csv(tables / "annual_profiles.csv",
              [dict(t=int(t),cash_p10=cash[0,t],cash_p50=cash[1,t],cash_p90=cash[2,t],
                    dscr_p10=number_or_none(dscr[0,t]),dscr_p50=number_or_none(dscr[1,t]),
                    dscr_p90=number_or_none(dscr[2,t])) for t in idx])
    return dict(correlation=raw, correlation_pairs=pairs, gate_statistics=gates, bridge=bridge,
                conventions=switching, comparison=comparisons, nonlinearities=nonlin,
                convergence=conv, stage_gate_groups=groups, atoms=atoms)


def export_risk(output, analysis):
    pairs = (
        ("risk", analysis.risk), ("covenants", analysis.covenants),
        ("first_breach_year", analysis.first_years), ("dscr_summary", [analysis.dscr_profile]),
        ("dependence", analysis.dependence), ("portfolio_weights", analysis.weights),
        ("portfolio_cloud", analysis.cloud), ("reserve_sizing", [analysis.reserve_size]),
        ("reserves", analysis.reserves), ("reserve_projects", analysis.reserve_projects),
        ("stress", analysis.stress),
    )
    for name, rows in pairs:
        write_csv(output / "tables" / f"{name}.csv", rows)
    return {name: rows for name, rows in pairs if name != "portfolio_cloud"}
