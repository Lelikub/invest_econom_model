"""Public facade for specialized risk, portfolio and liquidity calculators."""
from dataclasses import dataclass

from .optimization import optimize_weights
from .reserves import analyze_reserves
from .risk import RiskMetrics, dependence_tests
from .stress_test import reverse_stress


@dataclass(frozen=True)
class AnalysisResult:
    risk: list[dict]
    covenants: list[dict]
    first_years: list[dict]
    dscr_profile: dict
    dependence: list[dict]
    weights: list[dict]
    cloud: list[dict]
    reserve_size: dict
    reserves: list[dict]
    reserve_projects: list[dict]
    stress: list[dict]


class RiskAndOptimizationAnalyzer:
    def evaluate(self, data, engine, base, simulation, correlation, validation_seed):
        metrics = RiskMetrics()
        risk = metrics.evaluate(data, simulation)
        covenants, first_years, dscr_profile = metrics.covenants(data, simulation)
        validation = engine.evaluate(engine.draw(correlation.latent, seed=validation_seed))
        weights, cloud = optimize_weights(data, simulation, validation)
        size, instruments, reserve_projects = analyze_reserves(data, base, simulation)
        return AnalysisResult(risk, covenants, first_years, dscr_profile,
                              dependence_tests(data, engine, simulation, correlation),
                              weights, cloud, size, instruments, reserve_projects,
                              reverse_stress(data, engine, correlation))
