"""Scenario and simulation orchestrator for both deterministic and random paths."""
import numpy as np

from ..models import ScenarioOptions, Scenarios, SimulationResult
from .cashflows import CashFlowCalculator, TaxCalculator, discount
from .correlations import inverse_transform
from .distributions import marginal, pert_law
from .financing import DebtWaterfall


class PortfolioMonteCarloEngine:
    def __init__(self, data):
        self.data = data

    def benchmark_scenarios(self, *, means=False, weighted=False):
        data = self.data
        factors = [d.sample_mean if means else d.base_value for d in data.drivers]
        months = np.zeros((1, len(data.projects)))
        width = max(len(p.stages) for p in data.projects)
        gates = np.ones((1, len(data.projects), width))
        for j, p in enumerate(data.projects):
            if p.pert:
                months[0, j] = (pert_law(p.pert, data.settings.pert_lambda).mean()
                                if means else p.pert.baseline_months)
            if weighted:
                gates[0, j, :len(p.stages)] = [s.pass_probability for s in p.stages]
        return Scenarios(np.array([factors]), months, gates)

    def evaluate(self, scenarios, options=ScenarioOptions()):
        flows = CashFlowCalculator().calculate(self.data, scenarios, options)
        tax = TaxCalculator.evaluate(flows.ebit.sum(axis=1), self.data.meta.tax_rate, options.flat_tax)
        fcf = flows.ebitda.sum(axis=1) - flows.capex.sum(axis=1) - tax
        return SimulationResult(scenarios, flows, tax, fcf, discount(fcf, self.data.meta.wacc),
                                DebtWaterfall().calculate(self.data, flows, flat_tax=options.flat_tax))

    def deterministic(self, *, weighted=False):
        return self.evaluate(self.benchmark_scenarios(means=weighted, weighted=weighted))

    def draw(self, latent, *, seed=None, n=None):
        data = self.data
        n = data.meta.n_iterations if n is None else n
        seed = data.meta.random_seed if seed is None else seed
        factor_rng, month_rng, gate_rng = (
            np.random.Generator(np.random.PCG64(stream))
            for stream in np.random.SeedSequence(seed).spawn(3)
        )
        normals = factor_rng.standard_normal((n, len(data.drivers)))
        scores = normals @ np.linalg.cholesky(latent).T
        factors = np.column_stack([
            inverse_transform(marginal(d, data.meta.model_conventions.truncate_lognormals_in_mc),
                              scores[:, i])
            for i, d in enumerate(data.drivers)
        ])
        months = np.zeros((n, len(data.projects)))
        month_uniforms = month_rng.random(months.shape)
        width = max(len(p.stages) for p in data.projects)
        uniforms = gate_rng.random((n, len(data.projects), width))
        gates = np.ones_like(uniforms)
        for j, p in enumerate(data.projects):
            if p.pert:
                months[:, j] = pert_law(p.pert, data.settings.pert_lambda).ppf(month_uniforms[:, j])
            gates[:, j, :len(p.stages)] = (uniforms[:, j, :len(p.stages)] <
                                          [s.pass_probability for s in p.stages])
        return Scenarios(factors, months, gates)
