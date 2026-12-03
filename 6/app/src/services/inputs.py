"""Validation findings and independently documented source diagnostics."""
from dataclasses import fields, is_dataclass
from collections.abc import Mapping
from numbers import Real

import numpy as np

from ..calculators.distributions import budget, loa, marginal, pert_law, pert_shapes
from ..models import Check, PortfolioData


REQUIRED_ROLES = ("F1_Alloy_Metals", "F2_Petrochem_Monomer", "F3_EPC_Services",
                  "F4_Industrial_Demand", "F5_Energy_Tariff")


class DataValidationService:
    def validate(self, data: PortfolioData) -> list[Check]:
        rows = []

        def check(name, valid, detail, failure="FAIL"):
            rows.append(Check(name, "PASS" if valid else failure, detail))

        def finite(value):
            if is_dataclass(value):
                return all(finite(getattr(value, f.name)) for f in fields(value))
            if isinstance(value, Mapping):
                return all(finite(v) for v in value.values())
            if isinstance(value, tuple):
                return all(map(finite, value))
            if isinstance(value, Real):
                return np.isfinite(value)
            if isinstance(value, np.ndarray):
                return np.isfinite(value).all()
            return True

        m, f, r, settings = data.meta, data.financing, data.reserve, data.settings
        names = tuple(d.driver_id for d in data.drivers)
        matrix = data.correlations.expert
        check("Пропуски и конечность", finite(data), "Обязательные ключи прочитаны по схеме")
        check("Валюта и параметры", m.currency == "RUB_MLN" and m.horizon_years > 0
              and m.n_iterations >= 20000 and m.random_seed >= 0 and 0 <= m.tax_rate <= 1
              and m.wacc > 0 and f.cost_of_equity > 0, str(m))
        check("Идентификаторы проектов", len({p.id for p in data.projects}) == len(data.projects)
              and {p.id for p in data.projects} == {"P1", "P2", "P3", "P4"}, "P1–P4")
        check("Идентификаторы драйверов", names == data.correlations.names
              and set(names) == set(REQUIRED_ROLES) and len(names) == len(REQUIRED_ROLES), str(names))
        tol = settings.weights_tolerance
        structure = (matrix.shape == (len(names), len(names)) and np.isfinite(matrix).all()
                     and np.allclose(matrix, matrix.T, atol=tol, rtol=0)
                     and np.allclose(matrix.diagonal(), 1, atol=tol, rtol=0)
                     and np.max(np.abs(matrix)) <= 1)
        check("Корреляционная структура", structure, "Симметрия, диагональ, диапазон [−1, 1]")
        if structure:
            eig = np.linalg.eigvalsh(matrix)[0]
            check("Строгая PD исходной матрицы", eig > 0, f"λmin={eig:.9f}; задача 1.3", "WARN")
        check("График финансирования", f.grace_period_years >= 0 and f.repayment_years > 0
              and f.grace_period_years + f.repayment_years <= m.horizon_years
              and f.dividend_policy.terminal_cash_sweep_year == m.horizon_years - 1
              and f.interest_calculation_basis == "beginning_of_period"
              and f.draw_financing_only_on_active_stages
              and 0 <= f.debt_share_of_total_base_capex < 1 and f.interest_rate >= 0
              and f.covenant_dscr_lockup >= f.default_dscr_threshold > 0
              and f.initial_cash_equity_buffer >= 0 and f.dividend_policy.minimum_cash_balance >= 0,
              f"grace={f.grace_period_years}; repayment={f.repayment_years}")
        check("Инструменты", 0 < r.target_coverage_quantile < 1
              and r.quantile_conditioning in ("conditional_on_stage_gate_pass", "unconditional")
              and r.contingency_funding_source == "equity"
              and r.standby_overrun_basis in ("annual_positive_overrun", "net_positive_overrun")
              and min(r.standby_facility_commitment_fee, r.standby_facility_drawn_rate) >= 0
              and r.standby_availability_years <= f.grace_period_years
              and r.standby_availability_years > 0 and r.standby_repayment_years > 0
              and f.grace_period_years + r.standby_repayment_years <= m.horizon_years,
              str(r))
        implied = (1 - f.debt_share_of_total_base_capex) * f.cost_of_equity
        implied += f.debt_share_of_total_base_capex * f.interest_rate * (1 - m.tax_rate)
        check("Стоимость капитала", abs(implied - m.wacc) <= tol,
              f"WACC из файла={m.wacc:.8f}; по структуре={implied:.8f}", "WARN")
        c = m.model_conventions
        check("Соглашения", c.stage_gate_position in {"end_of_stage", "beginning_of_stage"}
              and c.price_pass_through_formula in {"multiplicative", "additive"}, str(c))
        for d in data.drivers:
            bounds = (0 < d.min_bound < d.base_value < d.max_bound and 0 < d.p10 < d.p90
                      and d.sample_mean > 0 and d.sample_std > 0 and
                      ((d.driver_id == REQUIRED_ROLES[3] and d.dist_type == "truncated_normal")
                       or (d.driver_id != REQUIRED_ROLES[3] and d.dist_type == "lognormal")))
            check(f"Схема {d.driver_id}", bounds, d.dist_type)
            truncate = d.dist_type == "truncated_normal" or c.truncate_lognormals_in_mc
            check(f"Усечение {d.driver_id}", truncate == d.truncate_in_mc,
                  f"MC={truncate}; CSV={d.truncate_in_mc}; приоритет JSON для логнормальных", "WARN")
            if bounds:
                law = marginal(d, False)
                residual = law.ppf([.1, .9]) - [d.p10, d.p90]
                check(f"P10/P90 {d.driver_id}", max(abs(residual)) <= settings.quantile_tolerance,
                      f"Остатки {residual[0]:+.6f}, {residual[1]:+.6f}; моменты сохранены", "WARN")
        for p in data.projects:
            o = p.operations
            check(f"Операции {p.id}", o.start_year > 0 and o.depreciation_years > 0
                  and o.start_year + o.depreciation_years == m.horizon_years
                  and o.nominal_capacity >= o.base_demand > 0 and o.demand_driver in names
                  and min(o.base_price_per_unit, o.base_var_cost_per_unit, o.fixed_opex_base,
                          o.semi_fixed_penalty) >= 0
                  and all(0 <= x <= 1 for x in (o.price_pass_through_f2, o.fixed_opex_energy_share,
                                               o.semi_fixed_threshold_pct)),
                  f"Запас мощности {o.nominal_capacity / max(o.base_demand, 1e-12) - 1:.4%}")
            years = [s.year for s in p.stages]
            check(f"Этапы {p.id}", bool(years) and years == sorted(set(years))
                  and all(0 <= y < min(o.start_year, f.grace_period_years) for y in years)
                  and all(s.capex_base > 0 and 0 <= s.pass_probability <= 1 for s in p.stages)
                  and (p.has_stage_gate or all(s.pass_probability == 1 for s in p.stages)),
                  f"Годы {years}; LOA={loa(p):.6f}")
            check(f"PERT {p.id}", (p.pert is not None) == p.has_stage_gate and
                  (p.pert is None or (
                      0 <= p.pert.min_a < p.pert.max_b
                      and p.pert.min_a <= p.pert.mode_m <= p.pert.max_b
                      and p.pert.baseline_months >= 0)), str(p.pert))
            groups = {"переменные": o.var_cost_weights}
            groups.update({f"CAPEX t={s.year}": s.capex_driver_weights for s in p.stages})
            for label, weights in groups.items():
                valid = weights is None or (
                    set(weights) <= set(names)
                    and all(type(v) in (float, int) and 0 <= v <= 1 for v in weights.values())
                    and abs(sum(weights.values()) - 1) <= tol)
                check(f"{p.id}: {label}", valid, str(weights) if weights else "Без индексации")
        return rows

    def calibration(self, data):
        rows = []
        for d in data.drivers:
            law = marginal(d, False)
            rows.append(dict(driver=d.driver_id, distribution=d.dist_type, mean=law.mean(),
                             std=law.std(), sample_mean=d.sample_mean, sample_std=d.sample_std,
                             shape=law.args[0], location=law.kwds.get("loc", 0), scale=law.kwds["scale"],
                             p10=law.ppf(.1), p90=law.ppf(.9),
                             delta_p10=law.ppf(.1)-d.p10, delta_p90=law.ppf(.9)-d.p90))
        return rows

    def passport(self, data):
        total = sum(map(budget, data.projects))
        lam = data.settings.pert_lambda
        rows = []
        for p in data.projects:
            o = p.operations
            law = pert_law(p.pert, lam) if p.pert else None
            rows.append(dict(project=p.id, budget=budget(p), base_weight=budget(p)/total,
                             loa=loa(p), capacity_headroom=o.nominal_capacity/o.base_demand-1,
                             trigger_volume=o.semi_fixed_threshold_pct*o.nominal_capacity,
                             trigger_factor=o.semi_fixed_threshold_pct*o.nominal_capacity/o.base_demand,
                             pert_mean=law.mean() if law else None, pert_variance=law.var() if law else None,
                             pert_alpha=pert_shapes(p.pert, lam)[0] if law else None,
                             pert_beta=pert_shapes(p.pert, lam)[1] if law else None))
        return rows
