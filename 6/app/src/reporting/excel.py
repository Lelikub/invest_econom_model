"""Independent Excel formulas and a cached-value reconciliation."""
from dataclasses import fields
from math import isfinite
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from scipy.optimize import brentq

from ..models import PortfolioData, SimulationResult


PROJECT_COLUMNS = (
    "year", "active_base", "capex", "volume", "utilization", "price", "revenue",
    "variable", "fixed", "penalty", "opex", "ebitda", "depreciation", "ebit",
    "tax", "fcf", "capacity", "discounted_fcf", "last_nonzero_sign", "sign_change",
)
FINANCE_COLUMNS = (
    "year", "active_base", "capex", "ebitda", "ebit", "opening_debt", "draw",
    "interest", "principal", "closing_debt", "equity", "unfunded_capex",
    "operating_tax", "cfads", "service", "dscr", "opening_cash", "cash_before_dividends",
    "dividends", "cash", "fcfe", "discounted_fcfe", "lockup", "default", "cash_gap",
)
PDF_CONTROLS = {
    "capex": ((1240, 0), (1600, 0), (0, 0)),
    "draw": ((744, 0), (960, 0), (0, 0)),
    "interest": ((0, 0), (93, 2), (213, 2)),
    "principal": ((0, 0), (0, 0), (243.43, 2)),
    "service": ((0, 0), (93, 2), (456.43, 2)),
    "depreciation": ((0, 0), (60, 2), (347.50, 2)),
    "fcf": ((-1240, 0), (-1448.50, 2), (953.13, 2)),
}


def _header(ws, row):
    for cell in ws[row]:
        if cell.value is not None:
            cell.fill = PatternFill("solid", fgColor="19394E")
            cell.font = Font(color="FFFFFF", bold=True)
            cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[row].height = 30


def _inputs(wb, d):
    ws = wb.create_sheet("Inputs")
    ws.append(("Раздел", "Ключ", "Значение", "Источник"))
    refs = {}

    def add(section, key, value, source):
        ws.append((section, key, value, source))
        refs[section, key] = f"Inputs!$C${ws.max_row}"

    for obj, section, source in (
        (d.meta, "meta", "portfolio_projects.txt"),
        (d.meta.model_conventions, "conventions", "portfolio_projects.txt"),
        (d.financing, "debt", "financing_and_covenants.txt"),
        (d.financing.dividend_policy, "debt", "financing_and_covenants.txt"),
        (d.reserve, "reserve", "financing_and_covenants.txt"),
        (d.settings, "settings", "config.json"),
    ):
        for field in fields(obj):
            value = getattr(obj, field.name)
            if isinstance(value, (str, bool, int, float)):
                add(section, field.name, value, source)
    for project in d.projects:
        for obj, prefix in ((project, ""), (project.operations, ""), (project.pert, "pert.")):
            if obj is None:
                continue
            for field in fields(obj):
                value = getattr(obj, field.name)
                if isinstance(value, (str, bool, int, float)):
                    add(project.id, prefix + field.name, value, "portfolio_projects.txt")
        for factor, weight in project.operations.var_cost_weights.items():
            add(project.id, "var_weight." + factor, weight, "portfolio_projects.txt")
        for i, stage in enumerate(project.stages, 1):
            section = f"{project.id}.stage{i}"
            for name in ("year", "capex_base", "pass_probability"):
                add(section, name, getattr(stage, name), "portfolio_projects.txt")
            for name, value in (stage.capex_driver_weights or {}).items():
                add(section, "capex_weight." + name, value, "portfolio_projects.txt")
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    _header(ws, 1)
    ws_drivers = wb.create_sheet("Drivers")
    keys = [field.name for field in fields(d.drivers[0])]
    ws_drivers.append(keys)
    driver_refs = {}
    for row, driver in enumerate(d.drivers, 2):
        ws_drivers.append([getattr(driver, key) for key in keys])
        for column, key in enumerate(keys, 1):
            driver_refs[driver.driver_id, key] = f"Drivers!${get_column_letter(column)}${row}"
    ws_drivers.freeze_panes = "B2"
    _header(ws_drivers, 1)
    ws_corr = wb.create_sheet("Expert Pearson")
    ws_corr.append(("driver_id", *d.correlations.names))
    for label, row in zip(d.correlations.names, d.correlations.expert, strict=True):
        ws_corr.append((label, *map(float, row)))
    _header(ws_corr, 1)
    return refs, driver_refs


def _rate_summary(ws, start, end, rate_column, flow_column, changes_column):
    ws.append(("NPV", f"=SUM({rate_column}{start}:{rate_column}{end})"))
    ws.append(("IRR", f'=IF(SUM({changes_column}{start}:{changes_column}{end})<>1,'
               f'"N/A: sign changes <> 1",IFERROR(IRR({flow_column}{start}:{flow_column}{end}),'
               f'IFERROR(IRR({flow_column}{start}:{flow_column}{end},-0.5),"N/A: no numeric root")))'))
    ws.cell(ws.max_row, 2).number_format = "0.00%"


def _project_blocks(ws, d, refs, driver_refs, weighted):
    ws.append(("Контрольный эталон" if weighted else "Основной эталон", "млн руб., если не указано иное"))
    ws.append((
        "Метод",
        "sample_mean, PERT mean, безусловные вероятности ворот" if weighted else
        "base_value, baseline_months, все ворота пройдены",
    ))
    ws.append(("Взвешивание", "Потолок, задержка и штраф применяются к выпуску успешного проекта. Затем применяется вероятность работы."))
    ws.append(("Поздний старт", "Поддерживается сокращение первого года без переноса недовыпуска на следующий."))
    ws.append(("Excel", "Значения пересчитываются формулами от импортированных входов."))
    _header(ws, 1)
    factor_key = "sample_mean" if weighted else "base_value"
    def factor(driver_id):
        return driver_refs[driver_id, factor_key]

    f2 = factor("F2_Petrochem_Monomer")
    f5 = factor("F5_Energy_Tariff")
    tax = refs["meta", "tax_rate"]
    wacc = refs["meta", "wacc"]
    lookup = {}
    for project in d.projects:
        def parameter(key):
            return refs[project.id, key]

        def cfg(key):
            return refs["conventions", key]

        stages = []
        for i, stage in enumerate(project.stages, 1):
            section = f"{project.id}.stage{i}"
            cost = refs[section, "capex_base"]
            index = "+".join(
                f"{refs[section, 'capex_weight.' + name]}*{factor(name)}"
                for name in (stage.capex_driver_weights or {})
            ) or "1"
            probability = refs[section, "pass_probability"] if weighted else "1"
            stages.append((refs[section, "year"], cost, index, probability))
        all_gate = "*".join(stage[3] for stage in stages)
        start_year = parameter("start_year")
        dep_years = parameter("depreciation_years")
        capacity = parameter("nominal_capacity")
        ws.append(())
        ws.append((project.id, project.name, "Вероятность операций", f"={all_gate}"))
        survival = f"$D${ws.max_row}"
        ws.append(PROJECT_COLUMNS)
        _header(ws, ws.max_row)
        start = ws.max_row + 1
        for year in range(d.meta.horizon_years):
            row = start + year
            def col(column):
                return f"{column}{row}"

            year_ref = col("A")
            active_terms, capex_terms, full_terms = [], [], []
            previous = "1"
            for stage_year, cost, index, probability in stages:
                active = f'IF({cfg("stage_gate_position")}="end_of_stage",{previous},{previous}*{probability})'
                active_terms.append(f"IF({year_ref}={stage_year},{cost}*{active},0)")
                capex_terms.append(f"IF({year_ref}={stage_year},{cost}*({index})*{active},0)")
                full_terms.append(f"{cost}*({index})")
                previous += f"*{probability}"
            if project.pert:
                baseline = parameter("pert.baseline_months")
                lam = refs["settings", "pert_lambda"]
                duration = (f'({parameter("pert.min_a")}+{lam}*{parameter("pert.mode_m")}+'
                            f'{parameter("pert.max_b")})/({lam}+2)') if weighted else baseline
                months_in_year = refs["settings", "months_per_year"]
                online_fraction = f"IF({year_ref}={start_year},1-MIN(1,MAX(0,({duration}-{baseline})/{months_in_year})),1)"
            else:
                online_fraction = "1"
            window = f"{year_ref}>={start_year}"
            demand = f'{parameter("base_demand")}*{factor(project.operations.demand_driver)}'
            volume_if_operating = f"MIN({capacity},{demand})*{online_fraction}"
            var_index = "+".join(
                f"{parameter('var_weight.' + name)}*{factor(name)}"
                for name in project.operations.var_cost_weights
            )
            price = parameter("base_price_per_unit")
            pt_delta = f'{parameter("price_pass_through_f2")}*({f2}-1)'
            fixed_energy = parameter("fixed_opex_energy_share")
            first_fixed = f'IF({cfg("commissioning_delay_scales_fixed_opex")},{online_fraction},1)'
            first_dep = f'IF({cfg("commissioning_delay_scales_depreciation")},{online_fraction},1)'
            dep_base = (
                f'IF({cfg("failed_project_depreciates_in_operations")},'
                f'SUM($C${start}:$C${start + d.meta.horizon_years - 1}),({"+".join(full_terms)})*{survival})'
            )
            nonzero_sign = f"IF({col('P')}<>0,SIGN({col('P')}),S{row-1})" if year else f"SIGN({col('P')})"
            sign_change = f"--(S{row-1}*{col('S')}=-1)" if year else "0"
            ws.append((
                year,
                "=" + "+".join(active_terms), "=" + "+".join(capex_terms),
                f"=IF({window},{volume_if_operating}*{survival},0)",
                f"={col('D')}/{capacity}",
                f'=IF({window},IF({cfg("price_pass_through_formula")}="multiplicative",{price}*(1+{pt_delta}),{price}+{pt_delta}),0)',
                f"={col('D')}*{col('F')}",
                f'={col("D")}*{parameter("base_var_cost_per_unit")}*({var_index})',
                f'=IF({window},{parameter("fixed_opex_base")}*(1+{fixed_energy}*({f5}-1))*{first_fixed}*{survival},0)',
                f'=IF(AND({window},{volume_if_operating}<{parameter("semi_fixed_threshold_pct")}*{capacity}),'
                f'{parameter("semi_fixed_penalty")}*{survival},0)',
                f"=SUM({col('H')}:{col('J')})",
                f"={col('G')}-{col('K')}",
                f"=IF(AND({window},{year_ref}<{start_year}+{dep_years}),{dep_base}/{dep_years}*{first_dep},0)",
                f"={col('L')}-{col('M')}", f"=MAX(0,{col('N')})*{tax}",
                f"={col('L')}-{col('O')}-{col('C')}", f"=IF({window},{capacity},0)",
                f"={col('P')}/(1+{wacc})^{year_ref}", "=" + nonzero_sign, "=" + sign_change,
            ))
        end = ws.max_row
        _rate_summary(ws, start, end, "R", "P", "T")
        lookup[project.id] = (start, end)

    ws.append(())
    ws.append(("SPV", "Цена = выручка / совокупный выпуск. Суммарная загрузка справочная, единицы выпуска различаются."))
    ws.append(PROJECT_COLUMNS)
    _header(ws, ws.max_row)
    start = ws.max_row + 1
    for year in range(d.meta.horizon_years):
        row = start + year
        def add(col):
            return "=SUM(" + ",".join(f"{col}{a + year}" for a, _ in lookup.values()) + ")"

        ws.append((
            year, add("B"), add("C"), add("D"), f"=IF(Q{row}=0,0,D{row}/Q{row})",
            f"=IF(D{row}=0,0,G{row}/D{row})", add("G"), add("H"), add("I"), add("J"), add("K"),
            add("L"), add("M"), add("N"), f"=MAX(0,N{row})*{tax}", f"=L{row}-O{row}-C{row}",
            add("Q"), f"=P{row}/(1+{wacc})^A{row}",
            f"=IF(P{row}<>0,SIGN(P{row}),S{row-1})" if year else f"=SIGN(P{row})",
            f"=--(S{row-1}*S{row}=-1)" if year else "=0",
        ))
    end = ws.max_row
    _rate_summary(ws, start, end, "R", "P", "T")
    lookup["SPV"] = (start, end)
    ws.freeze_panes = "B6"
    for start, end in lookup.values():
        for row in range(start, end + 1):
            ws[f"E{row}"].number_format = "0.00%"
    return lookup


def _debt_blocks(ws, d, refs, lookups):
    def cfg(key):
        return refs["debt", key]

    f = d.financing
    ws.append(("Долг, дивиденды и ковенанты", "млн руб., DSCR — коэффициент"))
    _header(ws, 1)
    ws.append(("DSCR", "Денежный поток для обслуживания долга / обслуживание долга. Пусто при нулевом обслуживании."))
    debt_share = cfg("debt_share_of_total_base_capex")
    grace = cfg("grace_period_years")
    tenor = cfg("repayment_years")
    lockup = cfg("covenant_dscr_lockup")
    default = cfg("default_dscr_threshold")
    tax = refs["meta", "tax_rate"]
    lookup = {}
    for mode, projects in lookups.items():
        ws.append(())
        ws.append((mode,))
        ws.append(FINANCE_COLUMNS)
        _header(ws, ws.max_row)
        start = ws.max_row + 1
        spv_start, _ = projects["SPV"]
        last = start + d.meta.horizon_years - 1
        for year in range(d.meta.horizon_years):
            row = start + year
            spv_row = spv_start + year
            opening_debt = f"J{row-1}" if year else "0"
            opening_cash = f"T{row-1}" if year else "0"
            debt_window = f"AND(A{row}>={grace},A{row}<{grace}+{tenor})"
            cash_min = cfg("minimum_cash_balance")
            grace_div = cfg("allow_dividends_during_grace")
            terminal = cfg("terminal_cash_sweep_year")
            ws.append((
                year, f"={mode}!B{spv_row}", f"={mode}!C{spv_row}",
                f"={mode}!L{spv_row}", f"={mode}!N{spv_row}", "=" + opening_debt,
                f"=B{row}*{debt_share}", f'=F{row}*{cfg("interest_rate")}',
                f"=IF({debt_window},SUM($G${start}:$G${last})/{tenor},0)",
                f"=IF(A{row}={grace}+{tenor}-1,0,F{row}+G{row}-I{row})",
                f'=B{row}*(1-{debt_share})+IF(A{row}=0,{cfg("initial_cash_equity_buffer")},0)',
                f"=IF(A{row}<{grace},MAX(0,C{row}-B{row}),0)",
                f"=MAX(0,E{row}-H{row})*{tax}", f"=D{row}-M{row}-L{row}",
                f"=H{row}+I{row}", f'=IF(O{row}>0,N{row}/O{row},"")', "=" + opening_cash,
                f"=Q{row}+K{row}+G{row}+D{row}-M{row}-C{row}-O{row}",
                f'=IF(A{row}={terminal},MAX(0,R{row}),IF(AND(OR(A{row}>={grace},{grace_div}),'
                f'ISNUMBER(P{row}),P{row}>={lockup}),MAX(0,R{row}-{cash_min}),0))',
                f"=R{row}-S{row}", f"=S{row}-K{row}",
                f'=U{row}/(1+{cfg("cost_of_equity")})^A{row}',
                f"=--AND({debt_window},ISNUMBER(P{row}),P{row}<{lockup})",
                f"=--AND({debt_window},ISNUMBER(P{row}),P{row}<{default})",
                f"=--(T{row}<0)",
            ))
        ws.append(("NPV акционера", f"=SUM(V{start}:V{last})"))
        dscr_start = f"INDEX($P${start}:$P${last},{grace}+1)"
        dscr_end = f"INDEX($P${start}:$P${last},{grace}+{tenor})"
        dscr_years = f"{dscr_start}:{dscr_end}"
        ws.append(("Минимум DSCR", f'=IF(COUNT({dscr_years})>0,MIN({dscr_years}),"")'))
        ws.append(("Год минимума DSCR", f'=IF(ISNUMBER(B{last+2}),MATCH(B{last+2},{dscr_years},0)+{grace}-1,"")'))
        ws.append(("Блокировка", f"=MAX(W{start}:W{last})"))
        ws.append(("Дефолт", f"=MAX(X{start}:X{last})"))
        ws.append(("Кассовый разрыв", f"=MAX(Y{start}:Y{last})"))
        lookup[mode] = (start, last)
        chart = LineChart()
        chart.title = f"Денежный остаток — {mode}"
        chart.y_axis.title = "млн руб."
        chart.x_axis.title = "Год"
        chart.width, chart.height = 15, 8
        chart.add_data(Reference(ws, min_col=20, min_row=start - 1, max_row=last), titles_from_data=True)
        chart.set_categories(Reference(ws, min_col=1, min_row=start, max_row=last))
        ws.add_chart(chart, f"AA{start}")
    ws.freeze_panes = "B6"
    return lookup


def _controls(wb, projects, debt):
    ws = wb.create_sheet("Comparison")
    ws.append(("Контрольные точки PDF, стр. 5", "Встроенные формулы Excel сравниваются с округлением PDF."))
    ws.append(("Тест 1.5в", "Сверка cached values Excel и Python в reconciliation.csv с полной точностью."))
    ws.append(("Метрика", "Год", "PDF", "Excel", "Отклонение", "Точность PDF", "Статус"))
    _header(ws, 1)
    _header(ws, 3)
    for name, expectations in PDF_CONTROLS.items():
        sheet = "Base" if name in PROJECT_COLUMNS else "Debt"
        index = (PROJECT_COLUMNS if sheet == "Base" else FINANCE_COLUMNS).index(name)
        start = projects["Base"]["SPV"][0] if sheet == "Base" else debt["Base"][0]
        col = get_column_letter(index + 1)
        for year, (expected, decimals) in enumerate(expectations):
            row = ws.max_row + 1
            ws.append((name, year, expected, f"={sheet}!{col}{start + year}", f"=D{row}-C{row}",
                       decimals, f'=IF(ROUND(D{row},F{row})=C{row},"PASS","FAIL")'))
    ws.freeze_panes = "D4"


def _format_workbook(wb):
    for ws in wb:
        for column in ws.columns:
            letter = column[0].column_letter
            names = [len(str(cell.value)) for cell in column if cell.value is not None and cell.data_type != "f"]
            ws.column_dimensions[letter].width = min(40, max(14, max(names, default=14) + 2))
        if ws.title in {"Inputs", "Drivers", "Expert Pearson"}:
            for row in ws:
                for cell in row:
                    if cell.data_type == "n" and isinstance(cell.value, (int, float)):
                        cell.font = Font(color="245EA0")
        else:
            for row in ws:
                for cell in row:
                    if (cell.data_type == "f" and cell.column > 1
                            and cell.number_format == "General"):
                        cell.number_format = "#,##0.0000;[Red]-#,##0.0000;0.0000"
        ws.sheet_view.showGridLines = False
    for column, width in {"A": 22, "B": 36, "C": 29, "D": 36}.items():
        wb["Inputs"].column_dimensions[column].width = width


def generate(path: Path, data: PortfolioData) -> None:
    wb = Workbook()
    base = wb.active
    base.title = "Base"
    weighted = wb.create_sheet("Weighted")
    debt = wb.create_sheet("Debt")
    refs, driver_refs = _inputs(wb, data)
    lookups = {
        mode: _project_blocks(wb[mode], data, refs, driver_refs, mode == "Weighted")
        for mode in ("Base", "Weighted")
    }
    debt_lookup = _debt_blocks(debt, data, refs, lookups)
    _controls(wb, lookups, debt_lookup)
    _format_workbook(wb)
    wb.save(path)


def _cached_blocks(ws):
    starts = [row for row in range(1, ws.max_row + 1) if ws.cell(row, 1).value == "year"]
    return {ws.cell(row - 1, 1).value: row + 1 for row in starts}


def _number(value):
    if value is None or value == "":
        return None
    numeric = float(value)
    return numeric if isfinite(numeric) else None


def _irr(fcf):
    signs = [v > 0 for v in fcf if v != 0]
    if sum(lhs != rhs for lhs, rhs in zip(signs, signs[1:])) != 1:
        return None
    # Inverse discount factor, avoiding the IRR singularity at rate -100%.
    def npv(discount):
        result = 0.0
        for flow in reversed(fcf):
            result = result * discount + flow
        return result

    left, right = 0.5, 2.0
    while left > 1e-10 and npv(left) * npv(right) > 0:
        left /= 2
        right *= 2
    if npv(left) * npv(right) > 0:
        return None
    return 1 / brentq(npv, left, right) - 1


def reconcile(path: Path, data: PortfolioData, base: SimulationResult,
              weighted: SimulationResult, *, recalculated: bool) -> list[dict]:
    """Compare native caches, preserving undefined DSCR separately from skipped checks."""
    wb = load_workbook(path, data_only=True)
    rows = []
    tol = data.settings.reconciliation_tolerance
    horizon = data.meta.horizon_years

    def compare(mode, project, name, year, actual, expected, tolerance=tol, optional=False, reference="Python"):
        if isinstance(actual, str) and actual.startswith("N/A") and optional:
            actual = None
        try:
            excel, target = _number(actual), _number(expected)
        except (TypeError, ValueError):
            excel, target = None, _number(expected)
        delta = excel - target if excel is not None and target is not None else None
        if not recalculated:
            status = "NOT_EXECUTED"
        elif excel is None and target is None and optional:
            status = "PASS" if actual is None or actual == "" else "FAIL"
        else:
            status = "PASS" if delta is not None and abs(delta) <= tolerance else "FAIL"
        rows.append(dict(mode=mode, project=project, metric=name, year=year, excel=actual,
                         python=target if reference == "Python" else None,
                         reference=reference, expected=target,
                         deviation=delta, tolerance=tolerance, status=status))

    for mode, result in (("Base", base), ("Weighted", weighted)):
        ws = wb[mode]
        starts = _cached_blocks(ws)
        flows = result.projects
        year_numbers = range(horizon)
        total_volume = flows.volume[0].sum(axis=0)
        total_capacity = [sum(p.operations.nominal_capacity for p in data.projects
                              if year >= p.operations.start_year) for year in year_numbers]
        for project_i, p in enumerate((*data.projects, None)):
            pid = p.id if p else "SPV"
            start = starts[pid]
            for metric in PROJECT_COLUMNS[1:16]:
                if metric == "opex":
                    expected = flows.fixed + flows.variable + flows.penalty
                else:
                    expected = getattr(flows, metric)
                if p is None:
                    if metric == "tax":
                        values = result.consolidated_tax[0]
                    elif metric == "fcf":
                        values = result.consolidated_fcf[0]
                    elif metric == "utilization":
                        values = [q / c if c > 0 else 0
                                  for q, c in zip(total_volume, total_capacity, strict=True)]
                    elif metric == "price":
                        values = [r / q if q > 0 else 0
                                  for r, q in zip(flows.revenue[0].sum(axis=0), total_volume, strict=True)]
                    else:
                        values = expected[0].sum(axis=0)
                else:
                    values = expected[0, project_i]
                col = PROJECT_COLUMNS.index(metric) + 1
                for year in year_numbers:
                    compare(mode, pid, metric, year, ws.cell(start + year, col).value, values[year])
            npv = flows.npv[0, project_i] if p else result.portfolio_npv[0]
            fcf = flows.fcf[0, project_i] if p else result.consolidated_fcf[0]
            compare(mode, pid, "npv", None, ws.cell(start + horizon, 2).value, npv)
            compare(mode, pid, "irr", None, ws.cell(start + horizon + 1, 2).value, _irr(fcf), optional=True)

        debt = wb["Debt"]
        start = _cached_blocks(debt)[mode]
        finance = result.finance
        for metric in ("opening_debt", "draw", "interest", "principal", "closing_debt",
                       "equity", "operating_tax", "cfads", "service", "dscr", "dividends",
                       "cash", "fcfe"):
            values = getattr(finance, metric)[0]
            col = FINANCE_COLUMNS.index(metric) + 1
            for year in year_numbers:
                compare(mode, "SPV", metric, year, debt.cell(start + year, col).value, values[year],
                        optional=metric == "dscr")
        for i, metric in enumerate(("equity_npv", "minimum_dscr", "minimum_year",
                                    "lockup", "default", "cash_gap")):
            expected = getattr(finance, metric)[0]
            if metric == "minimum_year" and expected < 0:
                expected = None
            compare(mode, "SPV", metric, None, debt.cell(start + horizon + i, 2).value,
                    expected, optional=metric in {"minimum_dscr", "minimum_year"})

    for row in wb["Comparison"].iter_rows(min_row=4, values_only=True):
        metric, year, expected, actual, _, decimals, pdf_status = row
        # The PDF controls report rounded display values, independent of the Python tolerance.
        pdf_tol = 0.5 * 10 ** -decimals + 1e-10
        compare("Base", "SPV", metric, year, actual, expected, pdf_tol, reference="PDF p.5")
        if recalculated and pdf_status != "PASS":
            rows[-1]["status"] = "FAIL"

    if recalculated:
        for ws in wb:
            for row in ws:
                for cell in row:
                    if cell.data_type == "e":
                        rows.append(dict(mode=ws.title, project=None, metric="formula_error", year=None,
                                         excel=cell.value, expected=None, reference=cell.coordinate,
                                         deviation=None, tolerance=None, status="FAIL"))
    wb.close()
    return rows
