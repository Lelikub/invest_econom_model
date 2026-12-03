"""Rebuild and audit report figures using persisted simulation data and tables."""
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.container import BarContainer
from matplotlib.ticker import PercentFormatter, StrMethodFormatter
import numpy as np
from PIL import Image

from ..repositories import sha


_NAVY = "#19364b"
_BLUE = "#28729a"
_TEAL = "#24856d"
_AMBER = "#be712a"
_RED = "#b5494e"
_GRAY = "#aec4d0"
_MONEY = "млн руб."


def _read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError(f"Empty chart source {path.name}")
    return rows


def _numbers(rows, key):
    values = np.array([float(r[key]) for r in rows])
    if not len(values) or not np.isfinite(values).all():
        raise ValueError(f"Missing or non-finite chart data in {key}")
    return values


def _style(ax, title, xlabel, ylabel):
    ax.set(title=title, xlabel=xlabel, ylabel=ylabel)
    ax.title.set_ha("left")
    ax.title.set_x(0)
    ax.title.set_fontweight("bold")
    ax.set_axisbelow(True)
    ax.grid(axis="y", alpha=.20)
    ax.spines[["top", "right"]].set_visible(False)


def _currency(axis):
    axis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))


def _axes_snapshot(fig):
    result = []
    for ax in fig.axes:
        xl, yl = ax.get_xlim(), ax.get_ylim()
        if not (ax.get_xlabel() and ax.get_ylabel() and np.isfinite((*xl, *yl)).all()):
            raise RuntimeError("Figure lacks finite, labeled axes")
        x0, x1 = sorted(xl)
        y0, y1 = sorted(yl)
        tolerance = 1e-8 * max(1, abs(x0), abs(x1), abs(y0), abs(y1))

        def verify(x, y):
            x, y = np.asarray(x), np.asarray(y)
            if not (np.isfinite(x).all() and np.isfinite(y).all()
                    and np.all((x >= x0-tolerance) & (x <= x1+tolerance))
                    and np.all((y >= y0-tolerance) & (y <= y1+tolerance))):
                raise RuntimeError(f"Non-finite or clipped data in {ax.get_title()}")

        for line in ax.lines:
            if line.get_transform() == ax.transData:
                verify(line.get_xdata(orig=False), line.get_ydata(orig=False))
        for collection in ax.collections:
            # A scatter's point coordinates are in the offset transform, whereas
            # bands and error bars are paths or line segments in the transform.
            if collection.get_offset_transform() == ax.transData:
                offsets = np.asarray(collection.get_offsets())
                verify(offsets[:, 0], offsets[:, 1])
            if collection.get_transform() == ax.transData:
                for path in collection.get_paths():
                    verify(path.vertices[:, 0], path.vertices[:, 1])
        for container in ax.containers:
            if isinstance(container, BarContainer):
                for bar in container:
                    x, y, w, h = bar.get_bbox().bounds
                    verify([x, x+w], [y, y+h])
        result.append(dict(x=ax.get_xlabel(), x_min=float(x0), x_max=float(x1),
                           y=ax.get_ylabel(), y_min=float(y0), y_max=float(y1)))
    return result


class _Figures:
    def __init__(self, output, summary):
        self.output = output
        self.summary = summary
        self.archive = output / "scenarios.npz"
        self.catalog = []
        self.digests = {}
        self.folder = output / "charts"
        self.folder.mkdir(exist_ok=True)

    def table(self, name):
        return self.output / "tables" / f"{name}.csv"

    def save(self, fig, name, sources, units, mask, controls, finding, *, n=None):
        try:
            fig.canvas.draw()
            axes = _axes_snapshot(fig)
            box = fig.get_tightbbox(fig.canvas.get_renderer())
            if not (box.x0 >= 0 and box.y0 >= 0
                    and box.x1 <= fig.get_figwidth() and box.y1 <= fig.get_figheight()):
                raise RuntimeError(f"Labels outside figure boundary: {name}")
            path = self.folder / f"{name}.png"
            fig.savefig(path, facecolor="white", dpi=155, metadata={"Software": "Matplotlib"})
        finally:
            plt.close(fig)
        with Image.open(path) as image:
            width, height = image.size
            image.verify()
        source_hashes = []
        for source in sources:
            if source not in self.digests:
                self.digests[source] = sha(source)
            source_hashes.append(self.digests[source])
        self.catalog.append(dict(
            id=name, chart=path.name, file=path.relative_to(self.output).as_posix(),
            source=" | ".join(p.relative_to(self.output).as_posix() for p in sources),
            source_sha256=" | ".join(source_hashes), sha256=sha(path), units=units,
            n=self.summary["n"] if n is None else n, seed=self.summary["seed"], mask=mask,
            controls=json.dumps(controls, ensure_ascii=False, allow_nan=False),
            finding=finding, axes=json.dumps(axes, ensure_ascii=False, allow_nan=False),
            width_px=width, height_px=height, automatic="PASS", visual="NOT_EXECUTED"))


def _portfolio_distribution(service, arrays):
    x = arrays["portfolio_npv"]
    project_values, operated = arrays["project_npv"], arrays["operating"]
    ids = service.summary["project_ids"]
    if (x.ndim != 1 or len(x) != service.summary["n"] or not np.isfinite(x).all()
            or project_values.shape != operated.shape or project_values.shape != (len(x), len(ids))
            or not np.isfinite(project_values).all() or not np.isin(operated, [0, 1]).all()
            or arrays["scenario_id"].shape != x.shape or np.any(np.diff(arrays["scenario_id"]) <= 0)):
        raise ValueError("Invalid scenario data for the NPV distribution")
    sources = service.archive, service.table("risk")
    row = next(r for r in _read(sources[1]) if r["object"] == "SPV")
    q = np.quantile(x, [.1, .5, .9])
    probability = float(np.mean(x < 0))
    np.testing.assert_allclose(q, [float(row[k]) for k in ("p10", "p50", "p90")],
                               atol=1e-8, rtol=0)
    np.testing.assert_allclose(probability, float(row["p_negative"]), atol=1e-10, rtol=0)

    fig, ax = plt.subplots(figsize=(8, 4), layout="constrained")
    edges = np.histogram_bin_edges(x, bins="fd")
    heights, _ = np.histogram(x, bins=edges, density=True)
    area = float(heights @ np.diff(edges))
    np.testing.assert_allclose(area, 1, atol=1e-12, rtol=0)
    ax.bar(edges[:-1], heights, width=np.diff(edges), align="edge",
           color=_BLUE, edgecolor="#e8f1f5", linewidth=.45)
    for number, label, color, line in zip([0, *q], ("Ноль", "P10", "P50", "P90"),
                                          (_RED, _AMBER, _TEAL, _NAVY), ("--", ":", "-", "-.")):
        ax.axvline(number, color=color, linestyle=line, lw=1.6,
                   label=f"{label} · {number:,.0f}")
    ax.legend(ncols=4, loc="upper center", bbox_to_anchor=(.5, 1.01))
    ax.set_ylim(0, heights.max()*1.23)
    if not ax.get_xlim()[0] <= min(0, q[0]) <= max(0, q[2]) <= ax.get_xlim()[1]:
        raise ArithmeticError("NPV thresholds fall outside the histogram axes")
    ax.ticklabel_format(axis="y", style="scientific", scilimits=(-3, 3))
    _style(ax, "Распределение NPV портфеля", "NPV, млн руб.", "Плотность, 1/млн руб.")
    _currency(ax.xaxis)
    checks = dict(p10=float(q[0]), p50=float(q[1]), p90=float(q[2]), p_negative=probability,
                  density_area=area, fd_bins=len(heights), min_npv=float(x.min()), max_npv=float(x.max()))
    service.save(fig, "npv_histogram", sources, _MONEY+" | 1/млн руб.", "Все сценарии", checks,
                 f"Медиана {q[1]:.1f} млн руб., NPV ниже нуля в {probability:.2%} сценариев")

    fig, ax = plt.subplots(figsize=(8, 4.1), layout="constrained")
    pass_mask = (operated == 1).all(axis=1)

    def curve(values, label, color, linestyle, width):
        ordered, counts = np.unique(values, return_counts=True)
        if len(ordered):
            y = np.cumsum(counts)/len(values)
            assert np.all(np.diff(y) >= 0) and y[0] > 0 and y[-1] == 1
            # Include the left-hand value zero immediately before the first jump.
            ax.step(np.r_[ordered[0], ordered], np.r_[0, y], where="post",
                    label=f"{label} · {len(values):,}", color=color, linestyle=linestyle, lw=width)

    curve(x, "Все сценарии", _BLUE, "-", 2.4)
    curve(x[pass_mask], "Все ворота пройдены", _TEAL, "--", 1.6)
    curve(x[~pass_mask], "Есть отказ на воротах", _AMBER, ":", 1.9)
    ax.axvspan(min(x.min(), 0), 0, color=_RED, alpha=.08)
    ax.axvline(0, color=_RED, lw=1, linestyle="--")
    ax.scatter([0], [probability], color=_RED, marker="D", s=32, zorder=5)
    ax.annotate(f"P(NPV < 0) = {probability:.2%}", (0, probability),
                xytext=(12, -16), textcoords="offset points", color=_RED, fontweight="bold")
    ax.set_ylim(-.015, 1.025)
    ax.legend(loc="upper left")
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    _currency(ax.xaxis)
    _style(ax, "S-кривая портфеля по сценариям ворот", "NPV, млн руб.", "Доля сценариев ≤ NPV")
    atoms = {}
    for j, project in enumerate(ids):
        failed = project_values[operated[:, j] == 0, j]
        if len(failed):
            unique, count = np.unique(failed, return_counts=True)
            i = np.argmax(count)
            if count[i] > 1:
                atoms[project] = dict(npv=float(unique[i]), count=int(count[i]),
                                      sample_mass=float(count[i]/len(x)))
    repeats = len(x) - len(np.unique(x))
    ax.text(.98, .04, f"Точные повторы NPV SPV · {repeats}", transform=ax.transAxes,
            fontsize=8.5, color=_NAVY, ha="right")
    service.save(fig, "s_curve", sources, _MONEY+" | %", "Все / все ворота пройдены / есть отказ",
                 dict(p_negative=probability, n_all_gates=int(pass_mask.sum()),
                      n_any_failure=int((~pass_mask).sum()), portfolio_exact_repeats=repeats,
                      largest_failed_atom_by_project=atoms),
                 f"Точных повторов NPV SPV {repeats}. Наибольшая масса при отказе " +
                 ", ".join(f"{p} {a['sample_mass']:.1%}" for p, a in atoms.items()))


def _portfolio_cloud(service):
    sources = service.table("portfolio_cloud"), service.table("portfolio_weights")
    cloud = _read(sources[0])
    fits = [r for r in _read(sources[1]) if r["sample"] == "training"
            and r["case"] in {"base", "sharpe", "rorac"}]
    ids = service.summary["project_ids"]
    weights = np.column_stack([_numbers(cloud+fits, p) for p in ids])
    np.testing.assert_allclose(weights.sum(axis=1), 1, atol=1e-9, rtol=0)
    if weights.min() < 0 or len(fits) != 3:
        raise ValueError("Portfolio figure has invalid weights or missing fits")
    x, y = _numbers(cloud, "std"), _numbers(cloud, "mean")
    if np.any(x < 0):
        raise ValueError("Portfolio risk cannot be negative")
    fig, ax = plt.subplots(figsize=(8, 4.3), layout="constrained")
    ax.scatter(x, y, c=_BLUE, alpha=.27, s=12, linewidths=0, label=f"Случайные доли · {len(cloud)}")
    label = {"base": ("Базовая смета", "s", _NAVY), "sharpe": ("Максимум Sharpe", "^", _TEAL),
             "rorac": ("Максимум RORAC", "D", _AMBER)}
    for r in fits:
        name, mark, color = label[r["case"]]
        ax.scatter(float(r["std"]), float(r["mean"]), label=name, color=color, marker=mark,
                   edgecolor="white", linewidth=.8, s=105, zorder=4)
    ax.legend(loc="lower right")
    _style(ax, "Риск и доходность портфеля при перераспределении сметы",
           "Стандартное отклонение NPV, млн руб.", "Средний NPV, млн руб.")
    _currency(ax.xaxis)
    _currency(ax.yaxis)
    by_case = {r["case"]: r for r in fits}
    fit_disclosures = (
        f"Sharpe {float(by_case['base']['sharpe']):.3f} → {float(by_case['sharpe']['sharpe']):.3f}; "
        f"RORAC {float(by_case['base']['rorac']):.3f} → {float(by_case['rorac']['rorac']):.3f}"
        if all(r.get("sharpe") and r.get("rorac") for r in fits) else
        "При нулевом знаменателе отношение не определено")
    service.save(fig, "portfolio_cloud", sources, _MONEY, "Обучающая выборка и случайные доли",
                 dict(cloud_size=len(cloud), points={r["case"]: {k: float(r[k]) for k in ("mean", "std")}
                                                    for r in fits}),
                 fit_disclosures)


def _cash_dscr(service, arrays):
    cash, dscr = arrays["cash"], arrays["dscr"]
    n = service.summary["n"]
    if not (cash.ndim == 2 and cash.shape == dscr.shape and len(cash) == n
            and np.isfinite(cash).all() and not np.isinf(dscr).any()):
        raise ValueError("Invalid annual cash or DSCR series")
    years = np.arange(cash.shape[1])
    defined = np.isfinite(dscr).any(axis=0)
    cash_q = np.quantile(cash, [.1, .5, .9], axis=0)
    debt_q = np.nanquantile(dscr[:, defined], [.1, .5, .9], axis=0)
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 4), layout="constrained")
    cash_ax, debt_ax = axes
    for ax, time, q, color in ((cash_ax, years, cash_q, _BLUE),
                                (debt_ax, years[defined], debt_q, _TEAL)):
        if len(time):
            if np.any(np.diff(q, axis=0) < 0):
                raise ArithmeticError("Annual quantiles are out of order")
            ax.fill_between(time, q[0], q[2], color=color, alpha=.19, label="Интервал P10–P90")
            ax.plot(time, q[1], color=color, marker="o", markersize=4, lw=1.8, label="P50")
        ax.set_xlim(years[0]-.2, years[-1]+.2)
        ax.set_xticks(years)
    cash_ax.axhline(0, color=_RED, linestyle="--", lw=1, label="Нулевой остаток")
    lockup, default = service.summary["lockup_threshold"], service.summary["default_threshold"]
    debt_ax.axhline(lockup, color=_AMBER, linestyle=":", lw=1.35, label=f"Lock-up · {lockup:.2f}")
    debt_ax.axhline(default, color=_RED, linestyle="--", lw=1.1, label=f"Дефолт · {default:.2f}")
    _style(cash_ax, "Денежный остаток", "Год t", "Остаток, млн руб.")
    _style(debt_ax, "Покрытие обслуживания долга", "Год t", "DSCR, раз")
    cash_ax.legend(loc="upper right")
    debt_ax.legend(loc="upper right", ncols=2, fontsize=8)
    _currency(cash_ax.yaxis)
    cash_ax.margins(y=.18)
    debt_ax.margins(y=.19)
    source = service.table("covenants")
    by_name = {r["event"]: float(r["probability"]) for r in _read(source)}
    p_gap = float(np.mean((cash < 0).any(axis=1)))
    np.testing.assert_allclose(p_gap, by_name["Кассовый разрыв"], atol=1e-10, rtol=0)
    service.save(fig, "cash_dscr", (service.archive, source), _MONEY+" | раз",
                 "Все сценарии, DSCR только при обслуживании долга",
                 dict(cash_quantiles=cash_q.tolist(), dscr_quantiles=debt_q.tolist(),
                      dscr_years=years[defined].tolist(), p_gap=p_gap, lockup=lockup, default=default),
                 f"Вероятность отрицательного остатка {p_gap:.2%}, "
                 f"частота дефолта по DSCR {by_name['Дефолт']:.2%}")


def _correlations(service, arrays):
    expert = arrays["correlation_expert"]
    target = arrays["correlation_target"]
    latent = arrays["correlation_latent"]
    expected = arrays["correlation_expected"]
    empirical = arrays["correlation_empirical"]
    for x in (expert, target, latent, expected, empirical):
        if x.ndim != 2 or x.shape != expert.shape or x.shape[0] != x.shape[1] or not np.isfinite(x).all():
            raise ValueError("Incompatible correlation matrices")
        np.testing.assert_allclose(x, x.T, rtol=0, atol=1e-9)
        np.testing.assert_allclose(np.diag(x), 1, rtol=0, atol=1e-9)
        if np.max(abs(x)) > 1+1e-9:
            raise ValueError("Correlation out of range")
    correction = target - expert
    max_change = float(np.max(np.abs(correction)))
    labels = [f"F{i+1}" for i in range(len(expert))]
    fig, axes = plt.subplots(2, 3, figsize=(9.5, 6), layout="constrained")
    for ax, title, matrix, lim in zip(axes.flat,
            ("Экспертная Pearson", "Целевая Pearson после Хайема", "Правка Хайема",
             "Латентная для копулы", "Ожидаемая Pearson", "Наблюдаемая Pearson"),
            (expert, target, correction, latent, expected, empirical),
            (1, 1, max_change or 1, 1, 1, 1)):
        ax.imshow(matrix, vmin=-lim, vmax=lim, cmap="RdBu", interpolation="nearest")
        ax.set_xticks(range(len(labels)), labels)
        ax.set_yticks(range(len(labels)), labels)
        ax.set(title=title, xlabel="Фактор", ylabel="Фактор")
        ax.title.set_fontweight("bold")
        for i, j in np.ndindex(matrix.shape):
            v = matrix[i, j]
            ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=8,
                    color="white" if abs(v) > .67*lim else _NAVY)
    sample_error = float(np.max(np.abs(empirical - expected)))
    systematic = float(np.max(np.abs(expected - target)))
    service.save(fig, "correlations", (service.archive,), "Коэффициенты",
                 "Все сценарии для наблюдаемой матрицы",
                 dict(max_correction=max_change, max_sampling_error=sample_error,
                      max_systematic_difference=systematic),
                 f"Максимальная разница ожидаемой и наблюдаемой Pearson {sample_error:.4f}")


def _waterfall(service, arrays):
    source = service.table("bridge")
    rows = [r for r in _read(source) if r["object"] == "SPV"]
    if len(rows) != 4:
        raise ValueError("The bridge must contain four SPV effects")
    base = float(rows[0]["base"])
    delta = _numbers(rows, "mean")
    level = _numbers(rows, "level")
    np.testing.assert_allclose(base + np.cumsum(delta), level, rtol=0, atol=1e-8)
    np.testing.assert_allclose(np.mean(arrays["portfolio_npv"]), level[-1], rtol=0, atol=1e-8)
    heights = np.r_[base, delta, level[-1]]
    bottoms = np.r_[0, base, level[:-1], 0]
    tops = heights + bottoms
    colors = [_BLUE, *np.where(delta >= 0, _TEAL, _RED), _BLUE]
    fig, ax = plt.subplots(figsize=(8.8, 4), layout="constrained")
    ax.bar(np.arange(len(heights)), heights, bottom=bottoms, width=.65, color=colors)
    for i, (height, a, b) in enumerate(zip(heights, bottoms, tops)):
        label = f"{height:+,.1f}" if 1 <= i <= len(delta) else f"{height:,.1f}"
        ax.annotate(label, (i, max(a, b)), xytext=(0, 4), textcoords="offset points", ha="center",
                    fontsize=9, color=_NAVY)
        if i+1 < len(heights):
            ax.plot([i+.325, i+.675], [b, b], color=_GRAY, lw=1.25)
    ax.set_xticks(range(len(heights)),
                  ("Базовый\nNPV", "Stage-Gate", "Сдвиг\nвходов", "Нелинейность", "Консолидация",
                   "Средний\nNPV MC"))
    lower = float(min(0, *bottoms, *tops))
    upper = float(max(0, *bottoms, *tops))
    scale = max(upper-lower, 1.)
    ax.set_ylim(lower-(.06*scale if lower < 0 else 0), upper+.14*scale)
    ax.axhline(0, color=_NAVY, lw=.8)
    _style(ax, "Переход от базового NPV к среднему по сценариям", "Этап разложения",
           "NPV SPV, млн руб.")
    _currency(ax.yaxis)
    service.save(fig, "waterfall", (source, service.archive), _MONEY, "Все сценарии, общие ворота",
                 dict(base=base, effects=dict(zip([r["effect"] for r in rows], map(float, delta))),
                      simulated_mean=float(level[-1])),
                 f"Переход от {base:,.1f} к {level[-1]:,.1f} млн руб.")


def _reserves(service):
    source = service.table("reserves")
    order = ("base", "contingency", "standby")
    cases = {r["case"]: r for r in _read(source)}
    rows = [cases[k] for k in order if cases[k].get("status") != "BLOCKED"]
    if len(rows) < len(order):
        return
    x = np.arange(len(order))
    labels = ("Без резерва", "Contingency", "Standby")
    gap, default, cost = (_numbers(rows, k) for k in ("p_cash_gap", "p_default", "pv_cost"))
    if np.any((gap < 0) | (gap > 1) | (default < 0) | (default > 1)):
        raise ValueError("Invalid reserve-case probabilities")
    fig, (a, b) = plt.subplots(1, 2, figsize=(9.6, 4.1), layout="constrained")
    a.bar(x-.16, gap, .30, label="Кассовый разрыв", color=_BLUE)
    a.bar(x+.16, default, .30, label="Дефолт по DSCR", color=_AMBER)
    b.bar(x, cost, .48, color=[_GRAY, _TEAL, _AMBER])
    for i, (g, d, pv) in enumerate(zip(gap, default, cost)):
        for xpos, v in ((i-.16, g), (i+.16, d)):
            a.annotate(f"{v:.1%}", (xpos, v), xytext=(0, 4), textcoords="offset points",
                       ha="center", fontsize=8)
        b.annotate(f"{pv:,.1f}", (i, pv), xytext=(0, 4), textcoords="offset points",
                   ha="center", fontsize=9)
    a.legend(loc="upper center", ncols=2, fontsize=8)
    a.set_ylim(0, max(.05, gap.max(), default.max())*1.35)
    a.yaxis.set_major_formatter(PercentFormatter(1))
    b.margins(y=.19)
    b.axhline(0, color=_NAVY, lw=.8)
    for ax in (a, b):
        ax.set_xticks(x, labels)
    _style(a, "Кассовый разрыв и дефолт", "Инструмент", "Доля сценариев")
    _style(b, "Приведенная стоимость инструмента", "Инструмент", "PV, млн руб.")
    _currency(b.yaxis)
    service.save(fig, "reserves", (source,), "% | млн руб.", "Одинаковые сценарии во всех вариантах",
                 dict(p_cash_gap=gap.tolist(), p_default=default.tolist(), pv_cost=cost.tolist()),
                 f"Вероятность кассового разрыва {gap[0]:.1%} без резерва, "
                 f"{gap[1]:.1%} при Contingency и {gap[2]:.1%} при Standby")


def _stress(service):
    source = service.table("stress")
    candidates = [r for r in _read(source) if r["selected"].lower() == "true"]
    keys = [k for k in candidates[0] if k.startswith("sigma_F")] if candidates else []
    fig, ax = plt.subplots(figsize=(8.1, 4.1), layout="constrained")
    controls = {}
    for row in candidates:
        values = _numbers([{"v": row[k]} for k in keys], "v")
        metric = row["metric"]
        diagonal = metric == "diagonal"
        label = "Диагональная норма" if diagonal else "Норма Махаланобиса"
        dscr = float(row["minimum_dscr"])
        if dscr > service.summary["default_threshold"] + 1e-8:
            raise ValueError("Reported stress point is above the default threshold")
        ax.bar(np.arange(len(keys))+(.17 if diagonal else -.17), values, .32,
               label=label, color=_AMBER if diagonal else _BLUE)
        controls[metric] = dict(standardized_changes=values.tolist(), dscr=dscr, year=int(row["year"]))
    ax.axhline(0, color=_NAVY, lw=.8)
    ax.set_xticks(range(len(keys)), [k.removeprefix("sigma_") for k in keys])
    finding = f"Подтверждено стресс-точек · {len(candidates)}"
    if candidates:
        ax.legend(loc="best")
    else:
        finding = "Подтвержденная стресс-точка не найдена"
        ax.text(.5, .5, finding, ha="center", va="center", transform=ax.transAxes)
    _style(ax, "Комбинированное отклонение у границы дефолта", "Фактор",
           "Отклонение от базы, σ")
    service.save(fig, "stress", (source,), "σ | DSCR, раз", "Базовый PERT, все ворота пройдены",
                 controls, finding, n=0)


def generate_charts(output: Path, summary: dict) -> list[dict]:
    """Generate the figures and return the metadata for chart_catalog.csv."""
    with plt.rc_context({"font.family": "DejaVu Sans", "font.size": 9.5,
                         "axes.labelcolor": _NAVY, "axes.titlecolor": _NAVY,
                         "xtick.color": _NAVY, "ytick.color": _NAVY,
                         "legend.frameon": True, "legend.framealpha": .88,
                         "legend.edgecolor": "white"}):
        service = _Figures(output, summary)
        with np.load(service.archive, allow_pickle=False) as arrays:
            _portfolio_distribution(service, arrays)
            _portfolio_cloud(service)
            _cash_dscr(service, arrays)
            _correlations(service, arrays)
            _waterfall(service, arrays)
            _reserves(service)
            _stress(service)
        return service.catalog
