# Трассировка задания

| Задание | Что проверяется | Код | Проверка | Артефакт | Отчет / доклад / слайд | Статус |
|---|---|---|---|---|---|---|
| 1.0(1) | Веса затрат и CAPEX, ссылки и детерминированные этапы | DataValidationService.validate | test_budget_and_stage_gate_controls | validation.csv | 1.0 / Входы | Проверено |
| 1.0(2) | Матрица: симметрия, диагональ, границы | DataRepository.load, DataValidationService.validate | test_budget_and_stage_gate_controls | validation.csv | 1.0 / Входы | Проверено |
| 1.0(3) | Приоритет флагов и усечение F4 | marginal, DataValidationService.validate | test_truncated_demand | calibration.csv | 1.0 / Входы | Проверено |
| 1.0(4–5) | Горизонт, амортизация и запас мощности | DataValidationService.validate/passport | test_pdf_ground_truth | validation.csv, passport.csv | 1.0 / Входы | Проверено |
| 1.0(6) | kₑ, WACC, долг, налог | DataValidationService.validate | test_dividend_policy_and_balance | validation.csv | 1.0 / Входы | Проверено |
| 1.0(7) | P10/P90, моменты, PERT | marginal, pert_shapes | InputTests | calibration.csv, passport.csv | 1.0 / Входы | Проверено |
| 1.0, с. 3 | Контроль сметы, НИОКР, структуры, LOA и порога P3 | DataValidationService, CashFlowCalculator | InputTests, FinanceTests | passport.csv, budget.csv | 1.0 / Входы | Проверено |
| 1.1(1–2) | Годовые FCF, три NPV, основной и контрольный эталоны | PortfolioMonteCarloEngine.deterministic, Excel generate | FinanceTests, сверка | Ground_Truth.xlsx, reconciliation.csv | 1.1 / Эталон | Проверено |
| 1.1(3–4) | min DSCR и год, cash, все точки PDF t=0–2 | DebtWaterfall, Excel reconcile | test_pdf_ground_truth, сверка | annual.csv, reconciliation.csv | 1.1 / Ковенанты / 3 | Проверено |
| 1.1(5–6) | Три нелинейности, IRR N/A при провале | CashFlowCalculator, irr | FinanceTests | Ground_Truth.xlsx, nonlinearities.csv | 1.1 / Эталон | Проверено |
| 1.2 | Prompt Template, три класса и генераторы | calculators, models | InputTests, SimulationTests | docs/PROMPT_TEMPLATE.md | 1.2 / Метод | Проверено |
| 1.3, диагноз | Холецкий исходника, спектр, все тройки, частные, коридор и вопрос эксперту | CorrelationSanitizer, inspect_triples | test_strict_pd_and_conflicting_pair | correlation_triples.csv, correlation_diagnostics.json | 1.3 / Метод | Проверено |
| 1.3, коррекция | Хайем, сдвиг, строгая PD, Холецкий | nearest_correlation, shift_to_pd | test_strict_pd_and_conflicting_pair | correlation_pairs.csv, correlations.png | 1.3 / Метод | Проверено |
| 1.3, генерация | Копула, отличие Pearson, верификация PERT, ворот и маргиналей | CopulaPearson, MonteCarloEngine.draw | test_randomness_and_gate_frequency | marginals.csv, gates.csv, correlations.png | 1.3 / Метод | Проверено |
| 1.4(1) | N, seed, ДИ, сходимость и размер хвоста | summarize_mean, convergence | test_simulation_ledger | convergence.csv, scenarios.npz | 1.4 / Риск / 2 | Проверено |
| 1.4(2) | Сравнение безусловное и условное, четыре вклада, ориентир 2553,8 | npv_comparison, decomposition | test_weighted_capex, замыкание | npv_comparison.csv, bridge.csv, waterfall.png | 1.4 / Монте-Карло | Проверено |
| 1.4(3) | Независимые прогоны без потолка, штрафа, налогового отсечения | nonlinearities | test_capacity_penalty_and_commissioning_boundaries | nonlinearities.csv | 1.4 / Монте-Карло | Проверено |
| 1.4(4) | Гистограмма FD, ECDF, атомы проектов и смесь SPV | generate_charts, stage_gate_groups | chart_catalog.csv | npv_histogram.png, s_curve.png, repeated_npv.csv | 1.4 / Риск / 2 | Проверено |
| 1.5(1а–б) | Единичная и ρ=0,99, дисперсия и хвост | dependence_tests | Общие потоки ворот и сроков | dependence.csv, HARNESS_LOG.md | 1.5 / Риск | Проверено |
| 1.5(1в) | σ=0, контрольный Excel | deterministic, Excel reconcile | 1e-6 по взвешенному эталону | reconciliation.csv, Weighted в XLSX | 1.5 / Метод | Проверено |
| 1.5(1г) | Шесть инверсий с измеримым эффектом | convention_sensitivities | Число измененных траекторий и парный ДИ | conventions.csv | 1.5 / Метод | Проверено |
| 1.5(2), риск | Mean, std, квантили, P(NPV<0), VaR/ES, два расчета CVaR и масса в атоме | RiskMetrics, tail_risk | RiskTests | risk.csv | 1.5 / Риск / 2 | Проверено |
| 1.5(2), SPV | Lock-up, дефолт, cash gap, год первого нарушения, FCFE и P10 min DSCR | DebtWaterfall, RiskMetrics.covenants | test_dividend_policy_and_balance, test_simulation_ledger | covenants.csv, first_breach_year.csv, cash_dscr.png | 1.5 / Ковенанты / 3 | Проверено |
| 1.5(3) | Масштаб, simplex, база, Sharpe, RORAC, облако и независимая оценка | optimize_weights | OptimizationTests | portfolio_weights.csv, portfolio_cloud.png | 1.5 / Доли / 5 | Проверено |
| 1.5(4), размер | Условный/безусловный P90, активная/фиксированная база, год/сальдо | analyze_reserves | ReserveTests | reserve_sizing.csv | 1.5 / Резервы / 4 | Проверено |
| 1.5(4), инструменты | Три инструмента, стоимость, CAPEX, NPV, DSCR, дефолт, разрыв, использование | analyze_reserves, DebtWaterfall | ReserveTests | reserves.csv, reserve_projects.csv, reserves.png | 1.5 / Резервы / 4 | Проверено |
| 1.5(5), точка | Две нормы, обе стороны штрафа, границы и независимый повтор ядром | reverse_stress | ReverseStressTests | stress.csv, stress.png | 1.5 / Стресс / 6 | Проверено |
| 1.5(5), причины | Перенос цены, налоговый щит при постоянном долге, плотность и сценарий | reverse_stress | Колонки base_oat и capex_only | stress.csv | 1.5 / Стресс / 6 | Проверено |
| 1.6(1) | Подтвержденные ошибки, повторные PASS и отдельные мутации | defect_evidence, Harness | Development observations, unittest | HARNESS_LOG.md, logs/tests.log | 1.6 / Метод | Проверено |
| 1.6(2.1–2.2) | P50 портфеля и акционера, вероятность потерь и ДИ | RiskMetrics, отчеты | Сверка с risk.csv | DOCX и PPTX | 1.6 / Риск / 1–2 | По манифесту |
| 1.6(2.3–2.4) | Резерв и PV, P10 min DSCR и lock-up | analyze_reserves, covenants | Сверка с reserves.csv, dscr_summary.csv | DOCX и PPTX | 1.6 / Резервы и ковенанты / 3–4 | По манифесту |
| 1.6(2.5–2.6) | Доли и комбинированный дефолт | optimize_weights, reverse_stress | Сверка с portfolio_weights.csv, stress.csv | DOCX и PPTX | 1.6 / Доли, стресс / 5–6 | По манифесту |
| Сдача | Два DOCX, PPTX, формулы, логи, форматы и архив | PipelineController | verify_inventory, verify_package, office_audit | output, run_manifest.json | Приложения | По манифесту |
