"""Runs the numerical blocks and materializes their verified results."""
from collections import Counter
from dataclasses import asdict

import numpy as np

from ..calculators.analysis import RiskAndOptimizationAnalyzer
from ..calculators.correlations import CorrelationSanitizer
from ..calculators.monte_carlo import PortfolioMonteCarloEngine
from ..reporting.excel import generate, reconcile
from ..reporting.tables import export_baseline, export_input_tables, export_risk, export_simulation
from ..repositories import write_csv, write_json
from .defects import defect_evidence
from .inputs import DataValidationService


def calculate(repository, output, harness, use_excel):
    data = repository.load()
    s, m, f = data.settings, data.meta, data.financing
    harness.context.update(n=m.n_iterations, seed=m.random_seed)
    v = DataValidationService()
    validation = v.validate(data)
    failed = [check.name for check in validation if check.status == "FAIL"]
    harness.emit("1.0 · Валидация", "FAIL" if failed else "PASS",
                 str(dict(Counter(check.status for check in validation))),
                 ("tables/validation.csv", "tables/calibration.csv", "tables/passport.csv"))
    if failed:
        write_csv(harness.logs / "validation_failed.csv", (asdict(item) for item in validation))
        raise ValueError(f"Invalid source inputs: {', '.join(failed)}")
    budgets, calibration, passport = export_input_tables(output, data, v, validation)
    engine = PortfolioMonteCarloEngine(data)
    base, weighted = engine.deterministic(), engine.deterministic(weighted=True)
    bench = export_baseline(output, data, base, weighted)
    workbook = output / "Ground_Truth.xlsx"
    generate(workbook, data)
    excel = harness.office("excel", workbook, s.office_timeout_seconds, use_excel)
    rec = reconcile(workbook, data, base, weighted, recalculated=excel["status"] == "RECALCULATED")
    write_csv(output / "reconciliation.csv", rec)
    counts = dict(Counter(r["status"] for r in rec))
    exc_status = "FAIL" if counts.get("FAIL") else ("PASS" if counts.get("PASS") else "NOT_EXECUTED")
    harness.emit("1.1 · Excel", exc_status, str(counts), ("Ground_Truth.xlsx", "reconciliation.csv"))
    if exc_status == "FAIL":
        raise RuntimeError("Independent Excel reconciliation failed")
    corr = CorrelationSanitizer().run(data)
    harness.emit("1.3 · Корреляция", "PASS", corr.raw_cholesky,
                 ("tables/correlation_diagnostics.json", "tables/correlation_triples.csv"))
    simulation = engine.evaluate(engine.draw(corr.latent))
    simulated = export_simulation(output, data, engine, base, weighted, simulation, corr)
    harness.emit("1.4 · Monte Carlo", "PASS",
                 f"E[NPV SPV]={np.mean(simulation.portfolio_npv):.6f} млн руб.",
                 ("scenarios.npz", "tables/bridge.csv", "tables/npv_comparison.csv"))
    validation_seed = m.random_seed + 1
    analysis = RiskAndOptimizationAnalyzer().evaluate(data, engine, base, simulation, corr,
                                                      validation_seed)
    analytical = export_risk(output, analysis)
    selected_stress = [r for r in analysis.stress if r["selected"]]
    stress_complete = len(selected_stress) == 2
    harness.emit("1.5 · Риск и инструменты", "PASS" if stress_complete else "PARTIAL",
                 f"Две метрики стресса: {len(selected_stress)} проверенных точек",
                 ("tables/risk.csv", "tables/portfolio_weights.csv", "tables/reserves.csv", "tables/stress.csv"))
    defects = defect_evidence(data, corr, simulated["conventions"], repository.app)
    tests = harness.tests(output)
    basis = [r for r in rec if r["deviation"] is not None and r["reference"] == "Python"]
    max_delta = max((abs(r["deviation"]) for r in basis), default=None)
    summary = dict(n=m.n_iterations, seed=m.random_seed, validation_seed=validation_seed,
                   confidence=s.confidence, bootstrap_samples=s.bootstrap_samples,
                   project_ids=[p.id for p in data.projects],
                   project_names={p.id:p.name for p in data.projects}, wacc=m.wacc, tax=m.tax_rate,
                   equity_rate=f.cost_of_equity, lockup_threshold=f.covenant_dscr_lockup,
                   default_threshold=f.default_dscr_threshold,
                   horizon=m.horizon_years, start_repayment=f.grace_period_years,
                   end_repayment=f.grace_period_years + f.repayment_years - 1,
                   conventions_config=asdict(m.model_conventions),
                   validation=[asdict(v) for v in validation], budget=budgets, calibration=calibration,
                   passport=passport, benchmarks=bench, reconciliation=counts, max_excel_delta=max_delta,
                   excel=excel, tests=tests, defects=defects, stress_complete=stress_complete,
                   **simulated, **analytical)
    write_json(output / "summary.json", summary)
    harness.export(output, validation, rec, defects, tests)
    return summary
