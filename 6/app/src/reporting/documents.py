"""Management report for the investment committee and full report entry point."""
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from .evidence import csv_rows, weighted_reconciliation, workbook_inputs


INK = "18364D"
ACCENT = "237E6A"


def num(value, digits=1):
    return "н/д" if value is None else f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")


def pct(value, digits=2):
    return "н/д" if value is None else num(100*value, digits) + "%"


def ci(low, high, render=num):
    return f"{render(low)}–{render(high)}"


def band(row, key, render=pct):
    return f"{render(row[key])} [{ci(row[key+'_lo'], row[key+'_hi'], render)}]"


class ManagementReport:
    def __init__(self, path, summary):
        self.folder = path
        self.summary = summary
        self.doc = Document()
        section = self.doc.sections[0]
        section.top_margin = Inches(.72)
        section.bottom_margin = Inches(.65)
        section.left_margin = section.right_margin = Inches(.75)
        for name, font_size, color in (
            ("Normal", 10.5, "273D49"), ("Title", 27, INK),
            ("Heading 1", 19, INK), ("Heading 2", 12, ACCENT), ("Caption", 9, "455969"),
        ):
            style = self.doc.styles[name]
            style.font.name = "Arial"
            style.font.size = Pt(font_size)
            style.font.color.rgb = RGBColor.from_string(color)
        normal = self.doc.styles["Normal"].paragraph_format
        normal.line_spacing = 1.12
        normal.space_after = Pt(6)
        for name in ("Heading 1", "Heading 2", "Caption"):
            self.doc.styles[name].paragraph_format.space_before = Pt(6)
            self.doc.styles[name].paragraph_format.space_after = Pt(5)
        header = section.header.paragraphs[0]
        header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        header.add_run("ФИП 6  /  АНАЛИЗ ИНВЕСТИЦИЙ").font.size = Pt(8)
        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        footer.add_run("Учебный кейс  ·  ").font.size = Pt(8)
        number = OxmlElement("w:fldSimple")
        number.set(qn("w:instr"), "PAGE")
        footer._p.append(number)
        self.doc.core_properties.title = "Инвестиционный портфель P1–P4"
        self.doc.core_properties.subject = "Доклад руководству · практическая работа № 6"
        self.doc.core_properties.author = "Учебный проект ФИП"

    def p(self, text):
        self.doc.add_paragraph(text)

    def label(self, text):
        self.doc.add_paragraph(text, "Caption")

    def page(self, title):
        heading = self.doc.add_heading(title, 1)
        heading.paragraph_format.page_break_before = True

    def table(self, headers, rows):
        table = self.doc.add_table(rows=1, cols=len(headers))
        table.style = "Table Grid"
        marker = OxmlElement("w:tblHeader")
        table.rows[0]._tr.get_or_add_trPr().append(marker)
        for j, text in enumerate(headers):
            cell = table.rows[0].cells[j]
            shade = OxmlElement("w:shd")
            shade.set(qn("w:fill"), INK)
            cell._tc.get_or_add_tcPr().append(shade)
            run = cell.paragraphs[0].add_run(str(text))
            run.bold = True
            run.font.color.rgb = RGBColor(255,255,255)
        for i, row in enumerate(rows):
            cells = table.add_row().cells
            for cell, value in zip(cells, row):
                cell.text = str(value)
                if i % 2 == 0:
                    shade = OxmlElement("w:shd")
                    shade.set(qn("w:fill"), "EEF4F6")
                    cell._tc.get_or_add_tcPr().append(shade)
        for row in table.rows:
            rule = OxmlElement("w:cantSplit")
            row._tr.get_or_add_trPr().append(rule)
            for cell in row.cells:
                p = cell.paragraphs[0]
                p.paragraph_format.space_before = Pt(4)
                p.paragraph_format.space_after = Pt(4)
                for run in p.runs:
                    run.font.size = Pt(9.2)

    def plot(self, name, caption, width=6.7):
        path = self.folder / "charts" / name
        if not path.is_file():
            return
        paragraph = self.doc.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.add_run().add_picture(str(path), width=Inches(width))
        self.label(caption)

    def build(self):
        s = self.summary
        terms = workbook_inputs(self.folder)
        project_risk = {row["object"]:row for row in s["risk"]}
        spv, shareholder = project_risk["SPV"], project_risk["Акционер"]
        cov = {row["event"]: row for row in s["covenants"]}
        risk_dscr = s["dscr_summary"][0]
        seed_line = f"Монте-Карло · N={s['n']:,} · seed {s['seed']} · ДИ {pct(s['confidence'],0)}".replace(",", " ")
        self.doc.add_heading("Инвестиционный портфель P1–P4", 0)
        self.label("Доклад руководству · практическая работа № 6 · 2026")
        self.p("Четыре проекта импортозамещения образуют одну проектную компанию (SPV). "
               "Решение касается финансирования перерасхода и очередности инвестиций.")
        self.table(("Показатель", "Оценка", "95%-й ДИ"), [
            ("Медиана NPV SPV, млн руб.", num(spv["p50"]), ci(spv["p50_lo"],spv["p50_hi"])),
            ("Медиана NPV акционера, млн руб.", num(shareholder["p50"]),
             ci(shareholder["p50_lo"],shareholder["p50_hi"])),
            ("NPV SPV ниже нуля", pct(spv["p_negative"]), ci(spv["probability_lo"],spv["probability_hi"],pct)),
            ("Дефолт по DSCR", pct(cov["Дефолт"]["probability"]),
             ci(cov["Дефолт"]["lo"],cov["Дефолт"]["hi"],pct)),
            ("Кассовый разрыв", pct(cov["Кассовый разрыв"]["probability"]),
             ci(cov["Кассовый разрыв"]["lo"],cov["Кассовый разрыв"]["hi"],pct)),
        ])
        self.label(seed_line + ". NPV — чистая приведенная стоимость.")
        base = next(r for r in s["benchmarks"] if r["mode"] == "base" and r["object"] == "SPV")
        weighted = next(r for r in s["benchmarks"] if r["mode"] == "weighted" and r["object"] == "SPV")
        b = s["budget"]
        construction = [r for r in csv_rows(self.folder / "tables" / "budget.csv") if float(r["base"]) > 0]
        self.doc.add_heading("Смета и проверка эталона", 2)
        self.p(f"Капитальные затраты (CAPEX) — {num(b['capex'],0)} млн руб., из них НИОКР "
               f"{num(b['non_indexed'],0)} млн руб. ({pct(b['non_indexed_share'],1)}). Базовый долг "
               f"{num(b['debt'],0)} млн руб. и вклад {num(b['equity'],0)} млн руб. дополнены "
               f"буфером {num(b['equity_buffer'],0)} млн руб.")
        self.p("Смета по годам, млн руб. — " +
               ", ".join(f"t={r['t']}: {num(float(r['base']),0)}" for r in construction) + ".")
        self.table(("Проект", "Смета, млн руб.", "Доля", "Запас мощности", "Проход ворот"), [
            (r["project"],num(r["budget"],0),pct(r["base_weight"]),pct(r["capacity_headroom"]),
             pct(r["loa"])) for r in s["passport"]
        ])
        p3 = next(r for r in s["passport"] if r["project"] == "P3")
        self.p(f"Штраф P3 действует ниже {num(p3['trigger_volume'])} ед. (F4 ниже "
               f"{num(p3['trigger_factor'],2)}). P2 имеет самый малый запас мощности. "
               f"Базовый и взвешенный NPV SPV — {num(base['npv'])} и {num(weighted['npv'])} млн руб. "
               f"Отдельная оценка акционера использует {pct(s['equity_rate'],4)}, бездолговая — "
               f"WACC {pct(s['wacc'],0)}.")
        self.p(f"В плане минимальный коэффициент покрытия долга (DSCR) — {num(base['minimum_dscr'],2)} "
               f"в t={base['minimum_year']}. Взвешенные ворота снижают базу активных этапов "
               f"до {num(weighted['active_base'])} млн руб. Excel — {s['reconciliation'].get('PASS',0)} "
               "проверок со статусом PASS. Для эталонов ДИ неприменим.")
        self.p("В базовом эталоне все ворота пройдены, факторы и сроки плановые. Контрольный "
               "эталон использует средние факторов и PERT, веса этапов учитывают условные "
               "вероятности ворот. При отказе погашения ранее вложенного CAPEX нет, "
               "а внутренняя норма доходности (IRR) не определена для потока без смены знака.")

        self.page("Почему плановый NPV отличается от симуляции")
        bridge = [r for r in s["bridge"] if r["object"] == "SPV"]
        self.table(("Шаг", "Δ NPV, млн руб.", "95%-й ДИ"), [
            (r["effect"], num(r["mean"]), ci(r["ci_low"],r["ci_high"])) for r in bridge
        ])
        self.plot("waterfall.png", seed_line + ". Мост от базового плана к среднему NPV.")
        passed = next(r for r in s["comparison"] if r["object"]=="SPV" and r["sample"]=="Ворота пройдены")
        self.p(f"Средний NPV SPV — {num(spv['mean'])} млн руб. с ДИ {ci(spv['ci_low'],spv['ci_high'])} "
               f"и стандартной ошибкой {num(spv['se'],2)} млн руб. После прохождения всех ворот "
               f"средний NPV достигает {num(passed['mean'])} млн руб. (N={passed['n']}, "
               f"ДИ {ci(passed['ci_low'],passed['ci_high'])}). Отказ оставляет CAPEX освоенного этапа "
               "и прекращает последующие операции по проекту.")
        self.p("Парные прогоны показали вклад нелинейностей в средний NPV SPV. " +
               " ".join(f"{r['case']} дает {num(r['mean'])} млн руб. изменения "
                        f"(ДИ {ci(r['ci_low'],r['ci_high'])})." for r in s["nonlinearities"]))
        raw = s["correlation"]
        corridor = raw["corridors"][0]
        self.p(f"Калибровка P10/P90 уложилась в допуск файла. Для PERT использована точная бета-дисперсия. "
               f"Холецкий для исходных оценок дал ошибку. Конфликтные тройки выделили F2–F3 и "
               f"интервал {num(corridor['lower'],3)}…{num(corridor['upper'],3)} при фиксации остальных "
               "связей внутри этих троек. Нужна повторная оценка связи цен на мономеры и стоимости EPC. "
               f"После Хайема расхождение между целевым и ожидаемым Pearson не превышает "
               f"{num(raw['max_systematic_pearson'],4)}, а ошибка выборки относительно ожидаемого "
               f"{num(raw['max_sampling_pearson'],4)}.")
        self.p("Потери от ворот, изменение рынков и производственные ограничения следует учитывать до утверждения сметы.")

        self.page("Экономика проектов до и после ворот")
        unconditional = {r["object"]:r for r in s["comparison"] if r["sample"]=="Все"}
        conditional = {r["object"]:r for r in s["comparison"] if r["sample"]=="Ворота пройдены"}
        def mean_with_ci(row):
            return f"{num(row['mean'])} [{ci(row['ci_low'],row['ci_high'])}]"
        self.table(("Объект", "NPV план / взвеш.", "E[NPV] все [ДИ]",
                    "E[NPV] после ворот [ДИ]", "N после ворот"),
                   [(key, f"{num(r['base'])} / {num(r['weighted'])}", mean_with_ci(r),
                     mean_with_ci(conditional[key]), num(conditional[key]["n"],0))
                    for key,r in unconditional.items()])
        self.label(seed_line + ". NPV в млн руб. Для эталонов ДИ неприменим.")
        self.p("Для P2 и P3 отдельного технического отсева нет. Для P1 и P4 при провале "
               "первых ворот возникают точечные потери. Их видно в проектных распределениях. "
               "В SPV непрерывные потоки P2 и P3 распределяют этот вес по многим значениям NPV.")
        self.p(f"В нижних 5% выборки {num(s['convergence'][-1]['n_tail'],0)} сценариев. "
               "Этого достаточно для оценки хвостовых мер с показанными интервалами. "
               "Точность быстро снижается для существенно более редких событий.")
        self.doc.add_heading("Насколько результат зависит от связей факторов", 2)
        self.table(("Допущение", "Дисперсия NPV SPV", "CVaR95%, млн руб.", "Средняя корреляция NPV проектов"),
                   [(r["case"],num(r["variance"],0),num(r["cvar"]),num(r["avg_project_rho"],3))
                    for r in s["dependence"]])
        self.label(seed_line + ". Интервалы хвостовых метрик базовой модели приведены в полном отчёте.")
        self.p("Независимые факторы увеличили дисперсию, одновременно снизив среднюю потерю в хвосте. "
               "При латентной корреляции 0,99 хвостовая потеря выросла, а доходности проектов "
               "сохранили различия из-за ворот, сроков и разнонаправленного влияния спроса и затрат. "
               "С заданными маргиналями физический Pearson 0,99 недостижим для нескольких пар.")

        self.page("Риск доходности и долговые ковенанты")
        self.table(("Объект", "P10 / P50 / P90 NPV", "P(NPV<0) [95%-й ДИ]", "VaR / CVaR абс.", "VaR / CVaR отн."), [
            (r["object"], " / ".join(num(r[k],0) for k in ("p10","p50","p90")),
             f"{pct(r['p_negative'])} [{ci(r['probability_lo'],r['probability_hi'],pct)}]",
             f"{num(r['var'],0)} / {num(r['cvar'],0)}",
             f"{num(r['var_relative'],0)} / {num(r['cvar_relative'],0)}") for r in s["risk"]
        ])
        self.plot("s_curve.png", seed_line + ". При NPV = 0 высота каждой кривой даёт вероятность потерь для её выборки.")
        self.p(f"Для SPV P10 минимального DSCR составляет {num(risk_dscr['p10'],3)} "
               f"(ДИ {ci(risk_dscr['p10_lo'],risk_dscr['p10_hi'],lambda x:num(x,3))}). "
               f"Вероятность блокировки выплат при пороге {num(s['lockup_threshold'],2)} — "
               f"{pct(cov['Lock-up']['probability'])} (ДИ {ci(cov['Lock-up']['lo'],cov['Lock-up']['hi'],pct)}). "
               "Первый операционный год погашения долга требует отдельного контроля.")
        firsts = s["first_breach_year"]
        first_default = max((r for r in firsts if r["event"] == "Дефолт" and isinstance(r["t"], int)),
                            key=lambda r:r["count"])
        first_gap = max((r for r in firsts if r["event"] == "Кассовый разрыв" and isinstance(r["t"], int)),
                        key=lambda r:r["count"])
        self.p(f"Максимальная частота первого дефолта в t={first_default['t']} "
               f"({pct(first_default['probability'])}), первого разрыва в t={first_gap['t']} "
               f"({pct(first_gap['probability'])}). Риск отрицательного NPV и риск дефолта пересекаются "
               f"в {pct(cov['Дефолт и NPV<0']['probability'])} сценариев.")
        self.p("В хвостовом расчете VaR задает порог потерь, CVaR — среднюю потерю за порогом. "
               "Абсолютная мера отсчитывается от нуля, относительная — от среднего NPV. "
               "Хвостовое усреднение с учетом доли массы на квантиле совпадает с формулой "
               f"Рокафеллара–Урясева. Для акционера включение всего атома на границе "
               f"даёт {num(shareholder['cvar_naive'])} вместо {num(shareholder['cvar'])} млн руб.")

        self.page("Резерв финансирования")
        sizing = s["reserve_sizing"][0]
        cases = {"base":"Без резерва", "contingency":"Резерв акционера", "standby":"Лимит банка"}
        reserves = s["reserves"]
        self.table(("Инструмент","Кассовый разрыв","Дефолт","P10 min DSCR","E[NPV акц.]","PV инструмента"),
                   [(cases[r["case"]],pct(r["p_cash_gap"]),pct(r["p_default"]),num(r["p10_dscr"],3),
                     num(r["equity_npv"]),num(r["pv_cost"])) for r in reserves])
        self.plot("reserves.png", seed_line + ". NPV и PV в млн руб.")
        self.p(f"Из P90 CAPEX {num(sizing['quantile_capex'])} вычтена смета {num(sizing['budget'],0)}. "
               f"Получено {num(sizing['reserve'])} млн руб. (ДИ {ci(sizing['reserve_lo'],sizing['reserve_hi'])}, "
               f"N={sizing['sizing_n']}, все ворота пройдены). Безусловный P90 равен "
               f"{num(sizing['quantile_capex_unconditional'])} млн руб. и учитывает отмененные этапы.")
        x,y,z = reserves
        self.p(f"При активном базисе средний годовой положительный перерасход "
               f"{num(sizing['active_annual_positive_mean'],2)} млн руб. против "
               f"{num(sizing['active_net_positive_mean'],2)} после сальдирования. При полном плане "
               f"годовой и сальдированный результаты — {num(sizing['fixed_annual_positive_mean'],2)} "
               f"и {num(sizing['fixed_net_positive_mean'],2)} млн руб. Отменённые этапы по полной "
               "смете маскируют реальную годовую потребность, поэтому для выборки используется активный план.")
        self.p(f"Оценка кассового разрыва с резервом акционера {band(y,'p_cash_gap')}, "
               f"с лимитом банка {band(z,'p_cash_gap')}. Резерв акционера снижает ожидаемую "
               f"стоимость его вложений на {num(-y['delta_equity_npv'])} млн руб. из-за раннего "
               "фондирования. Standby повышает обслуживание долга. "
               "Условие его выбора — согласованные ковенанты, способные выдержать проверку на ухудшение DSCR.")
        self.p(f"При всех трёх инструментах средний бездолговой NPV проектов "
               f"{num(x['project_npv'])}, SPV {num(x['portfolio_npv'])} млн руб. "
               f"Плановый NPV SPV при расходовании и амортизации Contingency снижается с "
               f"{num(x['det_portfolio_npv'])} до {num(y['det_portfolio_npv'])} млн руб. "
               "В симуляции Contingency фондирует ликвидность одним взносом в t=0. "
               "Случайный CAPEX уже включает перерасход.")
        self.p(f"Standby предусматривает комиссию {pct(terms['reserve','standby_facility_commitment_fee'],1)} "
               f"на невыбранный лимит в t=0…{terms['reserve','standby_availability_years']-1}, "
               f"ставку {pct(terms['reserve','standby_facility_drawn_rate'],0)} на начальную задолженность "
               f"и {terms['reserve','standby_repayment_years']} равных выплат тела.")
        self.p("При приоритете ликвидности и сохранения дефолтного риска предпочтителен резерв "
               "акционера. Следующий шаг — проверить его поэтапное внесение. Standby требует пересмотра ковенантов.")

        self.page("Перераспределение бюджета")
        labels = {"base":"Базовый", "sharpe":"Sharpe", "rorac":"RORAC"}
        train = [r for r in s["portfolio_weights"] if r["sample"]=="training" and r["case"] in labels]
        valid = {r["case"]:r for r in s["portfolio_weights"] if r["sample"]=="validation"}
        self.table(("Портфель","P1","P2","P3","P4","E[NPV]","Риск, σ"),
                   [(labels[r["case"]],*(pct(r[p],1) for p in s["project_ids"]),
                     num(r["mean"]),num(r["std"])) for r in train])
        self.plot("portfolio_cloud.png", seed_line + ". Доходность и стандартное отклонение в млн руб.")
        self.p("Доли отражают распределение одной сметы. Потоки каждого проекта масштабируются "
               "вместе с мощностью и утопленным CAPEX. Ранжирование ведется по сумме проектных NPV. "
               "Если комитет примет доли, консолидированные ковенанты и модель мощности нужно пересчитать.")
        self.p("Sharpe делит средний NPV на стандартное отклонение при нулевом пороге. "
               "Модифицированный RORAC делит тот же NPV на ожидаемое недополучение в 5%-м хвосте "
               "относительно среднего. При нулевом знаменателе показатель не определён.")
        vs, vr = valid["sharpe"], valid["rorac"]
        self.p(f"При независимой проверке (N={vs['n']}, seed {s['validation_seed']}) прирост Sharpe "
               f"{num(vs['delta_sharpe'],4)} (ДИ {ci(vs['delta_sharpe_lo'],vs['delta_sharpe_hi'],lambda x:num(x,4))}), "
               f"прирост относительного RORAC {num(vr['delta_rorac'],4)} "
               f"(ДИ {ci(vr['delta_rorac_lo'],vr['delta_rorac_hi'],lambda x:num(x,4))}). "
               "Сохранение положительного прироста на новой выборке поддерживает перераспределение. "
               "Нулевая доля P2 в численном решении требует отдельного обоснования с учетом его "
               "ранней выручки и взаимодействий в SPV.")

        self.page("Комбинация факторов, приводящая к дефолту")
        stress = [r for r in s["stress"] if r["selected"]]
        self.table(("Расстояние","F1","F2","F3","F4","F5","DSCR / год"),
                   [(("Махаланобис" if r["metric"]=="mahalanobis" else "Диагональная"),
                     *(num(r[f"factor_F{i}"],3) for i in range(1,6)),
                     f"{num(r['minimum_dscr'],3)} / {r['year']}") for r in stress])
        self.plot("stress.png", "Численный граничный сценарий при базовых сроках и пройденных воротах. ДИ неприменим.")
        if len(stress)==2:
            ma = next(r for r in stress if r["metric"]=="mahalanobis")
            dg = next(r for r in stress if r["metric"]=="diagonal")
            std = {r["driver"].split("_")[0]: r["sample_std"] for r in s["calibration"]}
            def relative_change(key):
                delta = ma[f"sigma_{key}"]*std[key]
                return pct(delta/(ma[f"factor_{key}"]-delta),1)
            self.p(f"При учете зависимости дефолт наступает при одновременном росте "
                   f"факторов относительно базы на {', '.join(relative_change(f'F{i}') for i in range(1,6))} "
                   f"(F1–F5). Норма Махаланобиса {num(ma['norm_mahalanobis'],3)}, "
                   f"минимальная найденная диагональная норма {num(dg['norm_diagonal'],3)}. "
                   "В диагональной точке у P3 дополнительно включается штраф. "
                   f"Совместная лог-плотность точек {num(ma['joint_log_density'],3)} "
                   f"и {num(dg['joint_log_density'],3)} соответственно. "
                   "При заданных маргиналях и копуле первая комбинация правдоподобнее.")
            self.p("Затраты сплава сильнее бьют по P3 из-за отсутствия переноса в цену. "
                   "Перенос F2 в цену P1 и P2 покрывает только часть шока затрат. "
                   "Рост индексируемых CAPEX при фиксированной выборке долга дает амортизационный "
                   "щит, но увеличивает потребность в кассе.")
        self.page("Проверка модели и допущения")
        raw = s["correlation"]
        diag = {r["matrix"]:r for r in raw["diagnostics"]}
        self.p(f"Корреляции исправлены методом Хайема: общая правка "
               f"{num(diag['target']['fro_from_expert'],3)} против "
               f"{num(diag['shifted']['fro_from_expert'],3)} у спектрального сдвига. "
               "Вопрос эксперту F2–F3: за какой общий период получена отрицательная связь "
               "цен мономеров и EPC и сохранится ли её знак при одинаковом окне наблюдений?")
        self.p("Шесть соглашений проверены по одному на одинаковых случайных сценариях. "
               "Взвешенный эталон при нулевой волатильности проверен независимыми формулами Excel.")
        count, total, delta = weighted_reconciliation(self.folder)
        if delta is not None:
            self.p(f"Weighted прошёл {count} из {total} сравнений. Максимальное расхождение "
                   f"{delta:.3g} при допуске 10⁻⁶.")
        names = {
            "stage_gate_position": "Момент ворот",
            "price_pass_through_formula": "Формула цены",
            "commissioning_delay_scales_fixed_opex": "Постоянные затраты при задержке",
            "commissioning_delay_scales_depreciation": "Амортизация при задержке",
            "failed_project_depreciates_in_operations": "Амортизация при отказе",
            "truncate_lognormals_in_mc": "Усечение логнормальных",
        }
        self.table(("Инвертированное правило", "Δ среднего NPV SPV, млн руб.", "95%-й ДИ"),
                   [(names[r["convention"]],num(r["mean"],2),ci(r["ci_low"],r["ci_high"]))
                    for r in s["conventions"]])
        self.label(seed_line)
        self.doc.add_heading("Что проверено при входном контроле", 2)
        self.p("Проверены суммы весов, корреляционная матрица, флаги распределений, сроки долга "
               "и амортизации, мощность, стоимость капитала и квантили. "
               "Класс диагностики проверяет корреляции, движок моделирует потоки после ворот, "
               "анализатор оценивает риск, финансирование и стресс. Контракты приведены в Prompt Template.")
        real = sum(r["kind"]=="real" for r in s["defects"])
        self.p(f"Тесты — {s['tests']['passed']} PASS. Число подтвержденных дефектов реализации в Harness Log — {real}. "
               "Для каждого зафиксирована повторная проверка. Исполнены проверки матриц, нулевой "
               "волатильности и инверсии всех шести соглашений. Генератор и источники фиксируются "
               "в манифесте. Шесть вопросов для решения комитета сведены в отдельный меморандум.")
        self.doc.add_heading("Допущения для решения комитета", 2)
        self.p("Один вектор факторов применяется ко всем годам и проектам. Сроки и ворота "
               "генерируются независимо. Остаточная стоимость, оборотный капитал и доход "
               "на кассовый остаток приняты нулевыми. Долг и вклад рассчитываются по базовой "
               "смете активных этапов, проценты — на начало года. В grace дивиденды запрещены, "
               f"в t={s['horizon']-1} весь положительный остаток выплачивается акционерам.")
        self.doc.save(self.folder / "Доклад_руководству_ФИП_Практическая_6.docx")


def generate_documents(output: Path, summary: dict, docs: Path):
    from .full_report import generate_full_report

    generate_full_report(output, summary, docs)
    ManagementReport(output, summary).build()
