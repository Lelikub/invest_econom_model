"""Reallocate one budget across proportionally sized projects on matched paths."""
from dataclasses import dataclass

import numpy as np
from scipy import optimize, stats

from ..models import Array, PortfolioData, SimulationResult
from .distributions import budget
from .risk import probability_interval, tail_risk


@dataclass(frozen=True)
class PortfolioSample:
    payoffs: Array
    centered: Array
    mean: Array
    covariance: Array
    tail_probability: float
    resolution: float

    @classmethod
    def from_result(cls, result, capital_scale, tail_probability):
        payoffs = result.projects.npv * capital_scale
        if len(payoffs) < 2 or not np.isfinite(payoffs).all() or not 0 < tail_probability < 1:
            raise ValueError("Portfolio optimization requires finite paths, N ≥ 2 and 0 < tail < 1")
        # Center around an actual observation before the mean to preserve exact
        # zero variance if all observations are identical.
        differences = payoffs - payoffs[0]
        mean_diff = differences.mean(axis=0)
        centered = differences - mean_diff
        covariance = (centered.T @ centered) / (len(payoffs) - 1)
        resolution = np.finfo(float).eps * np.max(np.abs(payoffs)) * payoffs.shape[1]
        return cls(payoffs, centered, payoffs[0] + mean_diff, covariance, tail_probability, resolution)

    def objective(self, weights, criterion):
        mean = float(self.mean @ weights)
        if criterion == "sharpe":
            covariance_times_weights = self.covariance @ weights
            risk = np.sqrt(max(float(weights @ covariance_times_weights), 0.0))
            derivative = covariance_times_weights / risk if risk > self.resolution else None
        else:
            risk, derivative = self.relative_tail(weights)
        if risk <= self.resolution:
            return np.inf, np.zeros_like(weights)
        return -mean / risk, (mean * derivative / risk - self.mean) / risk

    def relative_tail(self, weights):
        centered_npv = np.einsum("ij,j->i", self.centered, weights)
        count = len(centered_npv) * self.tail_probability
        full = int(count)
        fraction = count - full
        positions = np.argpartition(centered_npv, full)
        # Ties at the cutoff have the same payoff. Any selection of the
        # required mass on that boundary gives an admissible subgradient.
        tail_loadings = self.centered[positions[:full]].sum(axis=0)
        tail_loadings += fraction * self.centered[positions[full]]
        gradient = -tail_loadings / count
        return float(gradient @ weights), gradient

    def metrics(self, weights, confidence):
        path_values = np.einsum("ij,j->i", self.payoffs, weights)
        n = len(path_values)
        mean = float(self.mean @ weights)
        std = float(np.sqrt(max(float(weights @ self.covariance @ weights), 0.0)))
        tail = tail_risk(path_values, self.tail_probability)
        relative_risk = tail["cvar_relative"]
        p, p_lo, p_hi, probability_method = probability_interval(
            int((path_values < 0).sum()), n, confidence)
        width = float(stats.t.ppf((1 + confidence) / 2, n - 1) * std / np.sqrt(n))
        return dict(n=n, mean=mean, std=std, cvar=float(tail["cvar"]),
                    cvar_relative=float(relative_risk), p_negative=p,
                    p_negative_lo=p_lo, p_negative_hi=p_hi, probability_method=probability_method,
                    sharpe=mean/std if std > self.resolution else None,
                    rorac=mean/relative_risk if relative_risk > self.resolution else None,
                    mean_ci_low=mean-width, mean_ci_high=mean+width)


def _feasible(weights, tolerance):
    return (np.isfinite(weights).all() and weights.min() >= -tolerance
            and abs(weights.sum() - 1) <= tolerance)


def _best_weights(sample, criterion, candidates, starts, tolerance):
    values = np.asarray([sample.objective(weights, criterion)[0] for weights in candidates])
    ranking = np.argsort(values, kind="stable")
    index = ranking[0]
    best_weights, best_value = candidates[index], values[index]
    if not np.isfinite(best_value):
        return best_weights, "UNDEFINED", "Без положительного знаменателя", 0, 0

    equality = {"type": "eq", "fun": lambda w: w.sum()-1, "jac": np.ones_like}
    winner = "base/corner/cloud"
    started = successful = 0
    for i in starts(ranking):
        if not np.isfinite(values[i]):
            continue
        result = optimize.minimize(sample.objective, candidates[i], args=(criterion,), jac=True,
                                   method="SLSQP", constraints=[equality],
                                   bounds=[(0, 1)] * len(best_weights),
                                   options={"ftol": tolerance, "maxiter": 300})
        started += 1
        if result.success and _feasible(result.x, tolerance):
            successful += 1
            weights = np.maximum(result.x, 0)
            weights /= weights.sum()
            score = sample.objective(weights, criterion)[0]
            if score < best_value:
                best_weights, best_value = weights, score
                winner = str(result.message)
    if not _feasible(best_weights, tolerance):
        raise ArithmeticError("Selected weights are outside the budget simplex")
    return best_weights, "PASS" if successful else "CANDIDATES_ONLY", winner, started, successful


def _validation_intervals(sample, weights, rows, rng, settings):
    """Bootstrap fixed-weight outcomes and paired changes against the base portfolio."""
    metrics = ("mean", "std", "cvar", "sharpe", "rorac")
    paths = sample.payoffs @ np.column_stack(weights)
    absolute = np.full((settings.bootstrap_samples, len(rows), len(metrics)), np.nan)
    for i in range(settings.bootstrap_samples):
        boot = paths[rng.integers(len(paths), size=len(paths))]
        for j, x in enumerate(boot.T):
            mean, std = float(x.mean()), float(x.std(ddof=1))
            tail = tail_risk(x, sample.tail_probability)
            rel = tail["cvar_relative"]
            absolute[i, j] = (mean, std, tail["cvar"],
                              mean/std if std > sample.resolution else np.nan,
                              mean/rel if rel > sample.resolution else np.nan)
    difference = absolute - absolute[:, :1]
    alpha = (1 - settings.confidence)/2
    for j, row in enumerate(rows):
        for k, label in enumerate(metrics):
            reference = rows[0][label]
            row[f"delta_{label}"] = (row[label] - reference
                                    if row[label] is not None and reference is not None else None)
            for name, draws in ((label, absolute), (f"delta_{label}", difference)):
                observed = draws[:, j, k]
                observed = observed[np.isfinite(observed)]
                bounds = np.quantile(observed, [alpha, 1-alpha]) if len(observed) else (None, None)
                row[f"{name}_lo"], row[f"{name}_hi"] = map(
                    lambda value: float(value) if value is not None else None, bounds)


def optimize_weights(data: PortfolioData, input_result: SimulationResult,
                     validation_result: SimulationResult) -> tuple[list[dict], list[dict]]:
    """Return base, corners and both winners on training and fixed-weight validation."""
    project_ids = [p.id for p in data.projects]
    capex = np.array([budget(p) for p in data.projects])
    total_capex = capex.sum()
    base = capex / total_capex
    capital_scale = total_capex / capex
    settings = data.settings
    training = PortfolioSample.from_result(input_result, capital_scale, settings.tail_probability)
    validation = PortfolioSample.from_result(validation_result, capital_scale, settings.tail_probability)
    # Child streams 0–3 are reserved for factors, PERT, gates and risk intervals.
    cloud_seed, validation_bootstrap = np.random.SeedSequence(data.meta.random_seed).spawn(6)[4:]
    rng = np.random.Generator(np.random.PCG64(cloud_seed))
    cloud_weights = rng.dirichlet(np.ones(len(base)), size=settings.cloud_size)
    corners = np.eye(len(base))
    candidates = np.vstack((base, corners, cloud_weights))

    def starts(ranking):
        reference = list(range(1 + len(base)))
        diverse = range(1+len(base), len(candidates))
        # Base and all corners, then the best cloud starts and seeded random starts.
        stop = max(settings.portfolio_starts - len(reference), 0)
        order = reference + list(ranking[:(stop+1)//2]) + list(rng.permutation(list(diverse)))
        return list(dict.fromkeys(order))[:settings.portfolio_starts]

    def describe(sample, weights):
        return dict(zip(project_ids, map(float, weights))) | {
            f"scale_{p}": float(scale) for p, scale in zip(project_ids, weights * capital_scale)
        } | sample.metrics(weights, settings.confidence)

    records = [("base", base, "REFERENCE", "Базовая смета", 0, 0)]
    records += [(f"corner_{p}", w, "REFERENCE", "Весь бюджет одного проекта", 0, 0)
                for p, w in zip(project_ids, corners)]
    for criterion in ("sharpe", "rorac"):
        records.append((criterion, *_best_weights(training, criterion, candidates, starts,
                                                   settings.weights_tolerance)))
    output = []
    for case, weights, status, message, attempted, successful in records:
        for label, sample in (("training", training), ("validation", validation)):
            output.append(dict(case=case, sample=label, status=status, solver=message,
                               starts=attempted, successful_starts=successful,
                               **describe(sample, weights)))
    _validation_intervals(validation, [row[1] for row in records],
                          [row for row in output if row["sample"] == "validation"],
                          np.random.Generator(np.random.PCG64(validation_bootstrap)), settings)
    cloud = [dict(case=f"cloud_{i+1}", sample="training", **describe(training, w))
             for i, w in enumerate(cloud_weights)]
    return output, cloud
