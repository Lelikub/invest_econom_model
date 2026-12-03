"""Typed inputs, scenario primitives and calculation results."""
from dataclasses import dataclass
from typing import Mapping

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


@dataclass(frozen=True)
class Settings:
    weights_tolerance: float
    quantile_tolerance: float
    reconciliation_tolerance: float
    pd_floor: float
    higham_tolerance: float
    higham_iterations: int
    quadrature_nodes: int
    pert_lambda: float
    months_per_year: int
    tail_probability: float
    confidence: float
    bootstrap_samples: int
    portfolio_starts: int
    cloud_size: int
    stress_starts: int
    stress_de_iterations: int
    stress_tolerance: float
    high_correlation: float
    office_timeout_seconds: int


@dataclass(frozen=True)
class Conventions:
    stage_gate_position: str
    price_pass_through_formula: str
    commissioning_delay_scales_fixed_opex: bool
    commissioning_delay_scales_depreciation: bool
    failed_project_depreciates_in_operations: bool
    truncate_lognormals_in_mc: bool


@dataclass(frozen=True)
class PortfolioMeta:
    name: str
    currency: str
    horizon_years: int
    wacc: float
    tax_rate: float
    n_iterations: int
    random_seed: int
    model_conventions: Conventions


@dataclass(frozen=True)
class Stage:
    year: int
    capex_base: float
    pass_probability: float
    capex_driver_weights: Mapping[str, float] | None = None


@dataclass(frozen=True)
class Pert:
    min_a: float
    mode_m: float
    max_b: float
    baseline_months: float


@dataclass(frozen=True)
class Operations:
    start_year: int
    depreciation_years: int
    nominal_capacity: float
    base_demand: float
    demand_driver: str
    base_price_per_unit: float
    price_pass_through_f2: float
    base_var_cost_per_unit: float
    var_cost_weights: Mapping[str, float]
    fixed_opex_base: float
    fixed_opex_energy_share: float
    semi_fixed_threshold_pct: float
    semi_fixed_penalty: float


@dataclass(frozen=True)
class Project:
    id: str
    name: str
    sector: str
    has_stage_gate: bool
    stages: tuple[Stage, ...]
    pert: Pert | None
    operations: Operations


@dataclass(frozen=True)
class Driver:
    driver_id: str
    description: str
    dist_type: str
    base_value: float
    sample_mean: float
    sample_std: float
    p10: float
    p90: float
    min_bound: float
    max_bound: float
    truncate_in_mc: bool


@dataclass(frozen=True)
class Correlations:
    names: tuple[str, ...]
    expert: Array


@dataclass(frozen=True)
class DividendPolicy:
    allow_dividends_during_grace: bool
    minimum_cash_balance: float
    terminal_cash_sweep_year: int


@dataclass(frozen=True)
class Financing:
    debt_share_of_total_base_capex: float
    interest_rate: float
    cost_of_equity: float
    grace_period_years: int
    repayment_years: int
    interest_calculation_basis: str
    draw_financing_only_on_active_stages: bool
    covenant_dscr_lockup: float
    default_dscr_threshold: float
    initial_cash_equity_buffer: float
    dividend_policy: DividendPolicy


@dataclass(frozen=True)
class ReserveRules:
    target_coverage_quantile: float
    quantile_conditioning: str
    contingency_funding_source: str
    standby_facility_commitment_fee: float
    standby_facility_drawn_rate: float
    standby_availability_years: int
    standby_overrun_basis: str
    standby_repayment_years: int


@dataclass(frozen=True)
class PortfolioData:
    meta: PortfolioMeta
    projects: tuple[Project, ...]
    drivers: tuple[Driver, ...]
    correlations: Correlations
    financing: Financing
    reserve: ReserveRules
    settings: Settings


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str


@dataclass(frozen=True)
class Scenarios:
    factors: Array
    months: Array
    gates: Array  # Binary outcomes or prescribed probabilities; (N, project, stage).


@dataclass(frozen=True)
class ScenarioOptions:
    capacity_ceiling: bool = True
    semifixed_penalty: bool = True
    flat_tax: bool = False


@dataclass(frozen=True)
class ProjectFlows:
    active_base: Array
    capex: Array
    volume: Array
    utilization: Array
    price: Array
    revenue: Array
    variable: Array
    fixed: Array
    penalty: Array
    ebitda: Array
    depreciation: Array
    ebit: Array
    tax: Array
    fcf: Array
    operating: Array
    npv: Array


@dataclass(frozen=True)
class FinancingFlows:
    opening_debt: Array
    draw: Array
    interest: Array
    principal: Array
    closing_debt: Array
    equity: Array
    operating_tax: Array
    cfads: Array
    service: Array
    dscr: Array
    cash: Array
    dividends: Array
    fcfe: Array
    facility_draw: Array
    fee: Array
    facility_interest: Array
    facility_principal: Array
    equity_npv: Array
    minimum_dscr: Array
    minimum_year: NDArray[np.int64]
    lockup: NDArray[np.bool_]
    default: NDArray[np.bool_]
    cash_gap: NDArray[np.bool_]


@dataclass(frozen=True)
class SimulationResult:
    scenarios: Scenarios
    projects: ProjectFlows
    consolidated_tax: Array
    consolidated_fcf: Array
    portfolio_npv: Array
    finance: FinancingFlows
