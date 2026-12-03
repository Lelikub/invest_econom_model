"""Reverse stress on the deterministic financial kernel, split at the P3 penalty."""

from dataclasses import replace

import numpy as np
from scipy import optimize, special

from .distributions import marginal
from .financing import DebtWaterfall


def _penalty_boundary(operations):
    """Find adjacent representable inputs on either side of the strict inequality."""
    limit = operations.semi_fixed_threshold_pct * operations.nominal_capacity

    def incurs_penalty(index):
        return min(index * operations.base_demand, operations.nominal_capacity) < limit

    first_without = limit / operations.base_demand
    while incurs_penalty(first_without):
        first_without = np.nextafter(first_without, np.inf)
    last_with = np.nextafter(first_without, -np.inf)
    while not incurs_penalty(last_with):
        first_without = last_with
        last_with = np.nextafter(first_without, -np.inf)
    return last_with, first_without


class _StressProblem:
    def __init__(self, data, engine, correlation):
        self.data = data
        self.engine = engine
        self.benchmark = engine.benchmark_scenarios()
        self.center = self.benchmark.factors[0]
        self.scale = np.array([driver.sample_std for driver in data.drivers])
        self.low = np.array([driver.min_bound for driver in data.drivers])
        self.high = np.array([driver.max_bound for driver in data.drivers])
        self.threshold = data.financing.default_dscr_threshold
        self.tolerance = data.settings.stress_tolerance
        self.precision = np.linalg.solve(correlation.target, np.eye(len(self.center)))
        self.latent = correlation.latent
        self.laws = [marginal(d, data.meta.model_conventions.truncate_lognormals_in_mc)
                     for d in data.drivers]

    def evaluate(self, points):
        batch = np.atleast_2d(points)
        return self.engine.evaluate(replace(
            self.benchmark, factors=batch,
            months=np.broadcast_to(self.benchmark.months, (len(batch), *self.benchmark.months.shape[1:])),
            gates=np.broadcast_to(self.benchmark.gates, (len(batch), *self.benchmark.gates.shape[1:]))))

    def dscr(self, points):
        return self.evaluate(points).finance.minimum_dscr

    def log_density(self, factors):
        quantiles = np.array([law.cdf(x) for law, x in zip(self.laws, factors)])
        if np.any((quantiles <= 0) | (quantiles >= 1)):
            return None
        score = special.ndtri(quantiles)
        whitened = np.linalg.solve(np.linalg.cholesky(self.latent), score)
        _, logdet = np.linalg.slogdet(self.latent)
        marginal_log_density = sum(law.logpdf(x) for law, x in zip(self.laws, factors))
        return float(marginal_log_density - .5 * (logdet + whitened @ whitened - score @ score))

    def solve_branch(self, low, high, precision, seed):
        """Explore the branch in batches, then polish with constrained multistart."""
        rng = np.random.Generator(np.random.PCG64(seed))

        def distance2(factors):
            z = (np.asarray(factors).T - self.center) / self.scale
            return np.einsum("...i,ij,...j->...", z, precision, z)

        def distance_gradient(factors):
            return 2 * (precision @ ((factors - self.center) / self.scale)) / self.scale

        def population_dscr(population):
            values = self.dscr(population.T)
            return values[:, None].T if population.ndim == 2 else values

        if np.any(low > high):
            return None, dict(de_message="Empty branch after applying hard bounds",
                              local_trials=0, feasibility_checks=0)

        bounds = optimize.Bounds(low, high)
        constraint = optimize.NonlinearConstraint(population_dscr, -np.inf, self.threshold)
        search = optimize.differential_evolution(
            distance2, bounds, constraints=(constraint,), seed=rng, vectorized=True,
            updating="deferred", maxiter=self.data.settings.stress_de_iterations,
            tol=self.tolerance, polish=False)
        n = self.data.settings.stress_starts
        starts = np.vstack((search.x, np.clip(self.center, low, high),
                            rng.uniform(low, high, size=(max(0, n-2), len(low)))))[:n]
        feasible = []

        def record(point, source):
            if (np.all(point >= low) and np.all(point <= high)
                    and self.dscr(point)[0] <= self.threshold):
                feasible.append((float(distance2(point)), point.copy(), source))

        record(search.x, "DE")
        # A tiny interior tolerance prevents returning an SLSQP point just above the threshold.
        local_constraint = {"type": "ineq",
                            "fun": lambda x: self.threshold - self.tolerance - self.dscr(x)[0]}
        local_success = 0
        for start in starts:
            local = optimize.minimize(
                distance2, start, jac=distance_gradient, bounds=bounds,
                constraints=(local_constraint,), method="SLSQP",
                options={"ftol": self.tolerance, "maxiter": 100})
            local_success += int(local.success)
            record(local.x, f"SLSQP {local.status}: {local.message}")
        candidate = min(feasible, default=None, key=lambda row: row[0])
        return candidate, dict(de_success=bool(search.success), de_message=str(search.message),
                               de_iterations=int(search.nit), de_evaluations=int(search.nfev),
                               local_trials=len(starts), local_successes=local_success,
                               feasibility_checks=len(feasible), min_dscr_searched=float(self.dscr(search.x)[0]))


def _sensitivity_columns(problem, factors, baseline):
    # One-at-a-time attribution around the base; these changes need not sum across drivers.
    points = np.broadcast_to(problem.center, (len(factors), len(factors))).copy()
    np.fill_diagonal(points, factors)
    changed = problem.evaluate(points)
    d0 = baseline.finance.minimum_dscr[0]
    attribution = {}
    for i, driver in enumerate(problem.data.drivers):
        key = driver.driver_id.split("_")[0]
        attribution[f"base_oat_dscr_delta_{key}"] = float(changed.finance.minimum_dscr[i] - d0)
        # Apply only CAPEX and its amortization, leaving operational EBITDA at the baseline.
        dep = changed.projects.depreciation[i:i+1]
        adjusted = replace(baseline.projects, capex=changed.projects.capex[i:i+1],
                           depreciation=dep, ebit=baseline.projects.ebitda - dep)
        capex_only = DebtWaterfall().calculate(problem.data, adjusted)
        np.testing.assert_array_equal(capex_only.draw, baseline.finance.draw)
        attribution[f"capex_only_dscr_delta_{key}"] = float(capex_only.minimum_dscr[0] - d0)
    return attribution


def reverse_stress(data, engine, corr):
    """Find feasible closest points under both metrics, with independent reruns."""
    problem = _StressProblem(data, engine, corr)
    baseline = problem.evaluate(problem.center)
    base_dscr = float(baseline.finance.minimum_dscr[0])
    if not np.isfinite(base_dscr):
        return [dict(metric=metric, branch="not_applicable", selected=False,
                     status="NOT_APPLICABLE", baseline_min_dscr=None,
                     reason="No debt service in the base repayment window")
                for metric in ("mahalanobis", "diagonal")]
    p3 = next(project for project in data.projects if project.id == "P3")
    demand = next(i for i, d in enumerate(data.drivers)
                  if d.driver_id == p3.operations.demand_driver)
    last_with, first_without = _penalty_boundary(p3.operations)
    split = problem.center.copy()
    split[demand] = last_with
    below_dscr = float(problem.dscr(split)[0])
    split[demand] = first_without
    above_dscr = float(problem.dscr(split)[0])
    diagnostic = dict(baseline_min_dscr=base_dscr, default_threshold=problem.threshold,
                      penalty_boundary=first_without, threshold_probe_below_dscr=below_dscr,
                      threshold_probe_above_dscr=above_dscr,
                      baseline_log_density=problem.log_density(problem.center),
                      seed=data.meta.random_seed)

    penalty_upper, no_penalty_lower = problem.high.copy(), problem.low.copy()
    penalty_upper[demand] = min(penalty_upper[demand], last_with)
    no_penalty_lower[demand] = max(no_penalty_lower[demand], first_without)
    branches = (("penalty", problem.low, penalty_upper), ("no_penalty", no_penalty_lower, problem.high))
    metrics = (("mahalanobis", problem.precision), ("diagonal", np.eye(len(problem.center))))
    seeds = iter(np.random.SeedSequence(data.meta.random_seed).spawn(len(metrics)*len(branches)))
    rows = []
    for metric, precision in metrics:
        candidates = []
        for branch, low, high in branches:
            row = dict(metric=metric, branch=branch, selected=False, **diagnostic)
            rows.append(row)
            if base_dscr <= problem.threshold:
                row["status"] = "BASE_DEFAULT"
                if not np.all((low <= problem.center) & (problem.center <= high)):
                    continue
                candidate = (0., problem.center, "Baseline already at or below default threshold")
            else:
                candidate, solve_diagnostics = problem.solve_branch(low, high, precision, next(seeds))
                row.update(solve_diagnostics)
                row["status"] = "FEASIBLE" if candidate else "NOT_FOUND"
                if candidate is None:
                    continue
            distance2, point, solver = candidate
            rerun = problem.evaluate(point)
            dscr = float(rerun.finance.minimum_dscr[0])
            if not (dscr <= problem.threshold and np.all((low <= point) & (point <= high))):
                raise RuntimeError(f"Stress point failed independent financial rerun: {metric}/{branch}")
            sigmas = (point - problem.center) / problem.scale
            active = ["DSCR"] if abs(dscr - problem.threshold) <= 10 * problem.tolerance else []
            for i, (x, z, driver) in enumerate(zip(point, sigmas, data.drivers)):
                key = driver.driver_id.split("_")[0]
                row[f"factor_{key}"] = float(x)
                row[f"sigma_{key}"] = float(z)
                if abs(x - low[i]) <= 10 * problem.tolerance:
                    active.append(f"{key} lower")
                if abs(x - high[i]) <= 10 * problem.tolerance:
                    active.append(f"{key} upper")
            log_density = problem.log_density(point)
            year = int(rerun.finance.minimum_year[0])
            row.update(minimum_dscr=dscr, year=year, cfads_mln=float(rerun.finance.cfads[0, year]),
                       debt_service_mln=float(rerun.finance.service[0, year]),
                       norm_mahalanobis=float(np.sqrt(sigmas @ problem.precision @ sigmas)),
                       norm_diagonal=float(np.linalg.norm(sigmas)), solver=solver,
                       active_constraints=", ".join(active), joint_log_density=log_density,
                       joint_density=float(np.exp(log_density)) if log_density is not None else None,
                       p3_penalty_applies=bool(rerun.projects.penalty[0,
                           [p.id for p in data.projects].index(p3.id)].any()))
            row.update(_sensitivity_columns(problem, point, baseline))
            candidates.append((distance2, row))
        if candidates:
            min(candidates, key=lambda pair: pair[0])[1]["selected"] = True
    return rows
