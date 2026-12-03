# Harness Log — практическая работа № 6

## 1.0 Валидация

| Проверка | Статус | Наблюдение |
|---|---|---|
| Пропуски и конечность | PASS | Обязательные ключи прочитаны по схеме |
| Валюта и параметры | PASS | PortfolioMeta(name='ChemMech_ImportSubstitution_Portfolio_2026', currency='RUB_MLN', horizon_years=10, wacc=0.14, tax_rate=0.25, n_iterations=20000, random_seed=42, model_conventions=Conventions(stage_gate_position='end_of_stage', price_pass_through_formula='multiplicative', commissioning_delay_scales_fixed_opex=False, commissioning_delay_scales_depreciation=False, failed_project_depreciates_in_operations=False, truncate_lognormals_in_mc=False)) |
| Идентификаторы проектов | PASS | P1–P4 |
| Идентификаторы драйверов | PASS | ('F1_Alloy_Metals', 'F2_Petrochem_Monomer', 'F3_EPC_Services', 'F4_Industrial_Demand', 'F5_Energy_Tariff') |
| Корреляционная структура | PASS | Симметрия, диагональ, диапазон [−1, 1] |
| Строгая PD исходной матрицы | WARN | λmin=-0.309913346; задача 1.3 |
| График финансирования | PASS | grace=2; repayment=7 |
| Инструменты | PASS | ReserveRules(target_coverage_quantile=0.9, quantile_conditioning='conditional_on_stage_gate_pass', contingency_funding_source='equity', standby_facility_commitment_fee=0.012, standby_facility_drawn_rate=0.16, standby_availability_years=2, standby_overrun_basis='annual_positive_overrun', standby_repayment_years=7) |
| Стоимость капитала | PASS | WACC из файла=0.14000000; по структуре=0.14000000 |
| Соглашения | PASS | Conventions(stage_gate_position='end_of_stage', price_pass_through_formula='multiplicative', commissioning_delay_scales_fixed_opex=False, commissioning_delay_scales_depreciation=False, failed_project_depreciates_in_operations=False, truncate_lognormals_in_mc=False) |
| Схема F1_Alloy_Metals | PASS | lognormal |
| Усечение F1_Alloy_Metals | PASS | MC=False; CSV=False; приоритет JSON для логнормальных |
| P10/P90 F1_Alloy_Metals | PASS | Остатки -0.001588, +0.000401; моменты сохранены |
| Схема F2_Petrochem_Monomer | PASS | lognormal |
| Усечение F2_Petrochem_Monomer | PASS | MC=False; CSV=False; приоритет JSON для логнормальных |
| P10/P90 F2_Petrochem_Monomer | PASS | Остатки -0.003692, +0.000097; моменты сохранены |
| Схема F3_EPC_Services | PASS | lognormal |
| Усечение F3_EPC_Services | PASS | MC=False; CSV=False; приоритет JSON для логнормальных |
| P10/P90 F3_EPC_Services | PASS | Остатки +0.003949, -0.000382; моменты сохранены |
| Схема F4_Industrial_Demand | PASS | truncated_normal |
| Усечение F4_Industrial_Demand | PASS | MC=True; CSV=True; приоритет JSON для логнормальных |
| P10/P90 F4_Industrial_Demand | PASS | Остатки -0.004402, +0.004402; моменты сохранены |
| Схема F5_Energy_Tariff | PASS | lognormal |
| Усечение F5_Energy_Tariff | PASS | MC=False; CSV=False; приоритет JSON для логнормальных |
| P10/P90 F5_Energy_Tariff | PASS | Остатки -0.002029, +0.003802; моменты сохранены |
| Операции P1 | PASS | Запас мощности 22.2222% |
| Этапы P1 | PASS | Годы [0, 1]; LOA=0.637500 |
| PERT P1 | PASS | Pert(min_a=8.0, mode_m=12.0, max_b=24.0, baseline_months=12.0) |
| P1: переменные | PASS | {'F2_Petrochem_Monomer': 0.75, 'F5_Energy_Tariff': 0.25} |
| P1: CAPEX t=0 | PASS | Без индексации |
| P1: CAPEX t=1 | PASS | {'F3_EPC_Services': 0.65, 'F1_Alloy_Metals': 0.35} |
| Операции P2 | PASS | Запас мощности 4.3478% |
| Этапы P2 | PASS | Годы [0]; LOA=1.000000 |
| PERT P2 | PASS | None |
| P2: переменные | PASS | {'F2_Petrochem_Monomer': 0.6, 'F1_Alloy_Metals': 0.4} |
| P2: CAPEX t=0 | PASS | {'F3_EPC_Services': 0.7, 'F1_Alloy_Metals': 0.3} |
| Операции P3 | PASS | Запас мощности 20.0000% |
| Этапы P3 | PASS | Годы [0, 1]; LOA=1.000000 |
| PERT P3 | PASS | None |
| P3: переменные | PASS | {'F1_Alloy_Metals': 0.7, 'F5_Energy_Tariff': 0.3} |
| P3: CAPEX t=0 | PASS | {'F3_EPC_Services': 0.55, 'F1_Alloy_Metals': 0.45} |
| P3: CAPEX t=1 | PASS | {'F3_EPC_Services': 0.55, 'F1_Alloy_Metals': 0.45} |
| Операции P4 | PASS | Запас мощности 33.3333% |
| Этапы P4 | PASS | Годы [0, 1]; LOA=0.544000 |
| PERT P4 | PASS | Pert(min_a=6.0, mode_m=9.0, max_b=18.0, baseline_months=9.0) |
| P4: переменные | PASS | {'F2_Petrochem_Monomer': 0.5, 'F1_Alloy_Metals': 0.5} |
| P4: CAPEX t=0 | PASS | Без индексации |
| P4: CAPEX t=1 | PASS | {'F3_EPC_Services': 0.6, 'F1_Alloy_Metals': 0.4} |

## Независимая сверка и тесты

- Excel и PDF — {'PASS': 1813}.
- Модульные и интеграционные тесты — 32 прошли, 0 завершились с ошибкой.
- Численные результаты 1.5(а, б, г) — dependence.csv и conventions.csv.
- Численная сверка 1.5(в), Excel Weighted — reconciliation.csv.

## Подтвержденные дефекты

### DEV-01 · real

- Источник — Первая версия src/calculators/cashflows.py. Тест — test_irr_with_zero_first_period.
- Ожидание — 10 % для [0, -100, 110]. Наблюдение — FAIL: None, TypeError при сравнении с 0.1.
- Числовой эффект — Ставка 10 % выпадала из отчета как N/A.
- Исправление — Снять множитель y^k для ведущих нулевых потоков перед поиском положительного корня. Повторная проверка — PASS в test_irr_with_zero_first_period.

### DEV-02 · real

- Источник — Первая версия src/calculators/reserves.py. Тест — test_sizing_conditions_on_every_gate_and_keeps_mc_capex_unchanged.
- Ожидание — Годовой базис из входа дает три результата сравнения. Наблюдение — FAIL: KeyError для annual_positive_overrun.
- Числовой эффект — Результаты 3 из 3 инструментов отсутствовали.
- Исправление — Сопоставить конфигурационные имена с рассчитанными рядами активного CAPEX. Повторная проверка — PASS в test_sizing_conditions_on_every_gate_and_keeps_mc_capex_unchanged.

### DEV-03 · real

- Источник — Первая сквозная сборка таблицы budget.csv. Тест — test_budget_csv_preserves_annual_and_total_columns.
- Ожидание — t=0: НИОКР 320; t=1: 0; итог 320 млн руб.. Наблюдение — FAIL: повтор ключа non_indexed, TypeError до записи CSV.
- Числовой эффект — 0 из 10 годовых записей сметы были доступны.
- Исправление — Выделить годовое значение non_indexed_year и сохранить общий non_indexed. Повторная проверка — PASS в test_budget_csv_preserves_annual_and_total_columns.

### DEV-04 · real

- Источник — Граничный сценарий с нулевой вероятностью первых ворот P1. Тест — test_no_passes_preserve_unconditional_results.
- Ожидание — N=0, условный NPV и условный резерв имеют статус недоступности. Наблюдение — FAIL: NaN вместо N/A, отдельный отказ при попытке найти условный резерв.
- Числовой эффект — 3 условные оценки NPV были недоступны и срывали экспорт общих результатов.
- Исправление — Сохранить безусловные результаты и указать пустую условную выборку явно. Повторная проверка — PASS в test_no_passes_preserve_unconditional_results.

### DEV-05 · real

- Источник — Граничный сценарий с нулевой долей базового долга. Тест — test_cash_analysis_survives_no_base_debt.
- Ожидание — N=0 для DSCR, расчет кассового разрыва сохраняется. Наблюдение — FAIL: IndexError при вычислении P10 из пустой выборки DSCR.
- Числовой эффект — Ковенантный расчет прерывался до выгрузки 100 кассовых траекторий теста.
- Исправление — Вернуть NOT_APPLICABLE для DSCR и сохранить независимые денежные оценки. Повторная проверка — PASS в test_cash_analysis_survives_no_base_debt.

### SRC-01 · исходные данные

- Источник — expert_correlations.csv. Тест — test_strict_pd_and_conflicting_pair.
- Ожидание — PD для Холецкого. Наблюдение — FAIL: LinAlgError: Matrix is not positive definite.
- Числовой эффект — λmin=-0.309913346.
- Исправление — Проекции Хайема и обеспечение строгой PD. Повторная проверка — PASS: λmin=0.000100000.

### SRC-02 · источник методики

- Источник — Лекция 11, слайд 23. Тест — test_exact_pert.
- Ожидание — Var(P1)=8.126984127 мес.². Наблюдение — FAIL: формула λ+2 дает 9.481481481 мес.².
- Числовой эффект — Завышение на 1.354497354 мес.².
- Исправление — Делитель α+β+1, согласованный со слайдом 22. Повторная проверка — PASS: точная дисперсия scipy.stats.beta.

### MUT-01 · контролируемая мутация

- Источник — Вариант stage_gate_position=beginning_of_stage. Тест — test_stage_one_failure_keeps_first_capex.
- Ожидание — В исходном режиме stage_gate_position=end_of_stage. Наблюдение — FAIL: отличается 13074 из 20000 путей.
- Числовой эффект — ΔE[NPV SPV]=+208.039108 млн руб..
- Исправление — Использован флаг из portfolio_projects.txt. Повторная проверка — PASS: test_stage_one_failure_keeps_first_capex в штатной конфигурации.

### MUT-02 · контролируемая мутация

- Источник — Вариант commissioning_delay_scales_fixed_opex=True. Тест — test_capacity_penalty_and_commissioning_boundaries.
- Ожидание — В исходном режиме commissioning_delay_scales_fixed_opex=False. Наблюдение — FAIL: отличается 12109 из 20000 путей.
- Числовой эффект — ΔE[NPV SPV]=+13.996813 млн руб..
- Исправление — Использован флаг из portfolio_projects.txt. Повторная проверка — PASS: test_capacity_penalty_and_commissioning_boundaries в штатной конфигурации.

### MUT-03 · контролируемая мутация

- Источник — Вариант failed_project_depreciates_in_operations=True. Тест — test_stage_two_failure_keeps_both_capex.
- Ожидание — В исходном режиме failed_project_depreciates_in_operations=False. Наблюдение — FAIL: отличается 12317 из 20000 путей.
- Числовой эффект — ΔE[NPV SPV]=+29.794513 млн руб..
- Исправление — Использован флаг из portfolio_projects.txt. Повторная проверка — PASS: test_stage_two_failure_keeps_both_capex в штатной конфигурации.

### MUT-04 · контролируемая мутация

- Источник — scale=sample_mean в логнормальном законе. Тест — test_lognormal_uses_arithmetic_moments.
- Ожидание — E[F1_Alloy_Metals]=1.030000. Наблюдение — FAIL: E=1.053233.
- Числовой эффект — Смещение +0.023233.
- Исправление — Передать exp(μln) как scale. Повторная проверка — PASS: E=1.030000.

Контролируемые мутации относятся к воспроизводящим экспериментам. Реальных ошибок реализации зафиксировано 5.

## Хронология

- 1.0 · Валидация · PASS · {'PASS': 47, 'WARN': 1}
- 1.1 · Excel · PASS · {'PASS': 1813}
- 1.3 · Корреляция · PASS · LinAlgError: Matrix is not positive definite
- 1.4 · Monte Carlo · PASS · E[NPV SPV]=247.091123 млн руб.
- 1.5 · Риск и инструменты · PASS · Две метрики стресса: 2 проверенных точек
- 7 · unittest · PASS · {'passed': 32, 'failed': 0, 'returncode': 0}

## Отчетность и сборка

- 8 · Графики · PASS · 8 графиков прошли численный аудит
- 9 · Документы · PASS · OPENED_AND_RENDERED
- 10 · Комплект · PASS · 60 файлов результатов

- Визуальный аудит PASS · 8 графиков и 3 офисных PDF проверены по SHA256.
