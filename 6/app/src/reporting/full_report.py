"""Russian-language technical report based on audited tables and graphics."""

import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from .evidence import conflicting_triples, csv_rows, weighted_reconciliation, workbook_inputs


FILENAME = "Итоговый_отчет_ФИП_Практическая_6.docx"
INK = RGBColor.from_string("18324A")
MUTED = RGBColor.from_string("43586A")


def number(value, digits=2):
    if value is None or value == "":
        return "н/п"
    return f"{float(value):,.{digits}f}".replace(",", " ").replace(".", ",").replace("-", "−")


def percent(value, digits=2):
    return "н/п" if value is None else number(100*float(value), digits) + " %"


def interval(low, high, fn=number):
    return "н/п" if low is None or high is None else f"[{fn(low)}; {fn(high)}]"


def short(driver):
    return driver.split("_")[0]


def read_table(output, name):
    return csv_rows(output / "tables" / f"{name}.csv")


class FullReport:
    def __init__(self, output, summary):
        self.output = output
        self.data = summary
        self.inputs_source = workbook_inputs(output)
        self.doc = Document()
        self.doc.core_properties.title = "Монте-Карло портфеля и S-Curve"
        self.doc.core_properties.subject = "ФИП · Практическая работа № 6"
        self.doc.core_properties.author = "Учебный расчёт"
        section = self.doc.sections[0]
        section.page_width = Cm(21)
        section.page_height = Cm(29.7)
        section.left_margin = Cm(2.5)
        section.right_margin = Cm(1.5)
        section.top_margin = Cm(2)
        section.bottom_margin = Cm(2)
        section.different_first_page_header_footer = True
        normal = self.doc.styles["Normal"]
        normal.font.name = "Times New Roman"
        normal.font.size = Pt(12)
        normal.paragraph_format.space_after = Pt(6)
        normal.paragraph_format.line_spacing = 1.1
        for label, size in (("Title", 24), ("Heading 1", 15), ("Heading 2", 12)):
            style = self.doc.styles[label]
            style.font.name = "Times New Roman"
            style.font.size = Pt(size)
            style.font.color.rgb = INK
            style.font.bold = label != "Title"
        caption = self.doc.styles["Caption"]
        caption.font.name = "Times New Roman"
        caption.font.size = Pt(10)
        caption.font.color.rgb = MUTED
        header = section.header.paragraphs[0]
        header.add_run("ФИП  /  Практическая работа № 6").font.color.rgb = MUTED
        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        page = OxmlElement("w:fldSimple")
        page.set(qn("w:instr"), "PAGE")
        footer._p.append(page)
        self.table_count = 0
        self.figure_count = 0
        self.conf = percent(summary["confidence"], 0)
        self.sample = (f"N = {number(summary['n'], 0)}, seed = {summary['seed']}, "
                       f"уровень доверия {self.conf}.")

    def text(self, value, style=None):
        return self.doc.add_paragraph(value, style)

    def heading(self, title, level=1):
        self.doc.add_heading(title, level)

    def center(self, value, before=0, size=12, bold=False):
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(before)
        r = p.add_run(value)
        r.font.size = Pt(size)
        r.bold = bold

    def table(self, label, headers, rows, widths=None, size=10):
        self.table_count += 1
        caption = self.text(f"Таблица {self.table_count}. {label}", "Caption")
        caption.paragraph_format.keep_with_next = True
        table = self.doc.add_table(rows=0, cols=len(headers))
        table.style = "Table Grid"
        table.autofit = False
        widths = widths or [17/len(headers)]*len(headers)
        for column, width in zip(table.columns, widths, strict=True):
            column.width = Cm(width)
        for i, values in enumerate((headers, *rows)):
            row = table.add_row()
            properties = row._tr.get_or_add_trPr()
            properties.append(OxmlElement("w:cantSplit"))
            if not i:
                properties.append(OxmlElement("w:tblHeader"))
            for value, width, cell in zip(values, widths, row.cells, strict=True):
                cell.width = Cm(width)
                p = cell.paragraphs[0]
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.space_after = Pt(2)
                p.paragraph_format.line_spacing = 1.0
                run = p.add_run(str(value))
                run.font.name = "Times New Roman"
                run.font.size = Pt(size)
                if not i:
                    run.bold = True
                    run.font.color.rgb = INK
                    shading = OxmlElement("w:shd")
                    shading.set(qn("w:fill"), "E8EEF4")
                    cell._tc.get_or_add_tcPr().append(shading)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(0)

    def figure(self, file, description, width=16.5):
        self.figure_count += 1
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_after = Pt(2)
        p.add_run().add_picture(str(self.output / "charts" / f"{file}.png"), width=Cm(width))
        caption = self.text(f"Рисунок {self.figure_count}. {description}", "Caption")
        caption.alignment = WD_ALIGN_PARAGRAPH.CENTER

    def cover(self):
        self.center("МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ\nРОССИЙСКОЙ ФЕДЕРАЦИИ")
        self.center("Российский химико-технологический университет\nимени Д. И. Менделеева",
                    before=12, size=14, bold=True)
        self.center("Кафедра логистики и экономической информатики", before=8)
        self.center("Финансово-инвестиционное проектирование\nнаукоёмких производств",
                    before=70, size=15)
        self.center("ОТЧЁТ ПО ПРАКТИЧЕСКОЙ РАБОТЕ № 6", before=32, size=16, bold=True)
        self.center("Монте-Карло портфеля и S-Curve", before=10, size=22, bold=True)
        self.center("Портфель импортозамещения P1–P4\nхимико-машиностроительного холдинга",
                    before=25, size=14)
        self.doc.add_page_break()

    def inputs(self):
        s = self.data
        b = s["budget"]
        self.heading("1.0. Объект, исходные данные и валидация")
        self.text("Цель работы — сопоставить детерминированную оценку проектов с распределением "
                  "результатов симуляции, определить риски компании специального назначения (SPV), "
                  "оценить финансирование перерасхода и проверить перераспределение капитала и "
                  "устойчивость графика долга. Чистая приведённая стоимость далее обозначается NPV, "
                  "капитальные затраты — CAPEX, операционные затраты — OPEX. Денежные значения "
                  "в таблицах приведены в млн руб., факторные индексы безразмерны.")
        projects = {
            "P1": "Линия синтеза ПЭЭК",
            "P2": "Катализаторы гидроочистки",
            "P3": "Криогенные компрессоры",
            "P4": "Мембранное газоразделение",
        }
        self.table("Смета, запас мощности и вероятность выхода на эксплуатацию (LOA)",
                   ("Проект", "Назначение", "CAPEX", "Доля", "Запас", "LOA"),
                   [(p["project"], projects[p["project"]], number(p["budget"], 0), percent(p["base_weight"]),
                     percent(p["capacity_headroom"]), percent(p["loa"]))
                    for p in s["passport"]], (1.8, 5.55, 2.2, 2.2, 2.6, 2.65))
        capex = [r for r in read_table(self.output, "budget") if float(r["base"]) > 0]
        structure = ", ".join(f"t={r['t']} — {number(r['base'], 0)}" for r in capex)
        p3 = next(p for p in s["passport"] if p["project"] == "P3")
        self.text(f"CAPEX {number(b['capex'], 0)}, по годам {structure}. Неиндексируемые НИОКР "
                  f"составляют {number(b['non_indexed'], 0)} ({percent(b['non_indexed_share'])}). "
                  f"Плановый долг {number(b['debt'], 0)}, собственный вклад {number(b['equity'], 0)}, "
                  f"отдельный денежный буфер {number(b['equity_buffer'], 0)}. Для P3 доплата включается "
                  f"при выпуске строго ниже {number(p3['trigger_volume'], 1)} ед. "
                  f"(F4 < {number(p3['trigger_factor'])}).")
        self.text("Два TXT загружены как JSON. Из portfolio_projects.txt получены календарь, параметры "
                  "этапов, операций и правила модели. risk_drivers_stats.csv задаёт законы и моменты, "
                  "expert_correlations.csv — экспертные корреляции, financing_and_covenants.txt — "
                  "условия финансирования. Задание, с. 1–3, задаёт контрольные ориентиры, "
                  "лекция 11 — методику, кафедральный шаблон — оформление.")
        counts = {status: sum(r["status"] == status for r in s["validation"])
                  for status in ("PASS", "WARN", "FAIL")}
        self.text(f"Входной аудит дал {counts['PASS']} PASS, {counts['WARN']} WARN, "
                  f"{counts['FAIL']} FAIL. Проверены ключи, конечность, веса, ссылки, сроки, "
                  "вероятности, размерности, единицы и порядок матрицы. Ставка собственного капитала "
                  f"{percent(s['equity_rate'], 4)} согласуется с WACC {percent(s['wacc'])} "
                  "после учёта налогового щита (лекция 11, слайд 59).")
        grace = self.inputs_source["debt", "grace_period_years"]
        self.text("Веса индексации и переменных затрат суммируются до 1 с допуском 10⁻⁹. "
                  "Матрица симметрична, диагональ единичная, элементы в [−1, 1]. "
                  "Флаги усечения согласованы. Для логнормальных законов при конфликте приоритет у JSON. "
                  f"Льготный период {grace} года и погашение "
                  f"{s['end_repayment']-s['start_repayment']+1} лет укладываются в "
                  f"горизонт {s['horizon']} лет. Амортизация всех проектов завершается в t={s['horizon']-1}.")
        self.table("Маргиналы и проверка квантилей (индексы, безразмерно)",
                   ("Фактор", "Закон", "E[F]", "σ[F]", "P10 / P90", "Отклонения от CSV"),
                   [(short(r["driver"]), "Логнорм." if r["distribution"] == "lognormal" else "Усеч. N",
                     number(r["mean"], 4), number(r["std"], 4), f"{number(r['p10'], 4)} / {number(r['p90'], 4)}",
                     f"{number(r['delta_p10'], 5)} / {number(r['delta_p90'], 5)}")
                    for r in s["calibration"]], (1.85, 2.1, 2.1, 2.1, 4.2, 4.65))
        self.text("Для F1–F3 и F5 по арифметическим моментам m, s рассчитаны "
                  "σ²ln = ln(1 + (s/m)²), μln = ln(m) − σ²ln/2 и scale = exp(μln). "
                  "Для F4 параметры исходной нормали отличены от моментов усечённого закона. "
                  "Квантили сопоставлены с CSV с допуском 0,005 (лекция 11, слайды 16–19).")
        pert = [r for r in s["passport"] if r["pert_mean"] is not None]
        self.table("Точные параметры бета-PERT для сроков пусконаладки",
                   ("Проект", "α", "β", "Среднее, мес.", "Дисперсия, мес.²"),
                   [(r["project"], *(number(r[k], 4) for k in ("pert_alpha", "pert_beta",
                                                              "pert_mean", "pert_variance")))
                    for r in pert])
        self.text("При весе моды λ параметры α = 1 + λ(m−a)/(b−a), β = 1 + λ(b−m)/(b−a). "
                  "Для среднего μ дисперсия равна (μ−a)(b−μ)/(α+β+1). Слайд 22 даёт "
                  "правильный частный делитель 7, формула на слайде 23 содержит λ+2 вместо λ+3.")

    def baseline(self):
        self.heading("1.1. Детерминированный эталон и финансовое ядро")
        s = self.data
        groups = {mode: {r["object"]: r for r in s["benchmarks"] if r["mode"] == mode}
                  for mode in ("base", "weighted")}
        base, weighted = groups["base"], groups["weighted"]
        self.table("Основной и взвешенный эталоны Excel/Python (ДИ н/п)",
                   ("Объект", "NPV, база", "IRR, база", "NPV, контроль", "IRR, контроль"),
                   [(key, number(base[key]["npv"]), percent(base[key]["irr"]),
                     number(weighted[key]["npv"]), percent(weighted[key]["irr"]))
                    for key in (*s["project_ids"], "SPV")]
                   + [("Акционер", number(base["SPV"]["equity_npv"]), percent(base["SPV"]["irr_equity"]),
                       number(weighted["SPV"]["equity_npv"]), percent(weighted["SPV"]["irr_equity"]))],
                   (3.15, 3.2, 3.2, 3.75, 3.7))
        self.text("Основной лист использует базовые факторы и сроки, все ворота пройдены. Взвешенный "
                  "лист использует sample_mean и средний PERT. CAPEX этапа умножается на вероятность "
                  "прохождения предшествующих ворот, операции и амортизация полного CAPEX — "
                  "на вероятность выхода проекта на эксплуатацию. Налог SPV рассчитан по сумме "
                  "взвешенных EBIT. Этот режим описывает модель на средних входах со взвешенными "
                  "этапами. Сценарное ожидание получено отдельно.")
        renames = {
            "capex": "CAPEX", "draw": "Выборка долга", "interest": "Проценты",
            "principal": "Погашение", "service": "Обслуживание", "depreciation": "Амортизация", "fcf": "FCF",
        }
        annual = read_table(self.output, "annual")
        base_spv = {int(row["t"]): row for row in annual if row["mode"] == "base" and row["object"] == "SPV"}
        self.table("Контрольные точки основного листа (ДИ н/п)",
                   ("Показатель", "t = 0", "t = 1", "t = 2"),
                   [(label, *(number(base_spv[t][key], 3 if key == "fcf" else 2) for t in (0, 1, 2)))
                    for key, label in renames.items()], (7.4, 3.2, 3.2, 3.2))
        rec = s["reconciliation"]
        excel = s["excel"]
        rest = f"Максимальное отклонение от Python {s['max_excel_delta']:.3g} млн руб. или единицы метрики." if s["max_excel_delta"] is not None else "Отклонение от Python не определялось."
        self.text(f"Статус пересчёта Excel — {excel['status']}. Контрольных сравнений пройдено "
                  f"{number(rec.get('PASS', 0), 0)}, ошибок {rec.get('FAIL', 0)}, "
                  f"без пересчёта {rec.get('NOT_EXECUTED', 0)}. {rest} "
                  "Допуск Test Case 1.5(в) составляет 10⁻⁶; печатные ориентиры задания "
                  "сверены с учётом их округления. В книге сохранены исходники, формулы, "
                  "годовые ряды Base/Weighted и таблица Debt.")
        self.text("Выпуск равен минимуму спроса и мощности. Просрочка пуска уменьшает "
                  "только выпуск первого операционного года через долю непотерянных месяцев. "
                  "Постоянные OPEX и амортизация за этот год сохраняются полностью. "
                  "Цена = P₀[1 + k(F2−1)]. Удельные переменные расходы и индексируемый CAPEX "
                  "рассчитаны по взвешенным факторам; постоянные расходы меняются "
                  "через энергетическую долю F5. После отказа ворот освоенный CAPEX "
                  "сохраняется, операции и амортизация прекращаются. Налог = ставка × max(база, 0). "
                  "Для проекта база — его прибыль до процентов и налогов (EBIT), для бездолговой "
                  "SPV — консолидированный EBIT, для долговой оценки — EBIT за вычетом процентов "
                  "и применимой комиссии. WACC используется для проекта/SPV, стоимость "
                  "собственного капитала — для фактических потоков акционера.")
        self.text(f"Минимум коэффициента покрытия обслуживания долга (DSCR) в основном "
                  f"эталоне {number(base['SPV']['minimum_dscr'], 4)} в t={base['SPV']['minimum_year']}, "
                  f"во взвешенном {number(weighted['SPV']['minimum_dscr'], 4)} "
                  f"в t={weighted['SPV']['minimum_year']}. В периоды с нулевым обслуживанием "
                  "DSCR не определён. Внутренняя норма доходности (IRR) рассчитана только при "
                  "одной смене знака и допустимом корне. Отказ ворот даёт неположительный "
                  "денежный поток без положительного возмещения, поэтому для него применяется NPV.")
        self.text("Базовый и взвешенный остатки денежных средств по годам показаны графиками "
                  "на листе Debt. Начальный буфер вносится в t=0. Регулярный вклад акционера "
                  "рассчитывается от активной базовой сметы в каждом году освоения. "
                  "В основном эталоне вклад без буфера составляет "
                  f"{number(float(base_spv[0]['equity'])-s['budget']['equity_buffer'],0)} млн руб. в t=0 "
                  f"и {number(base_spv[1]['equity'],0)} млн руб. в t=1. Фактические дивиденды "
                  "за вычетом взносов образуют денежный поток акционера (FCFE). "
                  "Обслуживание долга состоит из начальных процентов и равных выплат тела "
                  "в годы погашения. Регулярные дивиденды ограничены DSCR и денежным минимумом, "
                  "положительный остаток полностью распределяется в последний год. "
                  "Остаточная и терминальная стоимости, оборотный капитал и перенос налоговых "
                  "убытков приняты равными нулю. На остаток денежных средств проценты не начисляются. "
                  "Наблюдаемый отрицательный баланс переносится как дефицит.")

    def architecture(self):
        self.heading("1.2. Архитектура и Prompt Template")
        self.table("Публичные классы и вычислительный контракт",
                   ("Класс", "Вход", "Выход и проверка"),
                   [
                       ("CorrelationSanitizer", "Корреляции, имена факторов, допуски",
                        "Спектр, тройки и коридоры, Хайем, спектральный сдвиг, строгая PD, копула."),
                       ("PortfolioMonteCarloEngine", "Проверенные данные, факторы, сроки и ворота",
                        "Векторизированные годовые потоки, три объекта NPV, DSCR, денежные "
                        "остатки и события. Тесты ворот, затрат, долга и повторяемости."),
                       ("RiskAndOptimizationAnalyzer", "Финансовый эталон и симуляции",
                        "Статистика, оптимизация весов, резервы и стресс. Проверки хвостовой "
                        "массы, бюджета, финансирования, допустимости стресс-точки."),
                   ], (5.7, 4.5, 6.8))
        self.text("ApplicationInterface передаёт параметры командной строки PipelineController, "
                  "контроллер координирует сервисы, а калькуляторы получают типизированные "
                  "неизменяемые объекты данных через аргументы. Импорт и сохранение выполняет "
                  "репозиторий. Финансовая логика общая для численных режимов Python. "
                  "Формулы Excel самостоятельны. Подробные контракты, ошибки и тесты "
                  "приведены в docs/PROMPT_TEMPLATE.md, формулы и ссылки — в docs/formula_registry.md.")

    def correlation(self):
        self.heading("1.3. Конфликт экспертных корреляций и генерация")
        s = self.data
        c = s["correlation"]
        values = ", ".join(number(x, 6) for x in c["eigenvalues"])
        components = ", ".join(f"{short(k)} {number(v, 4)}" for k,v in c["eigenvector"].items())
        self.text(f"Исходный Холецкий — {c['cholesky']}. Собственные значения — {values}. "
                  f"Единичный собственный вектор при λmin — {components}. Знаки вектора "
                  "сопоставлены с частными корреляциями и собственными значениями каждой "
                  "из десяти троек (лекция 11, слайды 32–37).")
        pairs = s["correlation_pairs"]
        self.table("Экспертный, целевой, латентный и наблюдаемый Pearson",
                   ("Пара", "Исходный", "Хайем", "Сдвиг", "Латентный", "Ожид. Pearson", "Эмпирич.", "SE"),
                   [(f"{short(r['left'])}–{short(r['right'])}",
                     *(number(r[k], 4) for k in ("expert", "pearson_target", "shift", "latent",
                                                "expected_pearson", "empirical", "mc_se"))) for r in pairs],
                   (1.9, 2, 1.9, 1.95, 2.1, 2.7, 2.4, 2.05), 9)
        self.figure("correlations", f"Корреляционные матрицы, разность и наблюдаемые оценки. {self.sample}")
        if c["corridors"]:
            corridor = c["corridors"][0]
            pair = f"{short(corridor['left'])}–{short(corridor['right'])}"
            total, conflicts = conflicting_triples(self.output, f"{corridor['left']} / {corridor['right']}")
            self.table(f"Конфликтные тройки. Допустимы {total-len(conflicts)} из {total}",
                       ("Тройка", "λmin", "Определитель", f"Частная {pair}", "Коридор пары"),
                       [("–".join(map(short, r["triple"].split(" / "))),
                         number(r["minimum"],5), number(r["determinant"],5), number(r["partial"],5),
                         interval(r["lower"],r["upper"],lambda x:number(x,5))) for r in conflicts],
                       (3.4,2.4,3.2,3.1,4.9))
            bounds = interval(corridor["lower"], corridor["upper"], lambda v: number(v, 5))
            self.text(f"Пересечение конфликтных троек выделяет пару {pair} и коридор {bounds} "
                      "при фиксации остальных их элементов.")
            if corridor.get("full_lower") is not None and corridor.get("full_upper") is not None:
                self.text("Дополнение Шура для полной матрицы при сохранении остальных пар "
                          "задаёт более узкий интервал строгой PD — "
                          f"({number(corridor['full_lower'],5)}; {number(corridor['full_upper'],5)}). "
                          "При совместной коррекции Хайема меняются и другие элементы.")
            self.text("Вопрос адресован эксперту, оценившему F2–F3. За какой период и по каким "
                      "совпадающим наблюдениям получен отрицательный коэффициент для мономеров и "
                      "EPC-услуг? Сохраняется ли его знак после приведения обеих серий к общему окну "
                      "и проверки влияния цен на сплавы и тарифов?")
        matrices = {r["matrix"]:r for r in c["diagnostics"]}
        self.text(f"Возмущение по Фробениусу — Хайем {number(matrices['target']['fro_from_expert'], 5)}, "
                  f"спектральный сдвиг {number(matrices['shifted']['fro_from_expert'], 5)}. "
                  f"Хайем сошёлся за {c['higham_iterations']} итераций. "
                  f"Положительные минимальные собственные значения исправленных матриц "
                  f"{number(matrices['target']['eigen_min'], 6)} и "
                  f"{number(matrices['shifted']['eigen_min'], 6)} подтверждены Холецким. "
                  "Хайем выбран за меньшую общую правку и возможность распределить её между парами.")
        if c["corridors"]:
            others = [r for r in pairs if (r["left"], r["right"]) != (corridor["left"], corridor["right"])]
            avg = [sum(abs(r[k]-r["expert"]) for r in others)/len(others)
                   for k in ("pearson_target","shift")]
            peak = [max(abs(r[k]-r["expert"]) for r in others)
                    for k in ("pearson_target","shift")]
            self.text(f"Для остальных {len(others)} пар средняя абсолютная правка при Хайеме "
                      f"{number(avg[0],5)}, при сдвиге {number(avg[1],5)}. "
                      f"Максимальная правка соответственно {number(peak[0],5)} и {number(peak[1],5)}. "
                      "Компоненты F2 и F3 в собственном векторе одного знака и противоположны F1. "
                      "Положительные связи с F1 при отрицательной связи F2–F3 усиливают конфликт.")
        self.text("Порядок генерации — PCG64, независимые стандартные нормальные Z, "
                  "матрица Холецкого L, затем Φ(LZ) и обратные функции маргиналов "
                  "(лекция 11, слайды 26, 30–31). Для двух логнормальных законов "
                  "пересчёт Pearson в латентную корреляцию выполнен аналитически, "
                  "для смешанных — численной квадратурой. После парной калибровки "
                  "проверена строгая PD латентной матрицы. Предельная систематическая разница "
                  f"между достижимой и целевой физической корреляцией "
                  f"{number(c['max_systematic_pearson'], 5)}, максимальная разница "
                  f"эмпирики и теории {number(c['max_sampling_pearson'], 5)}. "
                  "Изменение Pearson происходит из-за нелинейного преобразования, "
                  "а отличие выборки от теоретической копулы — из-за ошибки Монте-Карло.")
        largest = max(abs(r["sampling_delta"])/r["mc_se"] for r in pairs)
        self.text(f"Для всех пар наблюдаемое отклонение от ожидаемого Pearson укладывается "
                  f"в {number(largest,2)} стандартной ошибки Монте-Карло. Сравнение прямо с "
                  "экспертной целью дополнительно включает систематический остаток калибровки.")
        self.table("Частоты прохождения ворот при допуске к этапу",
                   ("Проект", "Ворота", "Число допущенных", "Вероятность из входа", "Наблюдение"),
                   [(r["project"], r["gate"], number(r["eligible"],0), percent(r["expected_probability"]),
                     percent(r["observed_probability"])) for r in s["gate_statistics"]])
        self.text("Разные потоки PCG64 генерируют макрофакторы, сроки PERT и бинарные решения "
                  "ворот. Предполагается независимость ворот и сроков друг от друга и от факторов. "
                  "У каждого сценария один общий вектор факторов на все проекты и годы. "
                  "Эмпирические квантили и моменты факторов, сроки и размеры выборок записаны "
                  "в marginals.csv и gates.csv. Проверена положительность логнормальных факторов "
                  "и соблюдение заданных границ F4.")

    def simulation(self):
        s = self.data
        self.heading("1.4. Симуляция и ошибка средних")
        self.text(self.sample + " Стандартная ошибка среднего равна s/√N. Условные выводы имеют "
                  "свой фактический размер выборки, а детерминированные сравнения — ДИ н/п.")
        self.table("Математическое ожидание NPV и эталоны",
                   ("Объект / выборка", "N", "База", "Взвеш.", "Среднее MC", f"{self.conf} ДИ", "SE"),
                   [(f"{r['object']} / {'все' if r['sample'] == 'Все' else 'ворота'}",
                     number(r["n"],0), number(r["base"],1), number(r["weighted"],1),
                     number(r["mean"],1), interval(r["ci_low"],r["ci_high"],lambda v:number(v,1)),
                     number(r["se"],2)) for r in s["comparison"]],
                   (3.65, 1.7, 1.75, 1.75, 2.1, 4.1, 1.95), 9)
        self.table("Четыре вклада в изменение NPV SPV",
                   ("Вклад", "Изменение", f"{self.conf} ДИ изменения", "NPV после вклада"),
                   [(r["effect"], number(r["mean"]),
                     interval(r["ci_low"],r["ci_high"]), number(r["level"]))
                    for r in s["bridge"] if r["object"]=="SPV"], (5.3, 3.15, 4.75, 3.8))
        self.figure("waterfall", f"От базовой NPV к среднему Monte Carlo. {self.sample}")
        w = next(r for r in s["benchmarks"] if r["mode"]=="weighted" and r["object"]=="SPV")
        self.text(f"Номинальный CAPEX активных этапов во взвешенном эталоне "
                  f"{number(w['active_base'],1)} против {number(s['budget']['capex'],1)} при всех воротах. "
                  "В мосте для первого вклада берутся те же бинарные пути ворот при базе, "
                  "для второго — те же ворота при средних входах. Третий вклад меняет эти входы "
                  "на распределения, поэтому отражает нелинейность с выборочной ошибкой. "
                  "Неравенство Йенсена объясняет несовпадение этих оценок при кривизне. "
                  "Знак для всей модели устанавливается сравнением сценариев из-за сочетания "
                  "потолка, скачка штрафа и налогового отсечения. "
                  "Четвёртый вклад переводит сумму проектных NPV в консолидированную NPV "
                  "через изменение налоговой консолидации. Их сумма замыкается на каждой траектории. "
                  "Интервалы по каждому последующему проектному вкладу приведены в bridge.csv.")
        project_bridge = {(r["object"],r["effect"]):r["mean"] for r in s["bridge"]}
        self.table("Разложение изменения NPV по проектам, млн руб.",
                   ("Проект", "Ворота", "Сдвиг входов", "Нелинейность", "Консолидация SPV"),
                   [(p, *(number(project_bridge[p,k],1) for k in
                          ("Stage-Gate","Сдвиг входов","Нелинейность","Консолидация")))
                    for p in s["project_ids"]], (2.9,3.1,3.4,3.4,4.2))
        self.table("Отдельное отключение нелинейностей, парное сравнение",
                   ("Вариант", "Среднее NPV", "Δ к базовой MC", f"{self.conf} ДИ Δ"),
                   [(r["case"], number(r["mean_npv"]), number(r["mean"]),
                     interval(r["ci_low"],r["ci_high"])) for r in s["nonlinearities"]],
                   (5.35, 3.1, 3.55, 5))
        self.text("Положительная разница показывает, насколько каждая нелинейность уменьшает "
                  "средний NPV в исходной конфигурации. Это парные контрфакты на общих "
                  "случайных числах. Налоговые и производственные взаимодействия могут менять "
                  "результат одновременного отключения.")
        self.table("Сходимость на префиксах выборки",
                   ("N", "Среднее", "SE", "P(NPV < 0)", "Сценариев в 5%-хвосте"),
                   [(number(r["n"],0), number(r["mean"]), number(r["se"]),
                     percent(r["p_negative"]), number(r["n_tail"],0)) for r in s["convergence"]],
                   (2.5, 3, 2.5, 4, 5))
        all_mc = s["convergence"][-1]
        spv = next(r for r in s["risk"] if r["object"] == "SPV")
        self.text(f"Итоговая оценка среднего {number(all_mc['mean'])} с "
                  f"{self.conf} ДИ {interval(all_mc['ci_low'],all_mc['ci_high'])}. "
                  f"{number(all_mc['n_tail'],0)} наблюдений в нижних 5 % позволяют оценивать "
                  "VaR и среднюю потерю с явными интервалами. Эта выборка не даёт "
                  "такой же точности для событий с частотой на несколько порядков меньше.")
        self.table("Квантили и граница отрицательного NPV SPV",
                   ("Точка", "Оценка", f"{self.conf} ДИ"),
                   [(label, fn(spv[k]), interval(spv[lo],spv[hi],fn)) for k,lo,hi,label,fn in (
                       ("p10","p10_lo","p10_hi","P10",number),
                       ("p50","p50_lo","p50_hi","P50",number),
                       ("p90","p90_lo","p90_hi","P90",number),
                       ("p_negative","probability_lo","probability_hi","P(NPV < 0)",percent),
                   )], (5, 4, 8))
        self.figure("npv_histogram", f"Плотность NPV SPV; бины Фридмана–Дьякониса. {self.sample}")
        self.figure("s_curve", f"Эмпирическая S-кривая и условные группы ворот. {self.sample}")
        atoms = [a for a in s["atoms"] if a["object"] in ("P1","P4")]
        if atoms:
            facts = ", ".join(f"{a['object']} при NPV {number(a['npv'],0)} — "
                              f"{number(a['count'],0)} наблюдений ({percent(a['mass'])})" for a in atoms)
            self.text(f"Остановка после первого этапа формирует проектные атомы. {facts}. "
                      "Для SPV непрерывные потоки P2–P3 рассеивают веса групп по оси NPV. "
                      "Правило остановки отражено условными кривыми, а вероятность отрицательного "
                      "NPV снята при нулевой отметке ECDF.")

    def risks(self):
        s = self.data
        self.heading("1.5. Риск, ковенанты и устойчивость")
        self.heading("1.5.1. Обязательные сценарные тесты и хвостовой риск", 2)
        self.text(self.sample + f" Квантили и хвостовые меры сопровождаются интервалами "
                  f"по {s['bootstrap_samples']} бутстрэп-репликациям.")
        self.table("Граничные эксперименты зависимости, общие ворота и сроки",
                   ("Эксперимент", "Дисперсия", "CVaR95 %", "Средний Pearson NPV проектов"),
                   [(r["case"], number(r["variance"],0), number(r["cvar"],1),
                     number(r["avg_project_rho"],4)) for r in s["dependence"]], (6.2, 3.2, 3.25, 4.35))
        d = s["dependence"][-1]
        self.text("Единичная матрица факторов увеличила дисперсию относительно базовой "
                  "копулы, одновременно уменьшив среднюю потерю 5%-хвоста. "
                  "Околоединичная латентная зависимость усилила хвостовой риск. "
                  "Наблюдаемые Pearson факторов в этом режиме составляют "
                  f"{number(d['min_diff_driver_rho'],4)}–{number(d['max_diff_driver_rho'],4)}. "
                  "Положительное воздействие спроса и отрицательное воздействие затрат, "
                  "бинарные ворота и случайные сроки оставляют различия между проектами. "
                  "Режим Weighted в reconciliation.csv проверяет тест со σ=0 "
                  "без вызова вырожденных обратных функций.")
        passed, total, delta = weighted_reconciliation(self.output)
        if delta is not None:
            self.text(f"Для 1.5(в) сверено {passed} из {total} значений Weighted. "
                      f"Максимальное отклонение {delta:.3g} при допуске 10⁻⁶.")
        unattainable = [r for r in s["correlation_pairs"]
                        if r.get("physical_upper") is not None and r["physical_upper"] < .99]
        if unattainable:
            bounds = ", ".join(f"{short(r['left'])}–{short(r['right'])} "
                               f"{number(r['physical_upper'], 4)}" for r in unattainable)
            self.text("У нескольких пар верхняя достижимая граница Pearson ниже 0,99. "
                      f"Пределы при совместном движении факторных квантилей — {bounds}. "
                      "Поэтому стресс 0,99 задан на шкале латентных нормалей.")
        self.table("Инверсии правил 1.5(г) на общих случайных числах",
                   ("Правило", "Изменённых путей", "Δ среднего NPV", f"{self.conf} ДИ Δ"),
                   [(r["convention"].replace("_"," "), number(r["changed_paths"],0), number(r["mean"]),
                     interval(r["ci_low"],r["ci_high"])) for r in s["conventions"]],
                   (6.7, 2.95, 3.15, 4.2))
        self.table("Распределения NPV и вероятность отрицательного результата",
                   ("Объект", "Среднее", "Std", "P10", "P50", "P90", "P(NPV < 0) и ДИ"),
                   [(r["object"], *(number(r[k],1) for k in ("mean","std","p10","p50","p90")),
                     f"{percent(r['p_negative'])} " + interval(r["probability_lo"],r["probability_hi"],percent))
                    for r in s["risk"]], (2.6, 2.15, 2.15, 2.1, 2.1, 2.1, 3.8), 9)
        self.table("Потери в нижних 5 % распределения NPV, млн руб.",
                   ("Объект", "VaR абс.", "VaR отн.", "CVaR абс.", "CVaR отн.", "RU", "Наивное"),
                   [(r["object"], *(number(r[k],1) for k in
                                    ("var","var_relative","cvar","cvar_relative","cvar_ru","cvar_naive")))
                    for r in s["risk"]], (2.7, 2.4, 2.4, 2.4, 2.35, 2.35, 2.4), 9)
        compact_interval = lambda lo, hi: interval(lo,hi,lambda value:number(value,1))
        self.table(f"{self.conf} интервалы NPV, млн руб.",
                   ("Объект", "Среднее", "P10", "P50", "P90"),
                   [(r["object"], compact_interval(r["ci_low"],r["ci_high"]),
                     *(compact_interval(r[f"{k}_lo"],r[f"{k}_hi"]) for k in ("p10","p50","p90")))
                    for r in s["risk"]], (2.55,3.55,3.65,3.55,3.7), 9)
        self.table(f"{self.conf} интервалы мер потерь, млн руб.",
                   ("Объект", "VaR абс.", "VaR отн.", "CVaR абс.", "CVaR отн."),
                   [(r["object"],
                     *(compact_interval(r[f"{k}_lo"],r[f"{k}_hi"])
                       for k in ("var","var_relative","cvar","cvar_relative")))
                    for r in s["risk"]], (2.55,3.55,3.65,3.55,3.7), 9)
        self.text("Абсолютный VaR = −q₀․₀₅, относительный VaR = E[NPV] − q₀․₀₅. "
                  "Ожидаемая хвостовая потеря (CVaR, или ES) усредняет худшие 5 % "
                  "убытков с дробным весом массы на границе. Ту же величину даёт "
                  "формула Рокафеллара–Урясева (RU) при оптимальном пороге. "
                  "Наивная оценка включает все наблюдения, равные отсечке, "
                  "и может занизить размер потери. Крупные проектные атомы "
                  "учтены в отсечке при их попадании в хвост. "
                  "Границы ДИ по отдельным квантилям и мерам сохранены в risk.csv. "
                  "Для частот применён Уолд при достаточном числе событий и дополнений, "
                  "для редких результатов — интервал Уилсона (лекция 11, слайды 42–43, 46, 57).")
        for r in s["risk"]:
            if r["boundary_count"] > 1:
                self.text(f"Для объекта «{r['object']}» в точке отсечения "
                          f"{number(r['boundary_count'],0)} одинаковых наблюдений. "
                          f"Хвостовая взвешенная потеря {number(r['cvar'])}, "
                          f"наивное среднее после включения всего атома {number(r['cvar_naive'])}.")
        self.heading("1.5.2. Ковенанты и ликвидность", 2)
        self.table("Вероятности нарушений и совместных событий",
                   ("Событие", "Траекторий", "Вероятность", f"{self.conf} ДИ"),
                   [(r["event"], number(r["count"],0), percent(r["probability"]),
                     interval(r["lo"],r["hi"],percent)) for r in s["covenants"]],
                   (6.75, 3.05, 2.7, 4.5))
        self.figure("cash_dscr", f"Годовые квантили денежных остатков и DSCR. {self.sample}")
        dscr = s["dscr_summary"][0]
        self.text(f"P10 минимального DSCR за t={s['start_repayment']}–{s['end_repayment']} "
                  f"равен {number(dscr['p10'],4)}, ДИ "
                  f"{interval(dscr['p10_lo'],dscr['p10_hi'],lambda v:number(v,4))}. "
                  f"Порог блокировки дивидендов {number(s['lockup_threshold'])}, "
                  f"порог дефолта {number(s['default_threshold'])}. "
                  "Дефолт отражает недопокрытие обслуживания долга, кассовый разрыв — "
                  "отрицательный баланс, NPV < 0 — недостижение требуемой экономической доходности. "
                  "Совместные доли приведены отдельно.")
        first = [r for r in s["first_breach_year"] if r["t"]!="нет" and r["count"]]
        self.table("Год первого нарушения, ненулевые группы",
                   ("Событие", "Год", "Частота", f"{self.conf} ДИ"),
                   [(r["event"],r["t"],percent(r["probability"]),interval(r["lo"],r["hi"],percent))
                    for r in first], (6.6, 2.25, 3.55, 4.6))

    def optimization(self):
        s = self.data
        self.heading("1.5.3. Перераспределение единого бюджета", 2)
        labels = {"base":"Базовый", "sharpe":"Макс. Sharpe", "rorac":"Макс. RORAC"}
        rows = [r for r in s["portfolio_weights"] if r["case"] in labels and r["sample"]=="validation"]
        self.table("Доли, выбранные на обучающей выборке, и оценка на отдельной выборке",
                   ("Вариант", *s["project_ids"], "E[NPV]", "Std", "CVaR"),
                   [(labels[r["case"]], *(percent(r[p],1) for p in s["project_ids"]),
                     *(number(r[k],1) for k in ("mean","std","cvar"))) for r in rows],
                   (3.0,1.65,1.65,1.65,1.65,2.4,2.5,2.5), 9)
        self.figure("portfolio_cloud", f"Случайные портфели и два найденных решения. {self.sample}")
        self.text(f"Доходность для оптимизации получена на seed {s['seed']}, независимая оценка "
                  f"фиксированных весов — на seed {s['validation_seed']}, по {number(s['n'],0)} "
                  "сценариев на выборку. Доля wᵢ масштабирует исходный проект в B·wᵢ/CAPEXᵢ раз, "
                  "включая его мощность и невозвратный CAPEX. Это оценка маржинальной "
                  "ценности распределения, предполагающая пропорциональное тиражирование. "
                  "Долговые ковенанты SPV должны пересчитываться для новых масштабов независимо. "
                  "Sharpe использует нулевой порог, поскольку WACC уже включён в NPV. "
                  "Для RORAC риск-капитал — относительный CVaR = средний NPV минус хвостовой NPV. "
                  "При нулевой волатильности или исчезающем риск-капитале соответствующий "
                  "коэффициент не определён (лекция 11, слайды 48, 51).")
        self.table("Проверка вне выборки и парный прирост среднего к базе",
                   ("Вариант", "Sharpe", "RORAC", "Δ E[NPV]", f"{self.conf} ДИ Δ"),
                   [(labels[r["case"]], number(r["sharpe"],4),number(r["rorac"],4),
                     number(r.get("delta_mean")),
                     interval(r.get("delta_mean_lo"),r.get("delta_mean_hi"))) for r in rows],
                   (3.5,2.4,2.4,3.2,5.5))
        self.text("Оба решения увеличивают долю P1, уменьшают долю P3 и сокращают P2 в модели "
                  "с делимыми инвестициями. Дисперсия и хвост меняются по-разному, поэтому "
                  "критерии дают разные доли P3/P4. Углы и облако служили проверкой многократных "
                  "стартов и не заменяют эксплуатационную проверку тиражируемости. "
                  "Нулевой вес P2 означает угловое ограничение в постановке с единым бюджетом. "
                  "Решение по действующему проекту требует учёта обязательств, минимального "
                  "масштаба и продукционной синергии.")

    def reserves(self):
        s = self.data
        z = s["reserve_sizing"][0]
        rows = s["reserves"]
        labels = {"base":"Без резерва", "contingency":"Contingency", "standby":"Standby Facility"}
        self.heading("1.5.4. Резерв капитальных затрат и инструменты", 2)
        self.table("Размер резерва и зависимость от условия отбора",
                   ("Оценка", "N", "Млн руб.", f"{self.conf} ДИ"),
                   [
                       ("P90 CAPEX, все ворота", number(z["n_all_gates"],0),
                        number(z["quantile_capex_conditional"]),
                        interval(z.get("quantile_capex_conditional_lo"),z.get("quantile_capex_conditional_hi"))),
                       ("P90 CAPEX, все траектории", number(z["n"],0),
                        number(z["quantile_capex_unconditional"]),
                        interval(z["quantile_capex_unconditional_lo"],z["quantile_capex_unconditional_hi"])),
                       ("Резерв", number(z["sizing_n"],0),number(z["reserve"]),
                        interval(z["reserve_lo"],z["reserve_hi"])),
                   ], (6.2,2.35,3.05,5.4))
        self.table("Чувствительность к базе и расчёту перерасхода",
                   ("База", "Годовой Σmax, среднее", "Сальдо maxΣ, среднее", "Средняя разница"),
                   [(label,number(z[f"{key}_annual_positive_mean"]),number(z[f"{key}_net_positive_mean"]),
                     number(z[f"{key}_annual_minus_net_mean"])) for key,label in
                    (("active","Активные этапы"),("fixed","Фиксированная полная смета"))],
                   (4.65,4.2,4.25,3.9))
        if z.get("status") == "BLOCKED":
            self.text("Расчёт условного резерва и сравнительный прогон инструментов остановлены "
                      "из-за отсутствия траекторий с прохождением всех ворот в выборке. "
                      "Сохранены безусловный P90 и оценки перерасхода.")
            return
        self.text("Лимит определён как P90 совместного номинального CAPEX "
                  f"минус смета {number(z['budget'],0)}, то есть {number(z['reserve'])} млн руб. "
                  "Квантили отдельных проектов не суммировались. Договорная база ежегодной "
                  "выборки — положительная разница фактического CAPEX с базой активных этапов. "
                  "Фиксированный полный план учитывал бы неосвоение отменённых этапов "
                  "как снижение суммарной потребности. Сальдирование может скрыть временную "
                  "потребность отдельного года (лекция 11, слайды 63–65).")
        self.text(f"Компенсация между годами возникает в "
                  f"{percent(z['active_annual_minus_net_probability'])} сценариев активного плана "
                  f"и в {percent(z['fixed_annual_minus_net_probability'])} при полной смете. "
                  "В обоих годах индексируемые затраты зависят от общих факторов сплава и EPC. "
                  "По активным этапам перерасход часто имеет один знак. При полной смете "
                  "отменённый второй этап создаёт отрицательное отклонение и сильнее уменьшает сальдо.")
        self.table("Monte Carlo: денежные эффекты и стоимость инструмента",
                   ("Инструмент", "E[NPV проектов]", "E[NPV SPV]", "E[NPV акц.]", "PV инструм.", "Разрыв", "Дефолт", "P10 DSCR"),
                   [(labels[r["case"]], *(number(r[k],1) for k in
                                          ("project_npv","portfolio_npv","equity_npv","pv_cost")),
                     percent(r["p_cash_gap"],1), percent(r["p_default"],1), number(r["p10_dscr"],3))
                    for r in rows], (3.25,2.25,2.05,2.05,1.85,1.75,1.75,2.05), 9)
        self.figure("reserves", f"Кассовый и кредитный риск, денежный эффект инструментов. {self.sample}")
        self.table(f"{self.conf} интервалы для инструментов, выборки по {number(s['n'],0)}",
                   ("Инструмент", "Разрыв", "Дефолт", "P10 DSCR", "E[NPV акц.]", "PV инструм."),
                   [(labels[r["case"]],
                     *(interval(r[f"{k}_lo"],r[f"{k}_hi"],fn) for k,fn in (
                         ("p_cash_gap",percent),("p_default",percent),
                         ("p10_dscr",lambda v:number(v,3)),("equity_npv",lambda v:number(v,1)),
                         ("pv_cost",lambda v:number(v,1)))))
                    for r in rows], (3.15,2.85,2.85,2.55,2.85,2.75), 9)
        self.table("Фондирование, недопокрытие и парная разница",
                   ("Инструмент", "Лимит", "P(исп.)", "Средн. исп.", "Средн. непокр.", "Δ E[NPV акц.] и ДИ"),
                   [(labels[r["case"]], number(r["instrument_limit"],1),percent(r["p_use"],1),
                     number(r["mean_used"],1),number(r["mean_uncovered"],1),
                     f"{number(r['delta_equity_npv'],1)} "
                     f"{interval(r['delta_equity_npv_lo'],r['delta_equity_npv_hi'],lambda v:number(v,1))}")
                    for r in rows], (3.3,2,2,2.2,2.5,5), 9)
        self.table("Детерминированная смета с инструментами и амортизацией (ДИ н/п)",
                   ("Инструмент", "ΣNPV проектов", "NPV SPV", "NPV акционера", "Min DSCR"),
                   [(labels[r["case"]], *(number(r[k]) for k in
                                          ("det_project_npv","det_portfolio_npv","det_equity_npv","det_min_dscr")))
                    for r in rows], (4.2,3.35,3.15,3.45,2.85))
        self.text("В базовом инвестиционном бюджете Contingency распределён по фактическим "
                  "долям сметы, осваивается как расходы и амортизируется с пуска. Постатейные "
                  "NPV P1–P4 сохранены в reserve_projects.csv. В Monte Carlo Contingency "
                  "представляет дополнительный взнос в t=0 с возвратом через обычные выплаты "
                  "и финальный sweep. CAPEX и амортизация уже учтены в сценариях. PV номинальной "
                  "блокировки до sweep и парная разница E[NPV акционера] измеряют разные денежные эффекты.")
        terms = self.inputs_source
        repayment = terms["reserve","standby_repayment_years"]
        availability = terms["reserve","standby_availability_years"]
        self.text(f"По Standby комиссия {percent(terms['reserve','standby_facility_commitment_fee'],1)} "
                  f"начисляется в t=0…{availability-1} на лимит после выборки года. "
                  f"Ставка {percent(terms['reserve','standby_facility_drawn_rate'],0)} применяется "
                  f"к начальной задолженности. Тело гасится {repayment} равными долями "
                  f"в t={s['start_repayment']}…{s['start_repayment']+repayment-1}. "
                  "PV — комиссии и проценты за вычетом реализованного "
                  "налогового щита, с дисконтированием по стоимости собственного капитала. "
                  "Резервная потребность сверх лимита и фактический кассовый разрыв "
                  "считаются отдельно. Интервалы и парные разницы в reserves.csv условны "
                  "на рассчитанном лимите; неопределённость его оценки показана в reserve_sizing.csv.")
        self.text("В учебном кейсе Contingency даёт меньшую вероятность разрыва и сохраняет "
                  "долговое покрытие ценой заморозки капитала. Standby сохраняет больше стоимости "
                  "для акционера, но ухудшает долговое покрытие. Если комитет требует "
                  "снижения дефолтного риска, условия лимита и график выплат нужно изменить "
                  "и повторно проверить на сценариях до выбора инструмента.")

    def stress(self):
        self.heading("1.5.5. Обратный стресс-тест", 2)
        s = self.data
        rows = s["stress"]
        selected = {r["metric"]:r for r in rows if r["selected"]}
        self.table("Две нормы расстояния и две стороны порога P3 (ДИ н/п)",
                   ("Норма поиска", "Штраф", "DSCR", "Год", "d Мах.", "d диаг.", "Ограничения"),
                   [("Махаланобиса" if r["metric"]=="mahalanobis" else "Диагональная",
                     "Да" if r["branch"]=="penalty" else "Нет", number(r.get("minimum_dscr"),6),
                     r.get("year","н/п"), number(r.get("norm_mahalanobis"),4),
                     number(r.get("norm_diagonal"),4),r.get("active_constraints","н/п"))
                    for r in rows], (3.6,2,2.35,1.6,2.15,2.1,3.2), 9)
        if "mahalanobis" not in selected or "diagonal" not in selected:
            self.text("Полные допустимые решения по двум метрикам отсутствуют. "
                      "Ветви, статусы и диагностические значения сохранены в stress.csv.")
            return
        m, d = selected["mahalanobis"], selected["diagonal"]
        self.table("Факторы двух выбранных комбинаций",
                   ("Драйвер", "F, Махаланобис", "z, Махаланобис", "F, диагональ", "z, диагональ"),
                   [(f"F{i}", number(m[f"factor_F{i}"],5), number(m[f"sigma_F{i}"],4),
                     number(d[f"factor_F{i}"],5), number(d[f"sigma_F{i}"],4)) for i in range(1,6)])
        self.figure("stress", f"Комбинации драйверов при базовых сроках и пройденных воротах. "
                    f"Seed решателя {s['seed']}, статистический ДИ н/п.")
        quoted = ", ".join(f"F{i} = {number(m[f'factor_F{i}'], 4)}" for i in range(1,6))
        self.text(f"Базовый минимум DSCR {number(m['baseline_min_dscr'],4)}. Дефолтная "
                  f"граница при метрике Махаланобиса достигается в t={m['year']} "
                  f"при одновременном сочетании индексов {quoted}. "
                  f"Поток обслуживания CFADS {number(m['cfads_mln'])}, сумма обслуживания "
                  f"{number(m['debt_service_mln'])}. Диагональная метрика выбирает другую комбинацию "
                  "с более низким спросом и со штрафом P3.")
        self.text("Метрика Махаланобиса использует исправленную экспертную матрицу R* "
                  "и z относительно base_value в единицах sample_std. Поиск "
                  "differential_evolution → SLSQP выполнен с мультистартом и жёсткими "
                  "границами CSV. Ограничение min DSCR ≤ порога проверено повторным "
                  "финансовым прогоном. На границе P3 при остальных базовых факторах "
                  f"DSCR слева {number(m['threshold_probe_below_dscr'],4)}, "
                  f"справа {number(m['threshold_probe_above_dscr'],4)}. "
                  f"Лог-плотность совместного закона для выбранных точек "
                  f"{number(m['joint_log_density'],4)} и {number(d['joint_log_density'],4)} "
                  "соответственно. Она показывает относительную согласованность комбинаций "
                  "с распределением; вероятность отдельной точки непрерывного закона равна нулю. "
                  "Поиск эвристический, глобальный сертификат отсутствует "
                  "(лекция 11, слайды 61–62).")
        self.table("По одному фактору вокруг базы, отклонения DSCR",
                   ("Драйвер", "Полный эффект", "Только CAPEX и налоговый щит"),
                   [(f"F{i}",number(m[f"base_oat_dscr_delta_F{i}"],5),
                     number(m[f"capex_only_dscr_delta_F{i}"],5)) for i in range(1,6)], (3.5,5.3,8.2))
        parameters = self.inputs_source
        f1, f2 = (next(r["driver"] for r in s["calibration"] if short(r["driver"]) == key)
                  for key in ("F1", "F2"))
        var = lambda project, driver: percent(parameters.get((project, "var_weight." + driver)), 0)
        pt = lambda project: percent(parameters.get((project, "price_pass_through_f2")), 0)
        self.text("F1 и F2 сжимают маржу из-за слабого переноса цены. У P3 на F1 "
                  f"приходится {var('P3',f1)} переменных расходов, перенос F2 составляет {pt('P3')}. "
                  f"У P2 перенос F2 составляет {pt('P2')} при доле F2 в переменных расходах {var('P2',f2)}, "
                  f"у P1 — {pt('P1')} при доле {var('P1',f2)}. Рост F5 повышает OPEX. Повышенный спрос "
                  "и рост амортизационного щита частично компенсируют удар. Если изменять "
                  "только CAPEX, его рост способен улучшить DSCR через амортизацию и налог "
                  "при фиксированном долге. Это локальные контрфакты, а не аддитивная "
                  "декомпозиция совместного стресса.")

    def audit_and_conclusion(self, docs):
        self.heading("1.6. Harness Log и выводы для инвестиционного комитета")
        s = self.data
        tests = s["tests"]
        self.text(f"Модульных и интеграционных тестов прошло {tests['passed']}, "
                  f"сбоев {tests['failed']}. Каждая запись Harness Log включает наблюдение, "
                  "численный эффект и повторную проверку. В журнале различаются дефекты "
                  "реализации, источников и контролируемые мутации.")
        self.table("Подтверждённые дефекты и воспроизведения",
                   ("ID / категория", "Симптом и числовой эффект", "Исправление и повторная проверка"),
                   [(f"{r['id']} / {r['kind']}", f"{r['observed']}. {r['effect']}.",
                     f"{r['fix']}. {r['retest']}.") for r in s["defects"]], (3.35,6.35,7.3),9)
        risk = {r["object"]:r for r in s["risk"]}
        spv, shareholder = risk["SPV"],risk["Акционер"]
        self.text(f"Медиана NPV SPV {number(spv['p50'])} и акционера {number(shareholder['p50'])} млн руб. "
                  f"В SPV вероятность отрицательного NPV {percent(spv['p_negative'])} "
                  f"при {self.conf} ДИ {interval(spv['probability_lo'],spv['probability_hi'],percent)}. "
                  "Решение комитета должно учитывать риск раннего денежного дефицита, "
                  "отдельные кредитные пороги и собственную стоимость фондирования. "
                  "Перераспределение к P1 улучшает финансовые критерии в допустимой модели "
                  "поэтапного тиражирования. Проверка обязательств и мощности требуется "
                  "перед переносом найденных долей на реальные проекты.")
        self.text("Шесть управленческих вопросов сведены в отдельный меморандум из шести "
                  "слайдов. Основания выводов — таблицы и интервалы настоящего отчёта. "
                  "Данные, финансовые потоки, примитивы генерации и маски условий сохранены "
                  "в scenarios.npz. Для воспроизведения из корня репозитория "
                  "используется python 6/app/main.py. Версии и SHA256 отражены в манифестах. "
                  "Проверки нативного рендера и визуального просмотра фиксируются "
                  "в office_audit.csv и visual_review.json.")
        self.heading("Допущения модели", 2)
        self.text("Один вектор факторов действует на все годы сценария. Ворота и сроки PERT "
                  "моделируются независимыми потоками. Оборотный капитал, остаточная и терминальная "
                  "стоимости, перенос убытков и доход на остаток приняты нулевыми. Отрицательный "
                  "остаток отражает кассовый дефицит. Масштабирование инвестиций пропорционально "
                  "тиражированию проектов. В MC резерв акционера вносится в t=0. Комиссия Standby "
                  "начисляется после выборки года, а проценты — на начало года. "
                  "Ограничения и расхождения источников перечислены в docs/SOURCE_ISSUES.md.")
        title = self.doc.add_heading("Приложение. Трассировка требований", 1)
        title.paragraph_format.page_break_before = True
        path = docs / "requirements_traceability.md"
        trace = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.startswith("|"):
                continue
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if len(cells) != 7 or cells[0] == "Задание" or re.fullmatch(r"[-:]+",cells[0]):
                continue
            code, check, assertion, test, artifact, section, status = cells
            trace.append((f"{code}\n{check}", f"{assertion}\n{test}",
                          f"{artifact}\n{section}", status))
        self.table("Пункты задания, проверки и ссылки на результаты",
                   ("Пункт и требование", "Код и проверка", "Результат и раздел", "Статус"),
                   trace, (4.55,4.75,5.75,1.95),9)


def generate_full_report(output: Path, summary: dict, docs: Path) -> None:
    report = FullReport(output, summary)
    report.cover()
    report.inputs()
    report.baseline()
    report.architecture()
    report.correlation()
    report.simulation()
    report.risks()
    report.optimization()
    report.reserves()
    report.stress()
    report.audit_and_conclusion(docs)
    report.doc.save(output / FILENAME)
