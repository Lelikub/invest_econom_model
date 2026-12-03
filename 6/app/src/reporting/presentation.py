"""Six-slide Russian investment committee memorandum built from audited results."""
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt


_NAVY = "19364B"
_TEAL = "127761"
_BLUE = "28729A"
_AMBER = "985115"
_RED = "A43440"
_MUTED = "526675"
_LIGHT = "EAF1F5"
_PALE = "F6F9FB"
_WHITE = "FFFFFF"
_FONT = "Arial"
_WIDTH, _HEIGHT = 13.33333, 7.5


def _n(value, decimals=1):
    return f"{value:,.{decimals}f}".replace(",", " ").replace(".", ",").replace("-", "−")


def _pct(value, decimals=1):
    return _n(100*value, decimals) + " %"


def _bounds(left, top, width, height):
    if min(left, top, width, height) < 0 or left+width > _WIDTH+.0001 or top+height > _HEIGHT+.0001:
        raise ValueError(f"Presentation object outside canvas: {(left, top, width, height)}")
    return tuple(Inches(v) for v in (left, top, width, height))


def _rect(slide, left, top, width, height, fill):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, *_bounds(left, top, width, height))
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(fill)
    shape.line.fill.background()


def _text(slide, value, left, top, width, height, size=17, *, color=_NAVY, bold=False,
          align=PP_ALIGN.LEFT):
    box = slide.shapes.add_textbox(*_bounds(left, top, width, height))
    frame = box.text_frame
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = frame.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = value
    run.font.name = _FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)
    return box


def _image(slide, path, left, top, width, height):
    """Contain a figure in its allocated rectangle, preserving its aspect ratio."""
    with Image.open(path) as figure:
        aspect = figure.width / figure.height
    img_width, img_height = min(width, height*aspect), min(height, width/aspect)
    slide.shapes.add_picture(str(path), *_bounds(left+(width-img_width)/2,
                                                top+(height-img_height)/2,
                                                img_width, img_height))


def _slide(deck, topic, title, caption, footer):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = RGBColor.from_string(_WHITE)
    _rect(slide, 0, 0, _WIDTH, .065, _TEAL)
    _text(slide, topic.upper(), .55, .25, 12.2, .28, 12, color=_TEAL, bold=True)
    _text(slide, title, .55, .62, 12.2, .52, 29, bold=True)
    _text(slide, caption, .55, 1.22, 12.2, .32, 14, color=_MUTED)
    _rect(slide, .55, 6.96, 12.23, .015, _LIGHT)
    _text(slide, footer, .55, 7.04, 12.23, .24, 11, color=_MUTED)
    return slide


def _card(slide, x, y, w, h, value, label, detail, accent=_BLUE):
    _rect(slide, x, y, w, h, _PALE)
    _rect(slide, x, y, .045, h, accent)
    _text(slide, label, x+.18, y+.10, w-.34, .27, 14, bold=True)
    _text(slide, value, x+.18, y+.40, w-.34, .47, 28, bold=True, color=accent)
    _text(slide, detail, x+.18, y+.91, w-.34, h-1.0, 12, color=_MUTED)


def _ci(confidence, lo, hi, formatter=_n):
    return f"{_pct(confidence, 0)} ДИ {_interval(lo, hi, formatter)}"


def _interval(lo, hi, formatter):
    return f"[{formatter(lo)}; {formatter(hi)}]"


def _table(slide, headers, rows, left, top, widths, height=.42, size=15):
    for y, row in enumerate((headers, *rows)):
        x = left
        shade = _NAVY if y == 0 else (_PALE if y % 2 else _WHITE)
        color = _WHITE if y == 0 else _NAVY
        for i, (value, w) in enumerate(zip(row, widths, strict=True)):
            _rect(slide, x, top+y*height, w, height, shade)
            _text(slide, value, x+.08, top+y*height+.02, w-.16, height-.04, size,
                  color=color, bold=y == 0 or i == 0,
                  align=PP_ALIGN.LEFT if i == 0 else PP_ALIGN.CENTER)
            x += w


def generate_presentation(output: Path, summary: dict) -> Path:
    """Write the PPTX deliverable and return its path."""
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(_WIDTH), Inches(_HEIGHT)
    deck.core_properties.title = "Инвестиционный меморандум · портфель P1–P4"
    deck.core_properties.subject = "ФИП · практическая работа № 6"
    charts = output / "charts"
    conf = summary["confidence"]
    n, seed = summary["n"], summary["seed"]
    sample = f"Монте-Карло · N = {_n(n, 0)} · seed {seed}"
    risk = {r["object"]: r for r in summary["risk"]}
    events = {r["event"]: r for r in summary["covenants"]}
    dscr = summary["dscr_summary"][0]
    reserve = summary["reserve_sizing"][0]
    instruments = {r["case"]: r for r in summary["reserves"]}
    fits = {(r["sample"], r["case"]): r for r in summary["portfolio_weights"]}
    stress = {r["metric"]: r for r in summary["stress"] if r["selected"]}

    slide = _slide(deck, "Инвестиционный меморандум", "Портфель сохраняет положительную медиану",
                   "Четыре проекта импортозамещения холдинга · NPV — чистая приведенная стоимость", sample)
    median_cards = (
        ("Бездолговой NPV портфеля (SPV)", "SPV", _BLUE,
         f"WACC {_pct(summary['wacc'], 0)}"),
        ("NPV акционера", "Акционер", _TEAL,
         f"Стоимость собственного капитала {_pct(summary['equity_rate'], 2)}"),
    )
    for j, (name, key, color, rate) in enumerate(median_cards):
        row = risk[key]
        _card(slide, .55+j*6.2, 1.76, 6.02, 1.51, f"{_n(row['p50'])} млн руб.", name,
              f"Медиана · {_ci(conf, row['p50_lo'], row['p50_hi'])} млн руб.\n{rate}", color)
    projects = summary["passport"]
    portfolio = (
        ("P1 · Линия ПЭЭК", "P2 · Катализаторы", "P3 · Криокомпрессоры", "P4 · Газоразделение")
    )
    for j, (name, row) in enumerate(zip(portfolio, projects, strict=True)):
        x = .55+j*3.1
        _rect(slide, x, 3.64, 2.92, 1.06, _LIGHT)
        _text(slide, name, x+.12, 3.72, 2.68, .25, 13, bold=True)
        _text(slide, f"{_n(row['budget'], 0)} млн руб.", x+.12, 4.00, 2.68, .26, 18)
        if row["loa"] < 1:
            _text(slide, f"Проход ворот {_pct(row['loa'], 2)}", x+.12, 4.31, 2.68, .22, 11, color=_MUTED)
    budget = summary["budget"]
    _text(slide, f"Базовая смета {_n(budget['capex'], 0)} млн руб. · долг {_n(budget['debt'], 0)} · "
                 f"вклад {_n(budget['equity'], 0)} · кассовый буфер {_n(budget['equity_buffer'], 0)}",
          .55, 5.04, 12.23, .42, 18, bold=True)
    _text(slide, "Решение о финансировании зависит от кассового буфера и условий обслуживания долга.",
          .55, 5.70, 12.23, .45, 17)

    slide = _slide(deck, "Распределение результата", "Финансовый риск оценивается по трём событиям",
                   "S-кривая показывает вероятность получить NPV ниже заданного уровня", sample)
    _image(slide, charts/"s_curve.png", .55, 1.78, 8.44, 4.50)
    thresholds = summary["default_threshold"], summary["lockup_threshold"]
    for j, (name, p, lo, hi, color) in enumerate((
        ("Бездолговой NPV ниже нуля", risk["SPV"]["p_negative"],
         risk["SPV"]["probability_lo"], risk["SPV"]["probability_hi"], _NAVY),
        (f"Дефолт по DSCR < {_n(thresholds[0], 2)}", events["Дефолт"]["probability"],
         events["Дефолт"]["lo"], events["Дефолт"]["hi"], _RED),
        ("Кассовый разрыв хотя бы раз", events["Кассовый разрыв"]["probability"],
         events["Кассовый разрыв"]["lo"], events["Кассовый разрыв"]["hi"], _AMBER),
    )):
        _card(slide, 9.16, 1.76+j*1.50, 3.62, 1.36, _pct(p, 2), name,
              _ci(conf, lo, hi, lambda v: _pct(v, 2)), color)
    _text(slide, "Сценарии могут одновременно удовлетворять нескольким критериям риска.",
          .58, 6.44, 12.1, .32, 14, color=_MUTED)

    slide = _slide(deck, "Обслуживание долга", "Первый год погашения требует особого контроля",
                   f"Коэффициент покрытия обслуживания долга (DSCR) в годах "
                   f"{summary['start_repayment']}–{summary['end_repayment']}", sample)
    _image(slide, charts/"cash_dscr.png", .55, 1.80, 8.4, 4.0)
    lockup = events["Lock-up"]
    _card(slide, 9.13, 1.84, 3.65, 1.52, f"{_n(dscr['p10'], 2)}×", "P10 минимального DSCR",
          _ci(conf, dscr["p10_lo"], dscr["p10_hi"], lambda v: _n(v, 2)), _RED)
    _card(slide, 9.13, 3.52, 3.65, 1.52, _pct(lockup["probability"], 2),
          f"Блокировка при DSCR < {_n(thresholds[1], 2)}",
          _ci(conf, lockup["lo"], lockup["hi"], _pct), _AMBER)
    defaults = [r for r in summary["first_breach_year"] if r["event"] == "Дефолт" and isinstance(r["t"], int)]
    first = max(defaults, key=lambda row: row["count"])
    _text(slide, f"Год {first['t']} · {_n(first['count'], 0)} первых дефолтов из "
                 f"{_n(events['Дефолт']['count'], 0)}. Согласовать контроль ликвидности до начала выплат.",
          .58, 6.0, 12.18, .52, 16, bold=True)

    slide = _slide(deck, "Резерв и ликвидность", "Резерв выбирается вместе с условиями долга",
                   "P90 совокупного CAPEX посчитан при прохождении всех ворот",
                   f"{sample} · Условная выборка для сметы N = {_n(reserve['sizing_n'], 0)}")
    sizing = (
        ("P90 совокупного CAPEX", reserve["quantile_capex"], _NAVY),
        ("Базовая смета", reserve["budget"], _NAVY), ("Резерв P90 − база", reserve["reserve"], _TEAL),
    )
    for j, (name, value, color) in enumerate(sizing):
        detail = (_ci(conf, reserve["reserve_lo"], reserve["reserve_hi"])+" млн руб."
                  if j == 2 else "млн руб.")
        _card(slide, .55+j*4.13, 1.71, 3.97, 1.38, _n(value), name, detail, color)
    cases = [instruments[k] for k in ("base", "contingency", "standby")]
    _table(slide, ("Показатель", "Без резерва", "Contingency", "Standby Facility"),
           [
               ("Кассовый разрыв", *(_pct(r["p_cash_gap"], 2) for r in cases)),
               ("Дефолт по DSCR", *(_pct(r["p_default"], 2) for r in cases)),
               ("P10 минимального DSCR", *(_n(r["p10_dscr"], 2) for r in cases)),
               ("Средний NPV акционера, млн руб.", *(_n(r["equity_npv"]) for r in cases)),
               ("PV инструмента, млн руб.", *(_n(r["pv_cost"]) for r in cases)),
           ], .55, 3.29, (4.72, 2.50, 2.50, 2.50), height=.43, size=14)
    _text(slide, "PV Contingency предполагает отвлечение всей суммы до конца горизонта. PV Standby учитывает проценты, комиссию и налоговый щит.",
          .55, 5.95, 12.23, .34, 12, color=_MUTED)
    _text(slide, "При приоритете ликвидности выбрать Contingency. Для Standby сначала пересмотреть условия долга.",
          .55, 6.40, 12.23, .35, 14, bold=True)

    slide = _slide(deck, "Распределение сметы", "Обе цели увеличивают долю P1",
                   f"Фиксированный бюджет {_n(budget['capex'], 0)} млн руб. · Пропорциональное масштабирование проектов",
                   f"{sample} · Независимая выборка N = {_n(n, 0)}, seed {summary['validation_seed']}")
    _image(slide, charts/"portfolio_cloud.png", .55, 1.82, 7.30, 4.22)
    model_cases = ("base", "sharpe", "rorac")
    _table(slide, ("Доля", "База", "Sharpe", "RORAC"),
           [(project, *(_pct(fits["training", case][project], 2) for case in model_cases))
            for project in summary["project_ids"]],
           8.01, 1.86, (1.05, 1.24, 1.24, 1.24), height=.40, size=13)
    validation_sharpe, validation_rorac = (fits["validation", k] for k in model_cases[1:])
    _text(slide, "Прирост к базе на независимой выборке", 8.01, 4.05, 4.78, .35, 14, bold=True)
    for j, (label, key, row) in enumerate((
        ("Sharpe", "sharpe", validation_sharpe), ("RORAC", "rorac", validation_rorac),
    )):
        fmt = lambda value: _n(value, 3)
        _text(slide, f"Δ{label} {fmt(row[f'delta_{key}'])} · "
              f"{_ci(conf, row[f'delta_{key}_lo'], row[f'delta_{key}_hi'], fmt)}",
              8.01, 4.49+j*.36, 4.78, .32, 12, color=_TEAL)
    _text(slide, "Перед переносом бюджета проверить тиражируемость P1, стратегическую роль P2 и ковенанты новой структуры.",
          .55, 6.32, 12.23, .46, 15, bold=True)

    slide = _slide(deck, "Граница дефолта", "Совместный рост затрат выводит SPV на границу дефолта",
                   "Все ворота пройдены, сроки пуска базовые",
                   f"Детерминированный стресс · seed поиска {seed}")
    _image(slide, charts/"stress.png", .55, 1.83, 7.32, 4.08)
    maha = stress.get("mahalanobis")
    diag = stress.get("diagonal")
    if maha and diag:
        std = {r["driver"].split("_")[0]: r["sample_std"] for r in summary["calibration"]}

        def percent_change(row, key):
            change = row[f"sigma_{key}"] * std[key]
            return _pct(change/(row[f"factor_{key}"]-change))

        _text(slide, f"DSCR {_n(maha['minimum_dscr'], 2)}× в году {maha['year']}", 8.03, 1.86,
              4.72, .49, 23, color=_RED, bold=True)
        _text(slide, f"Металлы ↑ {percent_change(maha, 'F1')}, мономеры ↑ {percent_change(maha, 'F2')}, "
                     f"энергия ↑ {percent_change(maha, 'F5')}.", 8.03, 2.53, 4.72, .60, 16)
        _text(slide, f"Спрос ↑ {percent_change(maha, 'F4')}, стоимость EPC ↑ {percent_change(maha, 'F3')}.",
              8.03, 3.26, 4.72, .53, 16)
        _text(slide, f"Норма Махаланобиса {_n(maha['norm_mahalanobis'], 2)}. Диагональная норма "
                     f"{_n(diag['norm_diagonal'], 2)} соответствует сценарию с падением спроса.",
              8.03, 3.98, 4.72, .71, 14, color=_MUTED)
        _text(slide, "Проверить одновременный рост цен на сырьё и энергию в кредитном сценарии. "
                     "Согласовать формулы переноса затрат в контрактные цены.",
              .55, 6.12, 12.23, .62, 15, bold=True)
    else:
        _text(slide, "Проверка двух стрессовых точек требует завершения.", 8.03, 2.10, 4.72, .85,
              17, color=_AMBER, bold=True)
    path = output / "Меморандум_Инвесткомитет_6.pptx"
    deck.save(path)
    return path
