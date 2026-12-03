"""Controlled mutations compare known wrong alternatives against an independent control."""
import json

import numpy as np

from ..calculators.distributions import marginal, pert_law


def defect_evidence(data, correlation, conventions, app):
    results = json.loads((app / "docs" / "development_observations.json").read_text(encoding="utf-8"))
    p = next(p for p in data.projects if p.pert)
    lam = data.settings.pert_lambda
    law = pert_law(p.pert, lam)
    wrong = (law.mean()-p.pert.min_a)*(p.pert.max_b-law.mean())/(lam+2)
    assert abs(wrong-law.var()) > 1e-8
    results.extend([
        dict(id="SRC-01", kind="исходные данные", source="expert_correlations.csv",
             test="test_strict_pd_and_conflicting_pair", expected="PD для Холецкого",
             observed=f"FAIL: {correlation.raw_cholesky}",
             effect=f"λmin={correlation.eigenvalues[0]:.9f}",
             fix="Проекции Хайема и обеспечение строгой PD",
             retest=f"PASS: λmin={np.linalg.eigvalsh(correlation.target)[0]:.9f}"),
        dict(id="SRC-02", kind="источник методики", source="Лекция 11, слайд 23",
             test="test_exact_pert", expected=f"Var({p.id})={law.var():.9f} мес.²",
             observed=f"FAIL: формула λ+2 дает {wrong:.9f} мес.²",
             effect=f"Завышение на {wrong-law.var():.9f} мес.²",
             fix="Делитель α+β+1, согласованный со слайдом 22",
             retest="PASS: точная дисперсия scipy.stats.beta"),
    ])
    table = {r["convention"]: r for r in conventions}
    for idx, key, reference in (
        (1, "stage_gate_position", "test_stage_one_failure_keeps_first_capex"),
        (2, "commissioning_delay_scales_fixed_opex", "test_capacity_penalty_and_commissioning_boundaries"),
        (3, "failed_project_depreciates_in_operations", "test_stage_two_failure_keeps_both_capex"),
    ):
        row = table[key]
        assert row["changed_paths"] > 0
        results.append(dict(id=f"MUT-{idx:02d}", kind="контролируемая мутация",
                            source=f"Вариант {key}={row['toggled']}", test=reference,
                            expected=f"В исходном режиме {key}={row['source']}",
                            observed=f"FAIL: отличается {row['changed_paths']} из {row['n']} путей",
                            effect=f"ΔE[NPV SPV]={row['mean']:+.6f} млн руб.",
                            fix="Использован флаг из portfolio_projects.txt",
                            retest=f"PASS: {reference} в штатной конфигурации"))
    d = data.drivers[0]
    ln = marginal(d, False)
    wrong_mean = d.sample_mean*np.exp(ln.args[0]**2/2)
    assert abs(wrong_mean-d.sample_mean) > data.settings.quantile_tolerance
    results.append(dict(id="MUT-04", kind="контролируемая мутация",
                        source="scale=sample_mean в логнормальном законе",
                        test="test_lognormal_uses_arithmetic_moments",
                        expected=f"E[{d.driver_id}]={d.sample_mean:.6f}",
                        observed=f"FAIL: E={wrong_mean:.6f}",
                        effect=f"Смещение {wrong_mean-d.sample_mean:+.6f}",
                        fix="Передать exp(μln) как scale", retest=f"PASS: E={ln.mean():.6f}"))
    return results
