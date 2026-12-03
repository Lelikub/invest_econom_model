# Реестр формул

| ID | Метрика или правило | Формула и единицы | Источник | Реализация | Проверка |
|---|---|---|---|---|---|
| INPUT | Базовый CAPEX, доли, LOA | Сумма номинальных этапов в млн руб., доля в сумме, произведение вероятностей | Задание, с. 1–3 | DataValidationService.passport | test_budget_and_stage_gate_controls |
| LN | Логнормальный закон | σ²=ln(1+(s/m)²), μ=ln(m)−σ²/2, scale=e^μ | Лекция 11, 19 | marginal | test_lognormal_uses_arithmetic_moments |
| TN | Усеченный нормальный | G⁻¹(u)=Φ⁻¹(Φ(a)+u[Φ(b)−Φ(a)]) с восстановлением масштаба | Лекция 11, 16–17 | marginal | test_truncated_demand |
| PERT | Среднее и дисперсия | α=1+λ(m−a)/(b−a), β=1+λ(b−m)/(b−a), μ=a+(b−a)α/(α+β), Var=(μ−a)(b−μ)/(α+β+1), мес. и мес.² | Лекция 11, 22–23 | pert_law | test_exact_pert |
| CAPEX | Этап и индексация | Активность × смета × ΣwF. Ворота после этапа сохраняют его CAPEX | Задание, с. 3–4, лекция 52–55 | CapexCalculator | test_stage_one_failure_keeps_first_capex, test_stage_two_failure_keeps_both_capex |
| VOL | Выпуск, загрузка, задержка | min(мощность, спрос×F4) × max(0,1−max(0,m−baseline)/12) только в первый год, Q/мощность | Задание, с. 4, лекция 4–5 | OperationsCalculator | test_capacity_penalty_and_commissioning_boundaries |
| COST | Операции | P=P0[1+k(F2−1)], VC=Q×VC0×ΣwF, FC=FC0[1+s(F5−1)]+штраф при Q<порога | Задание, с. 3–4, лекция 60 | OperationsCalculator | test_pdf_ground_truth, test_capacity_penalty_and_commissioning_boundaries |
| TAX | Амортизация и налог | Освоенный CAPEX/срок, налог=max(0, база)×T, база соответственно EBIT проекта, ΣEBIT либо ΣEBIT−проценты−комиссия | Задание, с. 4, лекция 59 | TaxCalculator, DebtWaterfall | test_pdf_ground_truth, test_stage_two_failure_keeps_both_capex |
| DEBT | Долг и CFADS | База активных этапов × доля долга, проценты на начальный остаток, тело равными долями, CFADS=EBITDA−налог−комиссия−непокрытый перерасход в строительстве | Задание, с. 4, лекция 58–59 | DebtWaterfall | test_pdf_ground_truth |
| NPV | NPV и IRR | ΣFCF/(1+r)^t, WACC для бездолговых, kₑ для акционера, IRR как единственный допустимый корень при одной смене знака | Задание, с. 5, лекция 59 | discount, irr | test_irr_with_zero_first_period, test_dividend_policy_and_balance |
| CASH | Остаток, DSCR, FCFE | Кассовый водопад с фактическим CAPEX, DSCR=CFADS/обслуживание, FCFE=дивиденды−взносы | Задание, с. 4, лекция 58–59 | DebtWaterfall | test_dividend_policy_and_balance |
| TRIPLE | Частная корреляция и коридор | (rᵢⱼ−rᵢₖrⱼₖ)/√[(1−rᵢₖ²)(1−rⱼₖ²)], коридор rᵢₖrⱼₖ±корень | Лекция 11, 32–37 | inspect_triples | test_strict_pd_and_conflicting_pair |
| PD | Хайем и спектральный сдвиг | Чередование проекций PSD и единичной диагонали с поправкой Дикстры, затем (R+δI)/(1+δ) с λmin≥floor | Лекция 11, 36–37, численная схема в PROMPT_TEMPLATE | nearest_correlation, shift_to_pd | test_strict_pd_and_conflicting_pair |
| COPULA | Физический и латентный Pearson | Xᵢ=Gᵢ⁻¹[Φ((LZ)ᵢ)], для двух lognormal Corr=(e^(ρσᵢσⱼ)−1)/√[(e^σᵢ²−1)(e^σⱼ²−1)] | Лекция 11, 26, 30–31, 40 | CopulaPearson, PortfolioMonteCarloEngine.draw | test_randomness_and_gate_frequency |
| BRIDGE | Ошибка средних | E по одним воротам на базе, E на средних, E на MC, NPV консолидированный − сумма NPV | Задание, с. 7, лекция 2, 52–55 | decomposition | Тождество на каждой траектории |
| CI | ДИ средних и частот | s/√N и t-ДИ, нормальный ДИ Уолда при достаточно частых событиях, иначе Wilson | Лекция 11, 27, 46, 57 | summarize_mean, probability_interval | test_wilson_rare_event_is_finite |
| VAR | Абсолютный и относительный VaR | −q₀․₀₅ и E[NPV]−q₀․₀₅, млн руб. | Лекция 11, 42 | tail_risk | test_absolutely_profitable_tail_is_negative_loss |
| ES | CVaR, абсолютный и относительный | Средняя потеря худшей доли α с дробной массой. Эквивалент ξ+Σmax(−NPV−ξ,0)/(Nα); относительный = абсолютный + E[NPV] | Лекция 11, 43, 51 | tail_risk | test_fractional_atom |
| PORT | Sharpe, модифицированный RORAC | Портфель Σ(Bwᵢ/Capexᵢ)·NPVᵢ, μ/σ и μ/(μ−E[NPV в хвосте]) | Лекция 11, 48, 51 | optimize_weights | test_simplex_and_candidates, test_out_of_sample_evaluates_same_weights |
| RES | Резерв и Standby | P90 CAPEX при пройденных воротах − смета, выборка до лимита по положительному годовому перерасходу. PV комиссий и процентов с реализованным щитом | Лекция 11, 63–65 | analyze_reserves, DebtWaterfall | ReserveTests |
| REV | Обратный стресс | min√(zᵀR*⁻¹z) и min‖z‖₂ при min DSCR≤порог, z=(F−base)/s | Лекция 11, 61–62 | reverse_stress | ReverseStressTests |
