"""Project economics, computed on arrays of scenarios and years."""
import numpy as np
from scipy.optimize import brentq

from ..models import ProjectFlows


def discount(cashflows, rate):
    return cashflows @ (1 + rate) ** -np.arange(cashflows.shape[-1], dtype=float)


def irr(cashflows):
    positions = np.flatnonzero(cashflows)
    nonzero = cashflows[positions]
    if np.count_nonzero(np.diff(np.sign(nonzero))) != 1:
        return None
    # In y=1/(1+r), one sign change guarantees a unique positive root.
    polynomial = np.polynomial.Polynomial(cashflows[positions[0]:positions[-1] + 1])
    upper = 1.0
    while np.sign(polynomial(upper)) == np.sign(nonzero[0]):
        upper *= 2
    root = brentq(polynomial, 0, upper, xtol=1e-14)
    return 1 / root - 1 if root > 0 else None


class CapexCalculator:
    @staticmethod
    def calculate(project, gates, factors, indices, horizon, position):
        n = len(factors)
        base = np.zeros((n, horizon))
        actual = np.zeros_like(base)
        successful_capex = np.zeros(n)
        entered = np.ones(n)
        for k, stage in enumerate(project.stages):
            after_gate = entered * gates[:, k]
            active = entered if position == "end_of_stage" else after_gate
            index = indexed_factor(stage.capex_driver_weights, factors, indices)
            full = stage.capex_base * index
            base[:, stage.year] = active * stage.capex_base
            actual[:, stage.year] = active * full
            successful_capex += full
            entered = after_gate
        return base, actual, successful_capex, entered


def indexed_factor(weights, factors, indices):
    if weights is None:
        return np.ones(len(factors))
    return sum(weight * factors[:, indices[name]] for name, weight in weights.items())


class OperationsCalculator:
    @staticmethod
    def calculate(data, project, factors, months, indices, survival, options):
        o = project.operations
        years = np.arange(data.meta.horizon_years)
        active = years >= o.start_year
        delay_fraction = np.ones(len(factors))
        if project.pert:
            delay = months - project.pert.baseline_months
            delay_fraction = 1 - np.clip(delay / data.settings.months_per_year, 0, 1)
        time_factor = np.where(years == o.start_year, delay_fraction[:, None], 1)
        active_weight = survival[:, None] * active
        volume = o.base_demand * factors[:, indices[o.demand_driver]]
        if options.capacity_ceiling:
            volume = np.minimum(volume, o.nominal_capacity)
        physical_volume = volume[:, None] * time_factor
        volume = physical_volume * active_weight
        f2 = factors[:, indices["F2_Petrochem_Monomer"]]
        change = o.price_pass_through_f2 * (f2 - 1)
        c = data.meta.model_conventions
        if c.price_pass_through_formula == "multiplicative":
            unit_price = o.base_price_per_unit * (1 + change)
        else:
            unit_price = o.base_price_per_unit + change
        price = unit_price[:, None] * active
        variable = volume * (o.base_var_cost_per_unit *
                             indexed_factor(o.var_cost_weights, factors, indices))[:, None]
        energy = factors[:, indices["F5_Energy_Tariff"]]
        fixed = (o.fixed_opex_base * (1 + o.fixed_opex_energy_share * (energy - 1)))[:, None]
        fixed = fixed * active_weight
        if c.commissioning_delay_scales_fixed_opex:
            fixed *= time_factor
        penalty = o.semi_fixed_penalty * options.semifixed_penalty * active_weight
        penalty *= physical_volume < o.nominal_capacity * o.semi_fixed_threshold_pct
        return (volume, volume / o.nominal_capacity, price, volume * price,
                variable, fixed, penalty, time_factor)


class TaxCalculator:
    @staticmethod
    def evaluate(base, rate, flat=False):
        return rate * (base if flat else np.maximum(base, 0))

    @staticmethod
    def depreciation(data, project, actual, successful_capex, survival, time_factor):
        o = project.operations
        convention = data.meta.model_conventions
        basis = (actual.sum(axis=1) if convention.failed_project_depreciates_in_operations
                 else successful_capex * survival)
        years = np.arange(data.meta.horizon_years)
        age = years - o.start_year
        result = basis[:, None] / o.depreciation_years * ((age >= 0) & (age < o.depreciation_years))
        if convention.commissioning_delay_scales_depreciation:
            result *= time_factor
        return result


class CashFlowCalculator:
    def calculate(self, data, scenarios, options):
        indices = {driver.driver_id: i for i, driver in enumerate(data.drivers)}
        results = []
        for j, project in enumerate(data.projects):
            base, capex, successful, survival = CapexCalculator.calculate(
                project, scenarios.gates[:, j], scenarios.factors, indices,
                data.meta.horizon_years, data.meta.model_conventions.stage_gate_position)
            volume, utilization, price, revenue, variable, fixed, penalty, time_factor = (
                OperationsCalculator.calculate(data, project, scenarios.factors,
                                               scenarios.months[:, j], indices, survival, options))
            depreciation = TaxCalculator.depreciation(data, project, capex, successful,
                                                      survival, time_factor)
            ebitda = revenue - variable - fixed - penalty
            ebit = ebitda - depreciation
            tax = TaxCalculator.evaluate(ebit, data.meta.tax_rate, options.flat_tax)
            fcf = ebitda - tax - capex
            results.append((base, capex, volume, utilization, price, revenue, variable, fixed,
                            penalty, ebitda, depreciation, ebit, tax, fcf, survival,
                            discount(fcf, data.meta.wacc)))
        return ProjectFlows(*(np.stack(values, axis=1) for values in zip(*results)))
