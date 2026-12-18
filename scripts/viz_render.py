#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Publication-grade rendering engine for the sci-data-viz skill.

All figures are drawn with matplotlib's object-oriented Agg backend.  Seaborn
is intentionally not required: explicit matplotlib calls make the mapping from
data to marks, colours, error bars and text auditable.
"""
from __future__ import annotations

import math
import logging
import os
import re
import warnings
from pathlib import Path
from typing import Any, Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import colors as mcolors
from matplotlib import font_manager
from matplotlib import ticker
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import numpy as np
import pandas as pd
from scipy import stats as sps

from viz_data import (
    FIGURE_EXTS, RANDOM_SEED, fmt_num, fmt_p, label_hints_for_columns, norm, safe_float, now_utc,
)
from viz_stats import (
    ERROR_DEFINITIONS, chi_square, correlation, correlation_matrix, describe, error_bars,
    finite, ols_fit, regression_band, test_groups,
)

# Keep stderr clean: harmless font-weight fallback notices are logged by matplotlib's
# font manager; real missing-glyph problems are captured separately as Python warnings below.
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)

# Okabe & Ito (1996) colour-universal-design palette.  Every series also gets a
# distinct marker/hatch so that hue is never the only channel.
# Seven chromatic colours; black is reserved for text, axes and edges.
OKABE_ITO = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#F0E442"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*", "<", ">", "h", "p"]
LINESTYLES = ["-", "--", "-.", ":", (0, (3, 1, 1, 1)), (0, (5, 1))]
HATCHES = ["", "//", "..", r"\\", "xx", "++", "oo", "**"]
CMAP_DIVERGING = mcolors.LinearSegmentedColormap.from_list("cvd_blue_gray_vermilion", ["#0072B2", "#EAF3F8", "#F7F7F7", "#FBEAE4", "#D55E00"])
CMAP_SEQUENTIAL = "viridis"

DEFAULT_STYLE: dict[str, Any] = {
    "width_in": 6.6,
    "height_in": 4.3,
    "dpi": 300,
    "formats": ["png", "pdf", "svg"],
    "base_font_pt": 9.0,
    "title_font_pt": 10.5,
    "label_font_pt": 9.5,
    "tick_font_pt": 8.0,
    "annotation_font_pt": 7.8,
    "caption_font_pt": 8.0,
    "line_width": 1.6,
    "axis_line_width": 0.8,
    "grid": "y",
    "grid_alpha": 0.28,
    "seed": RANDOM_SEED,
    "error": "sd",
    "alpha": 0.72,
    "font_candidates": ["DejaVu Sans", "Noto Sans", "Liberation Sans", "Arial", "Helvetica"],
    "cjk_font_candidates": ["Noto Sans CJK SC", "Noto Sans CJK JP", "Noto Sans SC", "Source Han Sans SC", "Source Han Sans CN", "WenQuanYi Zen Hei", "WenQuanYi Micro Hei", "Microsoft YaHei", "SimHei", "PingFang SC", "Heiti SC", "Arial Unicode MS"],
    "palette": "okabe-ito",
}
SUPPORTED_CHARTS = ["histogram", "density", "box", "box_strip", "boxplot", "violin", "bar", "bar_error", "barh", "line", "scatter", "regression", "heatmap_corr", "ecdf"]
CHART_ALIASES = {
    "hist": "histogram", "density_plot": "density", "kde": "density", "boxen": "box_strip",
    "bar_chart": "bar", "grouped_bar": "bar", "stacked_bar_error": "bar", "bars": "bar_error",
    "line_chart": "line", "time_series": "line", "reg": "regression", "linreg": "regression",
    "scatter_regression": "regression", "heatmap": "heatmap_corr", "corr": "heatmap_corr",
    "correlation": "heatmap_corr", "corr_heatmap": "heatmap_corr", "horizontal_bar": "barh", "cdf": "ecdf",
}


class FigureError(ValueError):
    pass


def _contains_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" or "\u3040" <= ch <= "\u30ff" or "\uac00" <= ch <= "\ud7af" for ch in text)


def _installed_font_names() -> set[str]:
    return {f.name for f in font_manager.fontManager.ttflist}


def configure_style(style: dict[str, Any], texts: Sequence[str] = ()) -> dict[str, Any]:
    """Set matplotlib rcParams from a style dict and report font resolution."""
    installed = _installed_font_names()
    info: dict[str, Any] = {"warnings": []}
    cjk_needed = any(_contains_cjk(str(t or "")) for t in texts)
    generic = [f for f in style.get("font_candidates", DEFAULT_STYLE["font_candidates"]) if f in installed]
    cjk = [f for f in style.get("cjk_font_candidates", DEFAULT_STYLE["cjk_font_candidates"]) if f in installed]
    if not generic:
        generic = ["DejaVu Sans"] if "DejaVu Sans" in installed else sorted(installed)[:1]
    if cjk_needed:
        if cjk:
            sans = cjk + generic
            info["cjk_font"] = cjk[0]
        else:
            sans = generic
            info["warnings"].append("CJK text detected but no CJK font is installed; glyphs may be missing. Install Noto Sans CJK or set style.cjk_font_candidates.")
    else:
        sans = generic
        if cjk:
            sans = sans + cjk[:1]
    info["font_family"] = sans[0]
    info["available_cjk_fonts"] = cjk
    base = float(style.get("base_font_pt", 9.0))
    rc = {
        "font.family": "sans-serif",
        "font.sans-serif": sans,
        "font.size": base,
        "axes.titlesize": float(style.get("title_font_pt", base + 1.5)),
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.titlepad": 8.0,
        "axes.labelsize": float(style.get("label_font_pt", base + 0.5)),
        "axes.labelweight": "regular",
        "axes.labelpad": 4.0,
        "xtick.labelsize": float(style.get("tick_font_pt", base - 1.0)),
        "ytick.labelsize": float(style.get("tick_font_pt", base - 1.0)),
        "legend.fontsize": float(style.get("annotation_font_pt", base - 1.2)),
        "legend.title_fontsize": float(style.get("annotation_font_pt", base - 1.2)),
        "legend.frameon": False,
        "figure.titlesize": float(style.get("title_font_pt", base + 1.5)),
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
        "axes.edgecolor": "#222222",
        "axes.linewidth": float(style.get("axis_line_width", 0.8)),
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": bool(style.get("grid", "y")),
        "axes.axisbelow": True,
        "grid.color": "#9A9A9A",
        "grid.linewidth": 0.55,
        "grid.alpha": float(style.get("grid_alpha", 0.28)),
        "xtick.color": "#222222",
        "ytick.color": "#222222",
        "xtick.major.width": 0.8,
        "ytick.major.width": 0.8,
        "xtick.major.size": 3.5,
        "ytick.major.size": 3.5,
        "xtick.direction": "out",
        "ytick.direction": "out",
        "lines.linewidth": float(style.get("line_width", 1.6)),
        "lines.markersize": 5.0,
        "patch.linewidth": 0.7,
        "errorbar.capsize": 3.0,
        "legend.handlelength": 1.8,
        "legend.borderaxespad": 0.6,
        "legend.labelspacing": 0.35,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "path",
        "axes.unicode_minus": False,
        "savefig.transparent": False,
    }
    plt.rcdefaults()
    plt.rcParams.update(rc)
    # axes.grid only turns on the default x+y grid; customise axis below.
    grid = str(style.get("grid", "y")).lower()
    if grid in {"none", "false", "off", ""}:
        plt.rcParams["axes.grid"] = False
    else:
        plt.rcParams["axes.grid"] = True
        plt.rcParams["axes.grid.axis"] = "both" if grid == "both" else ("x" if grid == "x" else "y")
    return info


def pretty_name(col: Any, df: pd.DataFrame | None = None) -> str:
    if col is None:
        return ""
    hints = {}
    if df is not None:
        hints, _ = label_hints_for_columns(df.columns)
    text = str(col)
    meta = hints.get(text)
    if meta:
        label = meta.get("label") or text
        unit = meta.get("unit") or ""
        return f"{label} ({unit})" if unit else label
    # Only tidy snake_case / underscores; never rename content-bearing values.
    t = re.sub(r"[_]+", " ", text).strip()
    return t


def _label(spec: dict[str, Any], key: str, col: Any, df: pd.DataFrame | None) -> str | None:
    if spec.get(key):
        return str(spec[key])
    if col is None:
        return None
    return pretty_name(col, df)


def _slug(text: Any) -> str:
    s = str(text or "figure")
    s = re.sub(r"[^\w.\-]+", "_", s, flags=re.UNICODE).strip("._-")
    return s[:80] or "figure"


def _as_list(v: Any) -> list[Any]:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _is_numeric_col(df: pd.DataFrame, col: str) -> bool:
    if col not in df.columns:
        raise FigureError(f"Column '{col}' not found. Available: {list(df.columns)}")
    return pd.api.types.is_numeric_dtype(df[col]) or pd.to_numeric(df[col], errors="coerce").notna().mean() >= 0.95


def _is_datetime_col(df: pd.DataFrame, col: str) -> bool:
    """True for datetime dtype or date-like strings; numeric columns are never auto-parsed as dates."""
    s = df[col]
    if pd.api.types.is_datetime64_any_dtype(s):
        return True
    if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s):
        return False
    nonnull = s.dropna()
    if nonnull.empty:
        return False
    try:
        # Avoid treating short numeric-looking codes as epoch nanoseconds.
        if pd.to_numeric(nonnull.astype(str).str.strip(), errors="coerce").notna().mean() >= 0.95:
            return False
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            parsed = pd.to_datetime(nonnull, errors="coerce")
        return bool(parsed.notna().mean() >= 0.9)
    except Exception:
        return False


def _num(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        raise FigureError(f"Column '{col}' not found. Available: {list(df.columns)}")
    return pd.to_numeric(df[col], errors="coerce").astype(float)


def _require_cols(df: pd.DataFrame, cols: Sequence[str | None]) -> None:
    missing = [c for c in cols if c is not None and c not in df.columns]
    if missing:
        raise FigureError(f"Column(s) not found: {missing}. Available: {list(df.columns)}")


def _levels(values: pd.Series, order: Sequence[Any] | None = None, numeric_sort: bool = True) -> list[Any]:
    """Return non-null levels in a deterministic, publication-friendly order."""
    if order:
        return list(order)
    nonnull = values.dropna()
    if pd.api.types.is_numeric_dtype(nonnull) and numeric_sort:
        return sorted(nonnull.unique().tolist())
    # Preserve appearance order for strings (e.g. ordered categories in source).
    seen: list[Any] = []
    for v in nonnull.tolist():
        if v not in seen:
            seen.append(v)
    return seen


def _level_key(v: Any) -> str:
    if isinstance(v, (np.floating, float)) and float(v).is_integer():
        return str(int(v))
    return str(v)


_FILTER_OPS = {
    "==": lambda a, b: a == b, "!=": lambda a, b: a != b,
    ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
    "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
    "in": lambda a, b: a.isin(b), "notin": lambda a, b: ~a.isin(b),
    "contains": lambda a, b: a.astype(str).str.contains(str(b), case=False, na=False, regex=False),
    "notna": lambda a, b: a.notna(), "isna": lambda a, b: a.isna(),
    "between": lambda a, b: a.between(b[0], b[1]),
}


def apply_filters(df: pd.DataFrame, filters: Any) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    if not filters:
        return df, []
    if isinstance(filters, dict):
        filters = [filters]
    log = []
    mask = pd.Series(True, index=df.index)
    for f in filters:
        if not isinstance(f, dict) or "column" not in f:
            raise FigureError(f"Invalid filter specification: {f!r}")
        col = str(f["column"])
        _require_cols(df, [col])
        op = str(f.get("op", "==")).lower()
        if op not in _FILTER_OPS:
            raise FigureError(f"Unsupported filter operator '{op}'.")
        val = f.get("value")
        s = df[col]
        if op in {">", ">=", "<", "<=", "between"}:
            s = pd.to_numeric(s, errors="coerce")
        m = _FILTER_OPS[op](s, val)
        mask &= m.fillna(False)
        log.append({"column": col, "op": op, "value": val, "rows_remaining": int(mask.sum())})
    return df.loc[mask].copy(), log


def _colors(spec: dict[str, Any], style: dict[str, Any], levels: Sequence[Any]) -> dict[Any, str]:
    pal = spec.get("palette", style.get("palette", "okabe-ito"))
    if isinstance(pal, dict):
        return {lv: str(pal.get(str(lv), pal.get(lv, OKABE_ITO[i % len(OKABE_ITO)]))) for i, lv in enumerate(levels)}
    if isinstance(pal, (list, tuple)) and pal:
        colors = [str(x) for x in pal]
    else:
        colors = list(OKABE_ITO)
    return {lv: colors[i % len(colors)] for i, lv in enumerate(levels)}


def _legend_title(spec: dict[str, Any], hue: Any, df: pd.DataFrame) -> str:
    return str(spec.get("legend_title") or pretty_name(hue, df))


def _apply_axis_labels(ax: plt.Axes, spec: dict[str, Any], xcol: Any, ycol: Any, df: pd.DataFrame, *, x_text: str | None = None, y_text: str | None = None) -> None:
    xl = _label(spec, "xlabel", xcol, df) if x_text is None else x_text
    yl = _label(spec, "ylabel", ycol, df) if y_text is None else y_text
    if xl:
        ax.set_xlabel(xl)
    if yl:
        ax.set_ylabel(yl)


def _title(spec: dict[str, Any], fallback: str) -> str:
    return str(spec.get("title") or fallback)


def _add_note(ax: plt.Axes, text: str, *, loc: str = "upper right", spec: dict[str, Any] | None = None) -> None:
    if not text:
        return
    style = (spec or {}).get("_style", DEFAULT_STYLE)
    fs = float(style.get("annotation_font_pt", 7.8))
    props = dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor="#BBBBBB", linewidth=0.5, alpha=0.88)
    ax.text(0.985 if "right" in loc else 0.015, 0.975 if "upper" in loc else 0.025, text, transform=ax.transAxes,
            ha="right" if "right" in loc else "left", va="top" if "upper" in loc else "bottom",
            fontsize=fs, color="#222222", bbox=props, linespacing=1.25, zorder=20)


def _auto_bins(a: np.ndarray) -> int:
    n = a.size
    if n < 2 or np.ptp(a) == 0:
        return 1
    uniq = np.unique(a).size
    # Freedman–Diaconis with Sturges fallback; clamp to readable range.
    q75, q25 = np.percentile(a, [75, 25])
    iqr = q75 - q25
    if iqr > 0 and n > 1:
        width = 2 * iqr / (n ** (1 / 3))
        if width > 0:
            nb = int(math.ceil((a.max() - a.min()) / width))
            return int(min(max(nb, 6), 60, max(uniq, 1)))
    nb = int(math.ceil(math.log2(n) + 1))
    return int(min(max(nb, 6), 40, max(uniq, 1)))


# --------------------------------------------------------------------------
# Distribution charts
# --------------------------------------------------------------------------
def _draw_hist(ax: plt.Axes, df: pd.DataFrame, spec: dict[str, Any], style: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    xcol = spec.get("x")
    _require_cols(df, [xcol])
    if not _is_numeric_col(df, xcol):
        raise FigureError(f"Histogram requires a numeric x column; '{xcol}' is not numeric. Use chart='bar' for categories.")
    y = _num(df, xcol)
    hue = spec.get("hue")
    _require_cols(df, [hue])
    needed = [xcol] + ([hue] if hue else [])
    sub = df[needed].copy()
    sub["__x"] = y
    n_before = len(sub)
    sub = sub[sub["__x"].notna()].copy()
    if not sub.empty and not _is_numeric_col(sub, xcol):
        pass
    excluded = n_before - len(sub)
    if sub.empty:
        raise FigureError("No finite observations available for histogram.")
    vals_all = sub["__x"].to_numpy(float)
    bins_spec = spec.get("bins")
    bins = _auto_bins(vals_all) if bins_spec in (None, "", "auto", "Auto", "AUTO") else int(bins_spec)
    density = bool(spec.get("density", False))
    # A density curve is only on the same scale as the bars when density=True.
    # For count histograms we show binned counts alone (no misleading tiny KDE line on the count axis).
    kde_on = bool(spec.get("kde", sub["__x"].size >= 8)) and density
    hdata, edges = np.histogram(vals_all, bins=bins, density=density)
    legend_handles = []
    rows = []
    if hue:
        levels = _levels(sub[hue], spec.get("hue_order"))
        if len(levels) > 12:
            raise FigureError(f"Too many hue levels ({len(levels)}) for an overlaid histogram; max 12.")
        cmap = _colors(spec, style, levels)
        alpha = float(spec.get("alpha", style.get("alpha", 0.72)))
        for i, lv in enumerate(levels):
            a = sub.loc[sub[hue] == lv, "__x"].to_numpy(float)
            if a.size == 0:
                continue
            col = cmap[lv]
            ax.hist(a, bins=edges, density=density, histtype="stepfilled", alpha=float(spec.get("fill_alpha", 0.16)), color=col, edgecolor="none", zorder=2)
            ax.hist(a, bins=edges, density=density, histtype="step", linewidth=float(style.get("line_width", 1.6)) * 1.1, color=col, linestyle=LINESTYLES[i % len(LINESTYLES)], zorder=3)
            legend_handles.append(Patch(facecolor=col, edgecolor=col, alpha=0.8, label=f"{_level_key(lv)} (n={a.size})"))
            d = describe(a)
            rows.append({"hue": _level_key(lv), "n": d["n"], "mean": d.get("mean"), "sd": d.get("sd"), "median": d.get("median"), "q1": d.get("q1"), "q3": d.get("q3")})
            if kde_on and a.size >= 3 and np.unique(a).size > 1:
                try:
                    grid = np.linspace(float(edges[0]), float(edges[-1]), 256)
                    dens = sps.gaussian_kde(a, bw_method="scott")(grid)
                    ax.plot(grid, dens, color=col, linewidth=float(style.get("line_width", 1.6)) * 0.85, linestyle=LINESTYLES[i % len(LINESTYLES)], zorder=4)
                except Exception:
                    pass
        ax.legend(handles=legend_handles, title=_legend_title(spec, hue, df), loc="best")
    else:
        col = str(spec.get("color") or OKABE_ITO[0])
        ax.hist(sub["__x"], bins=edges, density=density, color=col, alpha=float(spec.get("alpha", 0.62)), edgecolor="white", linewidth=0.5, zorder=2)
        d = describe(sub["__x"])
        rows.append({"hue": None, **{k: d.get(k) for k in ("n", "mean", "sd", "median", "q1", "q3")}})
        if kde_on and vals_all.size >= 3 and np.unique(vals_all).size > 1:
            try:
                grid = np.linspace(float(edges[0]), float(edges[-1]), 256)
                dens = sps.gaussian_kde(vals_all, bw_method="scott")(grid)
                if density:
                    ax.plot(grid, dens, color="#222222", linewidth=float(style.get("line_width", 1.6)))
                else:
                    # Overlay scaled KDE on a secondary *density* shape is misleading on count axis; omit.
                    pass
            except Exception:
                pass
        if spec.get("show_summary", True):
            _add_note(ax, f"n = {d['n']}\nmean = {fmt_num(d['mean'])}\nSD = {fmt_num(d['sd'])}\nmedian = {fmt_num(d['median'])}", spec=spec)
    ax.set_ylabel(_label(spec, "ylabel", None, df) or ("Probability density" if density else "Count"))
    ax.set_xlabel(_label(spec, "xlabel", xcol, df))
    ax.margins(x=0.01)
    ylabel = _label(spec, "ylabel", None, df) or ("Probability density" if density else "Count")
    denom = "probability density (area integrates to 1)" if density else "counts"
    title = _title(spec, f"Distribution of {pretty_name(xcol, df)}" + (f" by {pretty_name(hue, df)}" if hue else ""))
    body = f"Histogram of {pretty_name(xcol, df)} ({denom}; {bins} bins" + (", common bin edges across groups" if hue else "") + ")."
    kde_drawn = bool(kde_on and (hue or density))
    if kde_drawn:
        body += " Curves (where shown) are Gaussian kernel density estimates (Scott's rule) drawn for shape only; they are not used for inference."
    body += f" Rows with missing/non-finite {pretty_name(xcol, df)} were excluded pairwise (excluded n = {excluded})."
    if spec.get("show_summary", True) and not hue:
        body += " Inset displays sample size, arithmetic mean, sample SD and median."
    return {"chart": "histogram", "title": title, "caption_body": body, "n_total_input": int(n_before), "n_plotted": int(sub["__x"].size),
            "rows_excluded_missing": int(excluded), "encodings": {"x": xcol, "y": "probability density" if density else "count", "hue": hue, "bins": bins},
            "error_bar_definition": "No error bars (raw distribution shown).", "stats": {"bins": bins, "density": density, "kde_overlay": bool(kde_drawn)}, "summary_rows": rows,
            "zero_baseline": True, "warnings": []}


def _draw_ecdf(ax: plt.Axes, df: pd.DataFrame, spec: dict[str, Any], style: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    xcol = spec.get("x")
    _require_cols(df, [xcol])
    if not _is_numeric_col(df, xcol):
        raise FigureError("ECDF requires a numeric x column.")
    hue = spec.get("hue")
    _require_cols(df, [hue])
    sub = df[[c for c in [xcol, hue] if c]].copy()
    sub["__x"] = _num(df, xcol)
    n0 = len(sub)
    sub = sub[sub["__x"].notna()]
    excluded = n0 - len(sub)
    if sub.empty:
        raise FigureError("No finite observations for ECDF.")
    rows, handles = [], []
    groups = [(None, sub)] if not hue else [(lv, sub[sub[hue] == lv]) for lv in _levels(sub[hue], spec.get("hue_order"))]
    cmap = _colors(spec, style, [g[0] for g in groups if g[0] is not None])
    for i, (lv, g) in enumerate(groups):
        a = np.sort(g["__x"].to_numpy(float))
        if a.size == 0:
            continue
        y = np.arange(1, a.size + 1) / a.size
        col = cmap.get(lv, str(spec.get("color") or OKABE_ITO[0]))
        ax.step(a, y, where="post", color=col, linewidth=float(style.get("line_width", 1.6)), linestyle=LINESTYLES[i % len(LINESTYLES)], label=f"{_level_key(lv)} (n={a.size})" if hue else None)
        rows.append({"hue": _level_key(lv) if hue else None, "n": int(a.size), "min": float(a.min()), "median": float(np.median(a)), "max": float(a.max())})
    if hue:
        ax.legend(title=_legend_title(spec, hue, df), loc="best")
    ax.set_ylim(0, 1.02)
    ax.set_ylabel(_label(spec, "ylabel", None, df) or "Empirical cumulative probability")
    ax.set_xlabel(_label(spec, "xlabel", xcol, df))
    title = _title(spec, f"Empirical cumulative distribution of {pretty_name(xcol, df)}")
    body = f"Empirical cumulative distribution function (ECDF) of {pretty_name(xcol, df)}; each step is one observation divided by n. No smoothing, imputation or outlier removal. Rows excluded for missing/non-finite values: {excluded}."
    return {"chart": "ecdf", "title": title, "caption_body": body, "n_total_input": n0, "n_plotted": int(sub["__x"].size), "rows_excluded_missing": excluded,
            "encodings": {"x": xcol, "y": "empirical cumulative probability (0–1)", "hue": hue}, "error_bar_definition": "No error bars.", "stats": {"rows": rows}, "summary_rows": rows, "zero_baseline": True, "warnings": []}


def _draw_density(ax: plt.Axes, df: pd.DataFrame, spec: dict[str, Any], style: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    """Gaussian KDE density curves, computed separately per group (no confidence bands)."""
    xcol, hue = spec.get("x"), spec.get("hue")
    _require_cols(df, [xcol, hue])
    if not _is_numeric_col(df, xcol):
        raise FigureError("Density plot requires a numeric x column.")
    sub = df[[c for c in [xcol, hue] if c]].copy()
    sub["__x"] = _num(df, xcol)
    n0 = len(sub)
    ok = sub["__x"].notna()
    if hue:
        ok &= sub[hue].notna()
    sub = sub[ok]
    excluded = n0 - len(sub)
    if sub.empty:
        raise FigureError("No finite observations available for density plot.")
    levels = [None] if not hue else _levels(sub[hue], spec.get("hue_order"))
    if len(levels) > 8:
        raise FigureError(f"Too many hue levels ({len(levels)}) for density curves; max 8.")
    cmap = _colors(spec, style, [lv for lv in levels if lv is not None])
    rows, drawn = [], []
    warnings_local: list[str] = []
    for i, lv in enumerate(levels):
        a = (sub if lv is None else sub[sub[hue] == lv])["__x"].to_numpy(float)
        if a.size < 3 or np.unique(a).size < 2:
            warnings_local.append(f"KDE not drawn for {_level_key(lv) if hue else 'sample'}: at least 3 observations with non-zero variance are required (n={a.size}).")
            continue
        try:
            grid = np.linspace(float(a.min()), float(a.max()), 256)
            dens = sps.gaussian_kde(a, bw_method=spec.get("bw_method", "scott"))(grid)
        except Exception as exc:
            warnings_local.append(f"KDE failed for {_level_key(lv) if hue else 'sample'} ({type(exc).__name__}); group omitted from curves.")
            continue
        col = cmap.get(lv, str(spec.get("color") or OKABE_ITO[0]))
        ax.plot(grid, dens, color=col, linewidth=float(style.get("line_width", 1.6)), linestyle=LINESTYLES[i % len(LINESTYLES)], label=f"{_level_key(lv)} (n={a.size})" if hue else None)
        ax.fill_between(grid, 0, dens, color=col, alpha=0.10, linewidth=0)
        d = describe(a)
        rows.append({"group": _level_key(lv) if hue else None, "n": d["n"], "mean": d.get("mean"), "sd": d.get("sd"), "median": d.get("median"), "min": d.get("min"), "max": d.get("max"), "bandwidth_rule": str(spec.get("bw_method", "scott"))})
        drawn.append(lv)
    if not drawn:
        # Honest fallback: an ordinary histogram on the density scale, with warning.
        base = dict(spec); base["density"] = True; base["kde"] = False; base["chart"] = "histogram"
        meta = _draw_hist(ax, df, base, style, ctx)
        meta["chart"] = "density"
        meta["warnings"] = list(meta.get("warnings", [])) + warnings_local + ["No group met KDE requirements; showing a histogram on the probability-density scale instead."]
        meta["caption_body"] = meta["caption_body"].replace("Histogram of", "Density-scaled histogram (KDE fallback) of") + " No density curve was drawn because at least one group had fewer than 3 observations or zero variance."
        return meta
    if hue and len(drawn) > 1:
        ax.legend(title=_legend_title(spec, hue, df), loc="best")
    ax.set_ylim(bottom=0)
    ax.set_ylabel(_label(spec, "ylabel", None, df) or "Probability density")
    ax.set_xlabel(_label(spec, "xlabel", xcol, df))
    title = _title(spec, f"Smoothed distribution of {pretty_name(xcol, df)}" + (f" by {pretty_name(hue, df)}" if hue else ""))
    body = (f"Gaussian kernel density estimate (KDE) of {pretty_name(xcol, df)}" + (f", computed separately for each level of {pretty_name(hue, df)}" if hue else "") + ". Bandwidth rule: Scott's rule (scott), applied separately per group; curves are truncated to each group's observed range and filled only as a visual aid. "
            f"The KDE is a smoothed description of shape, not a confidence band, and can obscure boundedness, gaps or small-sample uncertainty. n = {sum(r['n'] for r in rows)} observations drawn across {len(drawn)} curve(s); {excluded} of {n0} input rows excluded for missing/non-finite plotted variables. No imputation or outlier deletion.")
    if spec.get("show_summary", True) and len(rows) == 1:
        d = rows[0]
        _add_note(ax, f"n = {d['n']}\nmean = {fmt_num(d['mean'])}\nSD = {fmt_num(d['sd'])}\nmedian = {fmt_num(d['median'])}", spec=spec)
    return {"chart": "density", "title": title, "caption_body": body, "n_total_input": n0, "n_plotted": int(sum(r["n"] for r in rows)), "rows_excluded_missing": excluded,
            "encodings": {"x": xcol, "y": "probability density", "hue": hue, "line_style": "group index"}, "error_bar_definition": "No error bars or confidence band (KDE curve only).",
            "stats": {"groups": rows, "bandwidth": "scott", "evaluated_on": "256 equally spaced points over each group's observed range"}, "summary_rows": rows, "zero_baseline": True, "warnings": warnings_local}


# --------------------------------------------------------------------------
# Group comparison charts
# --------------------------------------------------------------------------
def _group_arrays(df: pd.DataFrame, ycol: str, xcol: str | None, huecol: str | None, spec: dict[str, Any]) -> tuple[list[dict[str, Any]], int, int]:
    """Collect arrays keyed by (x level, hue level). Returns (groups, n_input, n_excluded)."""
    y = _num(df, ycol)
    n0 = len(df)
    if xcol is None and huecol is None:
        ok = y.notna()
        return [{"x": "", "hue": None, "values": y[ok].to_numpy(float)}], n0, int((~ok).sum())
    if xcol is not None and huecol is None:
        s = df[xcol]
        ok = y.notna() & s.notna()
        groups = []
        for lv in _levels(s[ok], spec.get("order")):
            a = y[ok & (s == lv)].to_numpy(float)
            if a.size:
                groups.append({"x": _level_key(lv), "hue": None, "values": a})
        return groups, n0, int((~ok).sum())
    if xcol is None and huecol is not None:
        s = df[huecol]
        ok = y.notna() & s.notna()
        groups = []
        for lv in _levels(s[ok], spec.get("hue_order") or spec.get("order")):
            a = y[ok & (s == lv)].to_numpy(float)
            if a.size:
                groups.append({"x": "", "hue": _level_key(lv), "values": a})
        return groups, n0, int((~ok).sum())
    sx, sh = df[xcol], df[huecol]
    ok = y.notna() & sx.notna() & sh.notna()
    groups = []
    xlev = _levels(sx[ok], spec.get("order"))
    hlev = _levels(sh[ok], spec.get("hue_order"))
    for xv in xlev:
        for hv in hlev:
            a = y[ok & (sx == xv) & (sh == hv)].to_numpy(float)
            if a.size:
                groups.append({"x": _level_key(xv), "hue": _level_key(hv), "values": a})
    return groups, n0, int((~ok).sum())


def _p_text(test: dict[str, Any]) -> str:
    if test.get("status") != "ok":
        return ""
    p = test.get("p_value")
    if p is None:
        return ""
    stars = "***" if p < 0.001 else ("**" if p < 0.01 else ("*" if p < 0.05 else "ns"))
    return f"p = {fmt_p(p)} ({stars})"


def _significance_bracket(ax: plt.Axes, x1: float, x2: float, y: float, text: str, style: dict[str, Any]) -> None:
    if not text:
        return
    h = 0.018 * ax.get_ylim()[1] if ax.get_ylim()[1] > 0 else 0.05
    ax.plot([x1, x1, x2, x2], [y, y + h, y + h, y], lw=0.9, color="#222222", clip_on=False)
    ax.text((x1 + x2) / 2, y + h * 1.25, text, ha="center", va="bottom", fontsize=float(style.get("annotation_font_pt", 7.8)), color="black", clip_on=False)


def _draw_box(ax: plt.Axes, df: pd.DataFrame, spec: dict[str, Any], style: dict[str, Any], ctx: dict[str, Any], *, violin: bool = False) -> dict[str, Any]:
    ycol = spec.get("y")
    _require_cols(df, [ycol])
    if not _is_numeric_col(df, ycol):
        raise FigureError(f"'{ycol}' is not numeric; box/violin plots require a numeric y.")
    xcol, huecol = spec.get("x"), spec.get("hue")
    _require_cols(df, [xcol, huecol])
    groups, n0, excluded = _group_arrays(df, ycol, xcol, huecol, spec)
    if not groups:
        raise FigureError("No non-empty groups available for box/violin plot.")
    if huecol:
        _hue_levels = list(dict.fromkeys(g["hue"] for g in groups if g["hue"] is not None))
        if len(_hue_levels) > 8:
            raise FigureError(f"Too many hue levels for box/violin ({len(_hue_levels)}); max 8. Use faceting or filter groups.")
    if len(groups) > 60:
        raise FigureError(f"Too many groups ({len(groups)}) to compare in one panel; filter or facet.")
    # Positions and colour mapping
    xlev = list(dict.fromkeys(g["x"] for g in groups))
    hlev = list(dict.fromkeys(g["hue"] for g in groups if g["hue"] is not None))
    cmap_h = _colors(spec, style, hlev)
    cmap_x = _colors(spec, style, xlev)
    width_total = float(spec.get("box_width", 0.62 if not huecol else 0.72))
    dodge = bool(huecol)
    positions: list[float] = []
    for i, g in enumerate(groups):
        xi = xlev.index(g["x"])
        if dodge and len(hlev) > 1:
            span = width_total
            pos = xi + ((i % len(hlev)) - (len(hlev) - 1) / 2) * (span / max(len(hlev), 1))
        else:
            pos = float(xi)
        positions.append(pos)
    plot_widths = (width_total / len(hlev) * 0.86) if dodge and len(hlev) > 1 else width_total
    arrays = [g["values"] for g in groups]
    # Matplotlib boxplot draws in supplied order; box colours assigned afterwards.
    bp = ax.boxplot(arrays, positions=positions, widths=plot_widths, patch_artist=True, showfliers=False, manage_ticks=False,
                    medianprops={"color": "#111111", "linewidth": 1.5}, whiskerprops={"color": "#333333", "linewidth": 0.9},
                    capprops={"color": "#333333", "linewidth": 0.9}, boxprops={"linewidth": 0.8, "edgecolor": "#222222"})
    colors_for = []
    for i, g in enumerate(groups):
        col = cmap_h.get(g["hue"], OKABE_ITO[i % len(OKABE_ITO)]) if huecol and hlev else cmap_x.get(g["x"], OKABE_ITO[i % len(OKABE_ITO)])
        colors_for.append(col)
    if violin:
        for artist in list(ax.patches) + list(ax.lines) + list(ax.collections):
            try:
                artist.remove()
            except Exception:
                pass
        vp = ax.violinplot(arrays, positions=positions, widths=plot_widths * 0.95, showmeans=False, showmedians=True, showextrema=False, points=120)
        for i, body in enumerate(vp["bodies"]):
            body.set_facecolor(mcolors.to_rgba(colors_for[i], 0.55))
            body.set_edgecolor("#222222")
            body.set_linewidth(0.7)
            body.set_alpha(0.65)
        if "cmedians" in vp:
            vp["cmedians"].set_color("#111111")
            vp["cmedians"].set_linewidth(1.3)
    else:
        for i, patch in enumerate(bp["boxes"]):
            patch.set_facecolor(mcolors.to_rgba(colors_for[i], 0.48))
            patch.set_edgecolor("#222222")
            patch.set_alpha(0.85)
            if huecol and hlev:
                h_idx = hlev.index(groups[i]["hue"]) if groups[i]["hue"] in hlev else i
                patch.set_hatch(HATCHES[h_idx % len(HATCHES)] if len(hlev) <= len(HATCHES) else "")
    strip = bool(spec.get("show_points", True)) and not violin
    if strip:
        rng = np.random.default_rng(int(style.get("seed", RANDOM_SEED)))
        max_points = int(spec.get("max_points", 800))
        for i, g in enumerate(groups):
            a = g["values"]
            if a.size > max_points:
                # deterministic subsample of raw observations only for visual clarity; caption reports both
                idx = rng.choice(a.size, size=max_points, replace=False)
                plotted = a[idx]
            else:
                plotted = a
            jit = rng.uniform(-1, 1, size=plotted.size) * (plot_widths * 0.16)
            mk = MARKERS[(hlev.index(g["hue"]) if huecol and g["hue"] in hlev else i) % len(MARKERS)]
            ax.scatter(positions[i] + jit, plotted, s=float(spec.get("point_size", 9.0 if a.size > 80 else 13.0)), marker=mk,
                       facecolor="none" if a.size > 120 else colors_for[i], edgecolor="#222222" if a.size > 120 else colors_for[i],
                       linewidth=0.45 if a.size > 120 else 0.0, alpha=0.55 if a.size > 120 else 0.65, zorder=3, clip_on=True)
    rows = []
    for g, col in zip(groups, colors_for):
        d = describe(g["values"])
        rows.append({"group_x": g["x"], "group_hue": g["hue"], "n": d["n"], "mean": d.get("mean"), "sd": d.get("sd"), "se": d.get("se"), "median": d.get("median"), "q1": d.get("q1"), "q3": d.get("q3"), "iqr": d.get("iqr"), "min": d.get("min"), "max": d.get("max")})
    # Legend: hue levels (colour + hatch/marker); x levels are already tick labels.
    if huecol and len(hlev) > 1:
        handles = []
        for j, hv in enumerate(hlev):
            handles.append(Patch(facecolor=mcolors.to_rgba(cmap_h[hv], 0.55), edgecolor="#222222", hatch=HATCHES[j % len(HATCHES)], label=hv))
        ax.legend(handles=handles, title=_legend_title(spec, huecol, df), loc="best")
    elif huecol and len(hlev) == 1:
        # Still label the single hue level in caption; no redundant legend.
        pass
    if xcol is not None and xlev and xlev != [""]:
        try:
            numeric_x = pd.api.types.is_numeric_dtype(df[xcol])
        except Exception:
            numeric_x = False
        if numeric_x and len(xlev) > 1:
            # evenly spaced categories (Age values are treated as ordered groups)
            ax.set_xticks(range(len(xlev)))
        else:
            ax.set_xticks(range(len(xlev)))
        labels = []
        for xv in xlev:
            n_g = sum(r["n"] for r in rows if r["group_x"] == xv)
            labels.append(f"{xv}\n(n={n_g})" if spec.get("show_n_ticks", True) and len(xlev) <= 12 else str(xv))
        ax.set_xticklabels(labels)
        ax.set_xlim(-0.6, len(xlev) - 0.4)
    else:
        ax.set_xticks([])
    _apply_axis_labels(ax, spec, xcol, ycol, df)
    if xcol is None and huecol is None:
        ax.set_xlabel("")
    # Statistical annotation if requested
    test = None
    st = spec.get("stats_test", False)
    if st not in (False, None, "none", "None"):
        kind = "auto" if st is True else str(st)
        test = test_groups({f"{g['x']}|{g['hue']}" if huecol else str(g["x"] or "All"): g["values"] for g in groups}, kind)
        if test.get("status") == "ok":
            if len(groups) == 2 and test.get("statistic_name") in {"t", "U"}:
                ymax = max(float(np.max(g["values"])) for g in groups)
                ymin = min(float(np.min(g["values"])) for g in groups)
                span = ymax - ymin if ymax > ymin else max(abs(ymax), 1.0)
                cur_lo, cur_hi = ax.get_ylim()
                ax.set_ylim(cur_lo, max(cur_hi, ymax + 0.12 * span))
                _significance_bracket(ax, positions[0], positions[1], ymax + 0.055 * span, _p_text(test), style)
            elif spec.get("show_summary", True):
                label = f"{test['statistic_name']} = {fmt_num(test['statistic'])}, p = {fmt_p(test['p_value'])}\n{test['test']}"
                # Reserve headroom so the omnibus-test inset never covers observations or whiskers.
                all_y = np.concatenate(arrays) if arrays else np.array([0.0])
                ylo_all, yhi_all = float(np.min(all_y)), float(np.max(all_y))
                span_all = (yhi_all - ylo_all) if yhi_all > ylo_all else max(abs(yhi_all), 1.0)
                cur_lo, cur_hi = ax.get_ylim()
                ax.set_ylim(cur_lo, max(cur_hi, yhi_all + 0.24 * span_all))
                _add_note(ax, label, spec=spec)
    chart_name = "violin" if violin else ("box_strip" if strip else "box")
    parts = [f"{pretty_name(ycol, df)} by {pretty_name(xcol, df)}" if xcol else f"{pretty_name(ycol, df)}" + (f" by {pretty_name(huecol, df)}" if huecol else "")]
    title = _title(spec, parts[0])
    if violin:
        body = f"Violin plot of {pretty_name(ycol, df)}" + (f" by {pretty_name(xcol, df)}" if xcol else "") + (f", coloured by {pretty_name(huecol, df)}" if huecol else "") + ". Each violin is a Gaussian kernel density estimate (Scott's rule; bandwidth chosen by matplotlib); horizontal dark line marks the median. Thin tails reflect the kernel bandwidth and small samples; n per group is shown under the categories."
    else:
        body = f"Box-and-whisker plot of {pretty_name(ycol, df)}" + (f" by {pretty_name(xcol, df)}" if xcol else "") + (f", grouped by {pretty_name(huecol, df)}" if huecol else "") + ". Box limits are the first and third quartiles (Q1, Q3); the centre line is the median; whiskers extend to the most extreme observations no farther than 1.5×IQR from the hinges. "
        if strip:
            body += "Open/filled markers overlaid on each box are individual observations, horizontally jittered for visibility (position along x carries no meaning). "
        else:
            body += "Individual observations are not drawn. "
    body += f"No outlier was removed. n = {sum(g['values'].size for g in groups)} observations across {len(groups)} group(s); {excluded} of {n0} input rows excluded for missing/non-finite plotted variables."
    if test:
        if test.get("status") == "ok":
            eff = f"; {test.get('effect_size_name')} = {fmt_num(test.get('effect_size'))}" if test.get("effect_size") is not None else ""
            body += f" Hypothesis test requested: {test['test']}, {test.get('statistic_name')} = {fmt_num(test.get('statistic'))}{eff}, p = {fmt_p(test.get('p_value'))}, α = {test.get('alpha', 0.05)}. {test.get('interpretation_note', '')} {test.get('multiple_comparisons', '')}".rstrip()
        else:
            body += f" Requested test not run: {test.get('reason', 'unknown reason')}."
            ctx["warnings"].append(f"Statistical test not run: {test.get('reason')}")
    return {"chart": chart_name, "title": title, "caption_body": body, "n_total_input": n0, "n_plotted": int(sum(g["values"].size for g in groups)),
            "rows_excluded_missing": int(excluded), "encodings": {"x": xcol, "y": ycol, "hue": huecol, "group_positions": [float(p) for p in positions]},
            "error_bar_definition": "Boxes: Q1–Q3; centre: median; whiskers: 1.5×IQR rule." if not violin else "Violin density estimate; centre line: median.",
            "stats": {"groups": rows, "test": test}, "summary_rows": rows, "zero_baseline": False,
            "notes": ["Box/violin marks encode distribution, not bar length from zero; a non-zero y origin is intentional and does not truncate any mark."],
            "warnings": list(ctx.get("warnings", []))}


def _draw_violin(ax: plt.Axes, df: pd.DataFrame, spec: dict[str, Any], style: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    return _draw_box(ax, df, spec, style, ctx, violin=True)


def _bar_values(df: pd.DataFrame, xcol: str | None, ycol: str | None, huecol: str | None, spec: dict[str, Any], style: dict[str, Any]) -> dict[str, Any]:
    """Prepare bar chart values/errors. Returns levels, positions, heights, err arrays, rows, counts_mode."""
    if xcol is None and ycol is None:
        raise FigureError("Bar chart requires x (category) and/or y (numeric summary).")
    if xcol is None:
        # Single category summary of y: unusual but valid.
        xcol = None
    counts_mode = (ycol is None) or str(ycol).lower() in {"count", "__count__"}
    if not counts_mode:
        if not _is_numeric_col(df, ycol):
            raise FigureError(f"Bar summary requires numeric y; '{ycol}' is not numeric. Omit y (or set y='count') for counts.")
    huecol = None if huecol == xcol else huecol
    _require_cols(df, [xcol, ycol if not counts_mode else None, huecol])
    rows: list[dict[str, Any]] = []
    if counts_mode:
        needed = [c for c in [xcol, huecol] if c]
        sub = df[needed].dropna()
        n0, excluded = len(df), len(df) - len(sub)
        if sub.empty:
            raise FigureError("No observations available for count bar chart.")
        if xcol is None and huecol is not None:
            xcol = huecol; huecol = None
        xlev = _levels(sub[xcol], spec.get("order")) if xcol else [""]
        hlev = _levels(sub[huecol], spec.get("hue_order")) if huecol else [None]
        vals, low, high, pos, colors_lv, labels, xindex = [], [], [], [], [], [], []
        cmap_h = _colors(spec, style, [h for h in hlev if h is not None])
        cmap_x = _colors(spec, style, xlev)
        for xi, xv in enumerate(xlev):
            for hi, hv in enumerate(hlev):
                if huecol:
                    m = (sub[xcol] == xv) if xcol else True
                    m = m & (sub[huecol] == hv)
                else:
                    m = (sub[xcol] == xv) if xcol else pd.Series(True, index=sub.index)
                count = int(m.sum())
                if len(hlev) > 1:
                    off = (hi - (len(hlev) - 1) / 2) * (0.78 / len(hlev))
                else:
                    off = 0.0
                vals.append(count); low.append(0.0); high.append(0.0); pos.append(xi + off)
                colors_lv.append(cmap_h.get(hv, OKABE_ITO[0]) if huecol else str(spec.get("color") or OKABE_ITO[0]))
                rows.append({"x": _level_key(xv), "hue": _level_key(hv) if huecol else None, "n": count, "value": count, "value_type": "count"})
        return {"counts_mode": True, "xlev": xlev, "hlev": hlev, "heights": vals, "err_low": low, "err_high": high, "positions": pos, "colors": colors_lv, "rows": rows, "excluded": excluded, "n_total": n0, "n_plotted": int(len(sub)), "error": "none"}
    # Summary mode: mean with chosen uncertainty
    sub = df[[c for c in [xcol, ycol, huecol] if c]].copy()
    sub["__y"] = _num(df, ycol)
    n0 = len(sub)
    ok = sub["__y"].notna()
    for c in [xcol, huecol]:
        if c:
            ok &= sub[c].notna()
    sub = sub[ok]
    excluded = n0 - len(sub)
    if sub.empty:
        raise FigureError("No complete observations available for bar summary.")
    xlev = _levels(sub[xcol], spec.get("order")) if xcol else [""]
    hlev = _levels(sub[huecol], spec.get("hue_order")) if huecol else [None]
    kind = str(spec.get("error", style.get("error", "sd"))).lower()
    if kind not in {"sd", "se", "ci95", "none"}:
        raise FigureError(f"Unknown/unsupported bar error type '{kind}'. Choose sd/se/ci95/none; use chart='box_strip' or 'violin' to display IQR.")
    cmap_h = _colors(spec, style, [h for h in hlev if h is not None])
    cmap_x = _colors(spec, style, xlev)
    vals, low, high, pos, colors_lv = [], [], [], [], []
    for xi, xv in enumerate(xlev):
        for hi, hv in enumerate(hlev):
            if huecol:
                m = (sub[huecol] == hv)
                if xcol:
                    m &= (sub[xcol] == xv)
            else:
                m = (sub[xcol] == xv) if xcol else pd.Series(True, index=sub.index)
            a = sub.loc[m, "__y"].to_numpy(float)
            if a.size == 0:
                continue
            center, err = error_bars(a, kind)
            if len(hlev) > 1:
                off = (hi - (len(hlev) - 1) / 2) * (0.78 / len(hlev))
            else:
                off = 0.0
            vals.append(float(center)); low.append(float(err[0, 0])); high.append(float(err[1, 0])); pos.append(xi + off)
            colors_lv.append(cmap_h.get(hv, OKABE_ITO[0]) if huecol else str(spec.get("color") or OKABE_ITO[0]))
            d = describe(a)
            rows.append({"x": _level_key(xv) if xcol else "", "hue": _level_key(hv) if huecol else None, "n": d["n"], "mean": d.get("mean"), "sd": d.get("sd"), "se": d.get("se"), "ci95_low": d.get("ci95_low"), "ci95_high": d.get("ci95_high"), "median": d.get("median"), "value": float(center), "error_low": float(err[0, 0]), "error_high": float(err[1, 0]), "value_type": f"mean ± {kind}"})
    return {"counts_mode": False, "xlev": xlev, "hlev": hlev, "heights": vals, "err_low": low, "err_high": high, "positions": pos, "colors": colors_lv, "rows": rows, "excluded": excluded, "n_total": n0, "n_plotted": int(sub["__y"].size), "error": kind}


def _draw_bar(ax: plt.Axes, df: pd.DataFrame, spec: dict[str, Any], style: dict[str, Any], ctx: dict[str, Any], *, horizontal: bool = False) -> dict[str, Any]:
    xcol, ycol, huecol = spec.get("x"), spec.get("y"), spec.get("hue")
    if str(spec.get("chart", "")).lower() in {"barh"}:
        horizontal = True
    if not horizontal and bool(spec.get("logy", False)):
        raise FigureError("Bar charts encode magnitude by length from a zero baseline and cannot use a log y-axis. Use chart='dot' / scatter, or remove logy.")
    if horizontal and bool(spec.get("logx", False)):
        raise FigureError("Horizontal bars cannot use a log value axis (zero baseline required).")
    prep = _bar_values(df, xcol, ycol, huecol, spec, style)
    if huecol and len(prep["hlev"]) > 8:
        raise FigureError(f"Too many hue levels ({len(prep['hlev'])}) for grouped bars; max 8. Use faceting or filter groups.")
    if horizontal and (len(prep["hlev"]) > 1):
        raise FigureError("Horizontal bar supports one series; use chart='bar' with hue for grouped vertical bars.")
    vals, low, high, pos, colors_lv = prep["heights"], prep["err_low"], prep["err_high"], prep["positions"], prep["colors"]
    xlev, hlev, rows = prep["xlev"], prep["hlev"], prep["rows"]
    nbars = len(vals)
    if nbars == 0:
        raise FigureError("No bars to draw.")
    if nbars > 40:
        raise FigureError(f"Too many bars ({nbars}); filter, aggregate, or use a heatmap/dot plot.")
    width_total = 0.78 if len(hlev) <= 1 else 0.8
    bar_w = width_total if len(hlev) <= 1 else width_total / max(len(hlev), 1) * 0.9
    err_kwargs = {}
    if prep["counts_mode"] or prep["error"] == "none" or all(v == 0 for v in low + high):
        pass
    else:
        asym = np.vstack([np.array(low, dtype=float), np.array(high, dtype=float)])
        err_kwargs = dict(xerr=asym if horizontal else None, yerr=None if horizontal else asym, ecolor="#222222", elinewidth=1.15, capsize=3.0, capthick=1.0, error_kw={"zorder": 6})
    hatch_by = {}
    if huecol and len(hlev) > 1:
        for j, hv in enumerate(hlev):
            hatch_by[j] = HATCHES[j % len(HATCHES)] if len(hlev) > 1 else ""
    else:
        for j in range(len(xlev)):
            hatch_by[j] = ""
    if horizontal:
        bars = ax.barh(pos, vals, height=float(spec.get("bar_height", 0.62)), color=colors_lv, edgecolor="#222222", linewidth=0.7, hatch=hatch_by.get(0, ""), zorder=3)
        if err_kwargs:
            # transpose error bars for barh: xerr expects 2×N as well
            ax.errorbar(vals, pos, xerr=np.vstack([np.array(low), np.array(high)]), fmt="none", ecolor="#222222", elinewidth=1.15, capsize=3.0, capthick=1.0, zorder=6)
        ax.set_yticks(pos)
        ax.set_yticklabels([f"{xv}" + (f" (n={rows[i]['n']})" if spec.get("show_n_ticks", True) else "") for i, xv in enumerate([r["x"] for r in rows])])
        if prep["counts_mode"]:
            ax.set_xlabel(_label(spec, "xlabel", None, df) or "Count (observations)")
            ax.set_ylabel(_label(spec, "ylabel", xcol, df))
        else:
            ax.set_xlabel(_label(spec, "xlabel", ycol, df))
            ax.set_ylabel(_label(spec, "ylabel", xcol, df))
        ax.set_xlim(0, None)
    else:
        bars = ax.bar(pos, vals, width=bar_w, color=colors_lv, edgecolor="#222222", linewidth=0.7, zorder=3)
        for j, b in enumerate(bars):
            # hatch by hue series index when hue exists, otherwise x index
            if huecol and len(hlev) > 1:
                h_idx = j % len(hlev)
            else:
                h_idx = j
            b.set_hatch(hatch_by.get(h_idx, ""))
        if err_kwargs:
            ax.errorbar(pos, vals, yerr=np.vstack([np.array(low), np.array(high)]), fmt="none", ecolor="#222222", elinewidth=1.15, capsize=3.0, capthick=1.0, zorder=6)
        ax.set_ylim(bottom=0)
        ax.set_xticks(range(len(xlev)))
        if xcol:
            labs = []
            for xv in xlev:
                n_g = sum(r["n"] for r in rows if str(r["x"]) == _level_key(xv))
                labs.append(f"{_level_key(xv)}\n(n={n_g})" if spec.get("show_n_ticks", True) and len(xlev) <= 12 else _level_key(xv))
            ax.set_xticklabels(labs)
        ax.set_xlim(-0.6, len(xlev) - 0.4)
        if prep["counts_mode"]:
            ax.set_ylabel(_label(spec, "ylabel", None, df) or "Count (observations)")
            ax.set_xlabel(_label(spec, "xlabel", xcol, df))
        else:
            ax.set_ylabel(_label(spec, "ylabel", ycol, df))
            ax.set_xlabel(_label(spec, "xlabel", xcol, df))
    # Value annotations above/beside bars
    if spec.get("annotate_values", True):
        for i, b in enumerate(bars):
            v = vals[i]
            err_hi = high[i]
            if prep["counts_mode"]:
                txt = f"{int(round(v))}"
                ax.annotate(txt, xy=(b.get_x() + b.get_width() / 2, v + err_hi) if not horizontal else (v + err_hi, b.get_y() + b.get_height() / 2),
                            xytext=(3 if horizontal else 0, 0 if horizontal else 2), textcoords="offset points", ha="center" if not horizontal else "left", va="bottom" if not horizontal else "center",
                            fontsize=float(style.get("annotation_font_pt", 7.8)) - 0.3, color="#222222", zorder=8)
            elif len(vals) <= 16:
                txt = fmt_num(v, 4)
                ax.annotate(txt, xy=(b.get_x() + b.get_width() / 2, v + err_hi) if not horizontal else (v + err_hi, b.get_y() + b.get_height() / 2),
                            xytext=(3 if horizontal else 0, 0 if horizontal else 2), textcoords="offset points", ha="center" if not horizontal else "left", va="bottom" if not horizontal else "center",
                            fontsize=float(style.get("annotation_font_pt", 7.8)) - 0.3, color="#222222", zorder=8)
    # Legend for hue series
    if huecol and len(hlev) > 1:
        handles = [Patch(facecolor=_colors(spec, style, hlev)[hv], edgecolor="#222222", hatch=hatch_by.get(j, ""), label=_level_key(hv)) for j, hv in enumerate(hlev)]
        ax.legend(handles=handles, title=_legend_title(spec, huecol, df), loc="best")
    # Expand y headroom for annotations and brackets
    if not horizontal:
        ymax = max([v + hi for v, hi in zip(vals, high)] + [1e-12])
        cur = ax.get_ylim()[1]
        ax.set_ylim(0, max(cur, ymax * (1.18 if spec.get("annotate_values", True) else 1.06)))
    else:
        xmax = max([v + hi for v, hi in zip(vals, high)] + [1e-12])
        ax.set_xlim(0, xmax * (1.20 if spec.get("annotate_values", True) else 1.08))
    # Tests
    test = None
    st = spec.get("stats_test", False)
    if prep["counts_mode"] and st in (True, "auto", "chi_square", "chisquare"):
        if len(hlev) > 1 and xcol:
            tab = pd.crosstab(df[xcol], df[huecol]).dropna(how="all").dropna(axis=1, how="all")
            test = chi_square(tab)
        else:
            test = {"status": "not_run", "reason": "Chi-square independence requires both x and hue categorical variables."}
    elif st not in (False, None, "none", "None") and not prep["counts_mode"]:
        gdata: dict[str, list[float]] = {}
        for r in rows:
            # Reconstruct arrays from df
            m = pd.Series(True, index=df.index)
            if xcol:
                m &= df[xcol].astype(str) == str(r["x"])
            if huecol and r["hue"] is not None:
                m &= df[huecol].astype(str) == str(r["hue"])
            gdata[f"{r['hue'] + ' | ' if r['hue'] is not None else ''}{r['x']}"] = _num(df, ycol)[m].dropna().to_numpy(float)
        kind = "auto" if st is True else str(st)
        test = test_groups(gdata, kind)
        if test.get("status") == "ok":
            if len(gdata) == 2 and test.get("statistic_name") in {"t", "U"} and not horizontal:
                ymax = max(v + hi for v, hi in zip(vals, high))
                cur_hi = ax.get_ylim()[1]
                y = max(cur_hi * 0.9, ymax * 1.06)
                ax.set_ylim(0, max(cur_hi, y + (cur_hi - 0) * 0.10))
                _significance_bracket(ax, pos[0], pos[1], y, _p_text(test), style)
            else:
                label = f"{test['statistic_name']} = {fmt_num(test['statistic'])}, p = {fmt_p(test['p_value'])}\n{test['test']}"
                loc = "lower right" if horizontal else "upper right"
                if not horizontal:
                    ylo_all, yhi_all = 0.0, max([v + hi for v, hi in zip(vals, high)] + [1e-12])
                    cur_lo, cur_hi = ax.get_ylim()
                    ax.set_ylim(cur_lo, max(cur_hi, yhi_all + 0.18 * cur_hi))
                _add_note(ax, label, loc=loc, spec=spec)
        else:
            ctx["warnings"].append(f"Statistical test not run: {test.get('reason')}")
    if test and test.get("status") == "ok" and prep["counts_mode"]:
        eff = f", {test.get('effect_size_name')} = {fmt_num(test.get('effect_size'))}" if test.get("effect_size") is not None else ""
        if not horizontal:
            cur_lo, cur_hi = ax.get_ylim()
            ax.set_ylim(0, max(cur_hi, cur_hi * 1.20))
        _add_note(ax, f"{test.get('statistic_name', 'χ²')} = {fmt_num(test.get('statistic'))}, df = {test.get('df')}{eff}\np = {fmt_p(test.get('p_value'))} ({test.get('test')})", loc="upper left", spec=spec)
    kindtxt = "raw counts" if prep["counts_mode"] else {"sd": "mean ± 1 sample SD", "se": "mean ± 1 SEM", "ci95": "mean and 95% t-based CI", "iqr": "mean with IQR-based bars", "none": "mean (no error bars)"}.get(prep["error"], "mean ± " + prep["error"])
    title = _title(spec, (f"Counts of {pretty_name(xcol, df)}" if prep["counts_mode"] else f"{pretty_name(ycol, df)} by {pretty_name(xcol, df) if xcol else 'all observations'}") + (f" by {pretty_name(huecol, df)}" if huecol and huecol != xcol else ""))
    if prep["counts_mode"]:
        body = f"Bar chart of raw observation counts for {pretty_name(xcol, df)}" + (f" grouped by {pretty_name(huecol, df)}" if huecol else "") + f". Bar height is the number of rows in each category; n = {prep['n_plotted']} non-missing observations ({prep['excluded']} of {prep['n_total']} rows excluded for missing category values). Bars start at zero. No error bars are shown because every bar is itself a complete count."
    else:
        body = f"Bar chart of arithmetic means of {pretty_name(ycol, df)}" + (f" by {pretty_name(xcol, df)}" if xcol else "") + (f", grouped by {pretty_name(huecol, df)}" if huecol else "") + f". Bar length encodes the group mean on a linear scale from zero. {ERROR_DEFINITIONS.get(prep['error'], '')} "
        if len(rows) <= 16:
            body += "Group values: " + "; ".join(f"{r['hue'] + ' / ' if r['hue'] is not None else ''}{r['x']}: n={r['n']}, mean={fmt_num(r['mean'])}" + (f", SD={fmt_num(r['sd'])}" if r['sd'] is not None else "") for r in rows) + ". "
        body += f"Bars summarise raw observations; n = {prep['n_plotted']} plotted observations ({prep['excluded']} of {prep['n_total']} input rows excluded pairwise for missing/non-finite variables). Individual observations are not shown."
    if test:
        if test.get("status") == "ok":
            eff = f"; {test.get('effect_size_name')} = {fmt_num(test.get('effect_size'))}" if test.get("effect_size") is not None else ""
            body += f" Hypothesis test requested: {test['test']}, {test.get('statistic_name')} = {fmt_num(test.get('statistic'))}{eff}, p = {fmt_p(test.get('p_value'))}. {test.get('interpretation_note', '')} {test.get('multiple_comparisons', '')} {test.get('assumption_note', '')}".rstrip()
        else:
            body += f" Requested test not run: {test.get('reason', 'unknown')}."
    chart_name = "barh" if horizontal else ("bar_count" if prep["counts_mode"] else "bar_error")
    return {"chart": chart_name, "title": title, "caption_body": body, "n_total_input": prep["n_total"], "n_plotted": prep["n_plotted"], "rows_excluded_missing": prep["excluded"],
            "encodings": {"x": ycol if horizontal else (xcol if xcol else "category"), "y": "count" if prep["counts_mode"] else ("mean " + str(ycol)), "extent": "length from zero", "hue": huecol, "hatch": "series index"},
            "error_bar_definition": ERROR_DEFINITIONS.get(prep["error"], "") if not prep["counts_mode"] else "None: bars are complete raw counts.", "stats": {"groups": rows, "test": test, "value_type": "count" if prep["counts_mode"] else "mean"}, "summary_rows": rows,
            "zero_baseline": True, "warnings": list(ctx.get("warnings", []))}


# --------------------------------------------------------------------------
# Trend / line charts
# --------------------------------------------------------------------------
def _sort_series(df: pd.DataFrame, xcol: str, spec: dict[str, Any]) -> pd.DataFrame:
    """Sort a group's observations by x; datetime, numeric, or explicit category order."""
    order = spec.get("order")
    s = df[xcol]
    if pd.api.types.is_datetime64_any_dtype(s):
        return df.assign(__xkey=s).sort_values("__xkey")
    if pd.api.types.is_numeric_dtype(s):
        return df.assign(__xkey=pd.to_numeric(s, errors="coerce")).sort_values("__xkey")
    if order:
        rank = {str(v): i for i, v in enumerate(order)}
        return df.assign(__xkey=s.astype(str).map(lambda v: rank.get(v, len(rank)))).sort_values("__xkey")
    # keep source order for strings by stable sort on appearance index
    vals = list(dict.fromkeys(s.dropna().astype(str).tolist()))
    rank = {v: i for i, v in enumerate(vals)}
    return df.assign(__xkey=s.astype(str).map(rank)).sort_values("__xkey")


def _draw_line(ax: plt.Axes, df: pd.DataFrame, spec: dict[str, Any], style: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    xcol, ycol, huecol = spec.get("x"), spec.get("y"), spec.get("hue")
    if not xcol or not ycol:
        raise FigureError("Line chart requires x and numeric y.")
    _require_cols(df, [xcol, ycol, huecol])
    if not _is_numeric_col(df, ycol):
        # Allow count lines if y == 'count'
        if str(ycol).lower() in {"count", "__count__"}:
            raise FigureError("For counts over time use chart='bar' or aggregate externally to a summary table; line chart here expects numeric y.")
        raise FigureError(f"Line chart requires numeric y; '{ycol}' is not numeric.")
    sub = df[[c for c in [xcol, ycol, huecol] if c]].copy()
    sub["__y"] = _num(df, ycol)
    # Coerce date-like strings to datetime and numeric-looking strings to numeric so line x spacing is real, not ordinal index.
    x_is_dt = _is_datetime_col(sub, xcol)
    if x_is_dt and not pd.api.types.is_datetime64_any_dtype(sub[xcol]):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            sub[xcol] = pd.to_datetime(sub[xcol], errors="coerce")
    elif (not x_is_dt) and (not pd.api.types.is_numeric_dtype(sub[xcol])) and _is_numeric_col(sub, xcol):
        sub[xcol] = pd.to_numeric(sub[xcol], errors="coerce")
    n0 = len(sub)
    ok = sub["__y"].notna() & sub[xcol].notna()
    if huecol:
        ok &= sub[huecol].notna()
    sub = sub[ok]
    excluded = n0 - len(sub)
    if sub.empty:
        raise FigureError("No complete observations available for line chart.")
    kind = str(spec.get("error", "sd")).lower()
    if kind not in {"sd", "se", "ci95", "none"}:
        raise FigureError(f"Unknown/unsupported line error type '{kind}'. Choose sd/se/ci95/none.")
    levels = [None] if not huecol else _levels(sub[huecol], spec.get("hue_order"))
    if huecol and len(levels) > 12:
        raise FigureError(f"Too many hue levels ({len(levels)}) for line chart; max 12. Use faceting or filter groups.")
    cmap = _colors(spec, style, [lv for lv in levels if lv is not None])
    rows = []
    legends = []
    max_n_per_point = 0
    for gi, hv in enumerate(levels):
        g = sub if hv is None else sub[sub[huecol] == hv]
        g = _sort_series(g, xcol, spec)
        if g.empty:
            continue
        col = cmap.get(hv, str(spec.get("color") or OKABE_ITO[0]))
        xs, means, los, his, ns = [], [], [], [], []
        grouped = list(g.groupby(xcol, sort=False, dropna=True))
        for xv, gg in grouped:
            arr = gg["__y"].to_numpy(float)
            if arr.size == 0:
                continue
            c, e = error_bars(arr, kind) if arr.size > 1 else (float(np.mean(arr)), np.zeros((2, 1)))
            xs.append(xv); means.append(float(c)); los.append(float(e[0, 0])); his.append(float(e[1, 0])); ns.append(int(arr.size))
            d = describe(arr)
            rows.append({"series": _level_key(hv) if huecol else None, "x": _level_key(xv) if not isinstance(xv, (int, float, np.number)) else float(xv) if isinstance(xv, (float, np.floating, np.integer, int)) else str(xv), "n": d["n"], "mean": d.get("mean"), "sd": d.get("sd"), "se": d.get("se"), "ci95_low": d.get("ci95_low"), "ci95_high": d.get("ci95_high"), "min": d.get("min"), "max": d.get("max")})
        max_n_per_point = max(max_n_per_point, max(ns) if ns else 0)
        marker = MARKERS[gi % len(MARKERS)]
        ls = str(spec.get("linestyle") or LINESTYLES[gi % len(LINESTYLES)])
        is_dt_pos = pd.api.types.is_datetime64_any_dtype(g[xcol])
        is_num_pos = pd.api.types.is_numeric_dtype(g[xcol])
        if is_dt_pos:
            xpos = np.asarray(xs, dtype="datetime64[ns]")
        elif is_num_pos:
            xpos = np.asarray(xs, dtype=float)
        else:
            xpos = np.arange(len(xs))
        if not (is_dt_pos or is_num_pos):
            ax.xaxis.set_major_locator(ticker.FixedLocator(range(len(xs))))
            ax.xaxis.set_major_formatter(ticker.FixedFormatter([str(v) for v in xs]))
            if len(xs) > 8:
                plt.setp(ax.get_xticklabels(), rotation=35, ha="right", rotation_mode="anchor")
        has_err = max(his) > 0 or max(los) > 0
        if has_err:
            ax.errorbar(xpos, means, yerr=np.vstack([los, his]), color=col, marker=marker, markersize=5.0, linewidth=float(style.get("line_width", 1.6)), linestyle=ls, capsize=2.8, elinewidth=1.0, markeredgecolor="#222222" if col.upper() in {"#F0E442", "#56B4E9", "#E69F00"} else col, markeredgewidth=0.5, label=f"{_level_key(hv)} (n={sum(ns)})" if huecol else None, zorder=4)
        else:
            ax.plot(xpos, means, color=col, marker=marker, markersize=5.0, linewidth=float(style.get("line_width", 1.6)), linestyle=ls, markeredgecolor="#222222" if col.upper() in {"#F0E442", "#56B4E9", "#E69F00"} else col, markeredgewidth=0.5, label=f"{_level_key(hv)} (n={sum(ns)})" if huecol else None, zorder=4)
        legends.append((hv, col, ls, marker, sum(ns)))
        # Highlight last point annotation optionally
        if spec.get("annotate_last", False) and xs:
            ax.annotate(f"{fmt_num(means[-1])}", xy=(xpos[-1], means[-1]), xytext=(5, 3), textcoords="offset points", fontsize=float(style.get("annotation_font_pt", 7.8)), color="#222222")
    if huecol and len(legends) > 1:
        ax.legend(title=_legend_title(spec, huecol, df), loc="best")
    _apply_axis_labels(ax, spec, xcol, ycol, df)
    if max_n_per_point <= 1:
        # Single observation per point: no error bars are defined.
        pass
    title = _title(spec, f"{pretty_name(ycol, df)} versus {pretty_name(xcol, df)}" + (f" by {pretty_name(huecol, df)}" if huecol else ""))
    body = f"Connected point markers show {pretty_name(ycol, df)} at successive values of {pretty_name(xcol, df)}" + (f", with one series per level of {pretty_name(huecol, df)}" if huecol else "") + ". "
    if max_n_per_point > 1 and kind != "none":
        body += f"When replicate observations occur at the same x, markers are arithmetic means. {ERROR_DEFINITIONS.get(kind, '')} "
    else:
        body += "Each marker represents a single observation at that x (no replicates within a series), so no error bars are defined. "
    body += f"The x-axis is drawn at its natural scale and order ({'ordered categories' if not _is_numeric_col(sub, xcol) and not pd.api.types.is_datetime64_any_dtype(sub[xcol]) else 'numeric/datetime positions'}); connecting lines are a visual guide for ordered x values, not a fitted model or interpolation. Rows excluded for missing values: {excluded} of {n0}."
    return {"chart": "line", "title": title, "caption_body": body, "n_total_input": n0, "n_plotted": int(sub["__y"].size), "rows_excluded_missing": excluded,
            "encodings": {"x": xcol, "y": ycol, "hue": huecol, "marker": "series index", "linestyle": "series index"}, "error_bar_definition": ERROR_DEFINITIONS.get(kind, "") if max_n_per_point > 1 else "None: one observation per plotted x within each series.",
            "stats": {"series": rows, "aggregation": "mean per x (within hue)", "max_replicates_per_point": int(max_n_per_point)}, "summary_rows": rows, "zero_baseline": False, "warnings": list(ctx.get("warnings", []))}


# --------------------------------------------------------------------------
# Relationship charts
# --------------------------------------------------------------------------
def _fit_annotation(fit: dict[str, Any]) -> str:
    if fit.get("status") != "ok":
        return ""
    sign = "+" if fit["intercept"] >= 0 else "−"
    return (f"ŷ = {fmt_num(fit['slope'], 4)}x {sign} {fmt_num(abs(fit['intercept']), 4)}\n"
            f"R² = {fmt_num(fit['r_squared'], 4)}; r = {fmt_num(fit['r'], 4)}\n"
            f"p = {fmt_p(fit['p_value_slope'])}; n = {fit['n']}")


def _draw_scatter(ax: plt.Axes, df: pd.DataFrame, spec: dict[str, Any], style: dict[str, Any], ctx: dict[str, Any], *, regression: bool = False) -> dict[str, Any]:
    xcol, ycol, huecol = spec.get("x"), spec.get("y"), spec.get("hue")
    if not xcol or not ycol:
        raise FigureError("Scatter/regression requires numeric x and y columns.")
    _require_cols(df, [xcol, ycol, huecol, spec.get("size")])
    for c in (xcol, ycol):
        if not _is_numeric_col(df, c):
            raise FigureError(f"'{c}' is not numeric; scatter/regression requires numeric x and y.")
    sub = df.copy()
    sub["__x"] = _num(df, xcol)
    sub["__y"] = _num(df, ycol)
    n0 = len(sub)
    ok = sub["__x"].notna() & sub["__y"].notna()
    if huecol:
        ok &= sub[huecol].notna()
    if spec.get("size"):
        sub["__size"] = _num(df, spec["size"])
        ok &= sub["__size"].notna()
    sub = sub[ok]
    excluded = n0 - len(sub)
    if len(sub) < 1:
        raise FigureError("No complete observations available for scatter/regression.")
    fit_on = bool(spec.get("fit", regression))
    alpha = float(spec.get("alpha", style.get("alpha", 0.72)))
    if len(sub) > 1000:
        alpha = min(alpha, 0.42)
    elif len(sub) > 300:
        alpha = min(alpha, 0.58)
    marker_size = float(spec.get("point_size", 34.0 if len(sub) < 80 else 22.0 if len(sub) < 500 else 13.0))
    fits: list[dict[str, Any]] = []
    legend_handles = []
    if huecol:
        if _is_numeric_col(sub, huecol) and sub[huecol].nunique() > 8 and not isinstance(spec.get("hue"), list):
            # continuous hue -> colourbar
            hv = _num(sub, huecol)
            sc = ax.scatter(sub["__x"], sub["__y"], c=hv, s=marker_size, cmap=spec.get("cmap", CMAP_SEQUENTIAL), alpha=alpha, edgecolors="none", linewidths=0, zorder=3)
            cb = plt.colorbar(sc, ax=ax, pad=0.015, fraction=0.05)
            if hasattr(cb, "solids") and cb.solids is not None:
                cb.solids.set_rasterized(False)   # vector colour bar in SVG/PDF
            cb.set_label(_label(spec, "colorbar_label", huecol, df) or pretty_name(huecol, df))
            cb.outline.set_linewidth(0.6)
            cb.ax.tick_params(labelsize=float(style.get("annotation_font_pt", 7.8)))
            hue_mode = "continuous"
            # regression overall only for continuous hue
            if fit_on:
                fit = ols_fit(sub["__x"], sub["__y"])
                fits.append(fit)
                _regression_overlay(ax, sub["__x"].to_numpy(float), fit, "#222222", style, band=True, label=None)
        else:
            levels = _levels(sub[huecol], spec.get("hue_order"))
            if len(levels) > 12:
                raise FigureError(f"Too many categorical hue levels ({len(levels)}) for a scatter legend; max 12. Bin continuous values or filter.")
            cmap = _colors(spec, style, levels)
            hue_mode = "categorical"
            for i, lv in enumerate(levels):
                g = sub[sub[huecol] == lv]
                col = cmap[lv]
                ax.scatter(g["__x"], g["__y"], s=marker_size, marker=MARKERS[i % len(MARKERS)], facecolor=col, edgecolor="#222222" if col in {"#F0E442", "#56B4E9", "#E69F00"} else col, linewidth=0.35, alpha=alpha if len(levels) <= 6 else min(alpha, 0.62), zorder=3, label=f"{_level_key(lv)} (n={len(g)})")
                legend_handles.append(Line2D([0], [0], marker=MARKERS[i % len(MARKERS)], linestyle="none", markerfacecolor=col, markeredgecolor="#222222", markersize=6, label=f"{_level_key(lv)} (n={len(g)})"))
                if fit_on and len(g) >= 3:
                    f = ols_fit(g["__x"], g["__y"])
                    f["group"] = _level_key(lv)
                    fits.append(f)
                    _regression_overlay(ax, g["__x"].to_numpy(float), f, col, style, band=bool(spec.get("ci_band", True)), label=_level_key(lv))
            ax.legend(handles=legend_handles, title=_legend_title(spec, huecol, df), loc="best")
    else:
        hue_mode = "none"
        col = str(spec.get("color") or OKABE_ITO[0])
        if spec.get("size"):
            sizes = sub["__size"].to_numpy(float)
            smin, smax = float(sizes.min()), float(sizes.max())
            if smax > smin:
                ss = 18 + (sizes - smin) / (smax - smin) * (float(spec.get("max_point_size", 180)) - 18)
            else:
                ss = np.full(sizes.shape, 45.0)
            ax.scatter(sub["__x"], sub["__y"], s=ss, facecolor=col, edgecolor="#222222", linewidth=0.35, alpha=alpha, zorder=3)
            # size legend
            for q in [smin, (smin + smax) / 2, smax]:
                ax.scatter([], [], s=18 + (q - smin) / (smax - smin) * (float(spec.get("max_point_size", 180)) - 18) if smax > smin else 45, facecolor=col, edgecolor="#222222", linewidth=0.35, label=fmt_num(q))
            ax.legend(title=f"{pretty_name(spec['size'], df)} (marker area)", loc="best", labelspacing=1.0)
        else:
            ax.scatter(sub["__x"], sub["__y"], s=marker_size, marker=spec.get("marker", "o"), facecolor=col, edgecolor="none", alpha=alpha, zorder=3)
        if fit_on:
            fit = ols_fit(sub["__x"], sub["__y"])
            fits.append(fit)
            _regression_overlay(ax, sub["__x"].to_numpy(float), fit, "#222222", style, band=bool(spec.get("ci_band", True)), label=None)
    # Annotate overall/series fit stats
    primary_fit = next((f for f in fits if f.get("status") == "ok"), None)
    if primary_fit and spec.get("show_stats", True) and fit_on:
        if len(fits) == 1:
            txt = _fit_annotation(primary_fit)
            _add_note(ax, txt, loc=spec.get("stats_loc", "upper left"), spec=spec)
        else:
            # compact list for multiple series, placed outside legend; show only R2 and p per group
            lines = []
            for f in fits:
                if f.get("status") == "ok":
                    lines.append(f"{f.get('group','')}: R²={fmt_num(f['r_squared'],3)}, p={fmt_p(f['p_value_slope'])}" if f.get("group") else f"Overall: R²={fmt_num(f['r_squared'],3)}, p={fmt_p(f['p_value_slope'])}")
            if lines:
                _add_note(ax, "\n".join(lines), loc=spec.get("stats_loc", "upper left" if hue_mode != "categorical" else "upper right"), spec=spec)
    _apply_axis_labels(ax, spec, xcol, ycol, df)
    if spec.get("logx"):
        vals = sub["__x"]
        if (vals <= 0).any():
            raise FigureError("logx=True requested but x contains zero/negative values; log scale is undefined there.")
        ax.set_xscale("log")
    if spec.get("logy"):
        vals = sub["__y"]
        if (vals <= 0).any():
            raise FigureError("logy=True requested but y contains zero/negative values; log scale is undefined there.")
        ax.set_yscale("log")
    title = _title(spec, (f"Association between {pretty_name(xcol, df)} and {pretty_name(ycol, df)}" if regression else f"{pretty_name(ycol, df)} versus {pretty_name(xcol, df)}"))
    body = f"{'Scatter plot with ordinary least-squares (OLS) fit' if fit_on else 'Scatter plot'} of {pretty_name(ycol, df)} (vertical) against {pretty_name(xcol, df)} (horizontal)" + (f", coloured by {pretty_name(huecol, df)}" if huecol else "") + ". Each marker is one row with complete values for plotted variables; marker area is constant and carries no data meaning. "
    if spec.get("size"):
        body += f"Marker area additionally encodes {pretty_name(spec['size'], df)}. "
    if fit_on and fits:
        body += f"Fitted line: y = intercept + slope·x. "
        if len(fits) == 1:
            f = fits[0]
            if f.get("status") == "ok":
                body += f"Slope = {fmt_num(f['slope'])} (95% CI {fmt_num(f['slope_ci95'][0])} to {fmt_num(f['slope_ci95'][1])}), intercept = {fmt_num(f['intercept'])}, R² = {fmt_num(f['r_squared'])}, residual SD = {fmt_num(f['residual_sd'])}, slope p = {fmt_p(f['p_value_slope'])}, n = {f['n']}. Shaded band: {f['ci_mean']}. "
            else:
                body += f"Fit not available: {f.get('reason')}. "
        else:
            for f in fits:
                if f.get("status") == "ok":
                    body += f"[{f.get('group', 'overall')}] slope = {fmt_num(f['slope'])} (95% CI {fmt_num(f['slope_ci95'][0])} to {fmt_num(f['slope_ci95'][1])}), R² = {fmt_num(f['r_squared'])}, p = {fmt_p(f['p_value_slope'])}, n = {f['n']}. "
            body += "Lines and bands are fitted within each colour group; shaded bands are 95% confidence intervals for the fitted mean response. "
        body += f"{fits[0].get('assumption_note', '')} "
    body += f"Rows excluded for missing/non-finite plotted variables: {excluded} of {n0}. No observation was removed as an outlier."
    warnings = list(ctx.get("warnings", []))
    stats_out: dict[str, Any] = {"fits": fits, "hue_mode": hue_mode}
    if len(fits) == 1 and fits[0].get("status") == "ok":
        corr = correlation(sub["__x"], sub["__y"], "pearson")
        stats_out["pearson"] = corr
    return {"chart": "regression" if fit_on else "scatter", "title": title, "caption_body": body, "n_total_input": n0, "n_plotted": int(len(sub)), "rows_excluded_missing": excluded,
            "encodings": {"x": xcol, "y": ycol, "hue": huecol, "marker_area": spec.get("size", "constant"), "fit_line": "OLS y on x" if fit_on else None, "band": "95% CI of mean response" if fit_on and spec.get("ci_band", True) else None},
            "error_bar_definition": "No error bars on observations. Shaded band around fitted line is the 95% confidence interval of the mean response." if fit_on and fits and fits[0].get("status") == "ok" else "No error bars.",
            "stats": stats_out, "summary_rows": [], "zero_baseline": False,
            "notes": ["Scatter/regression axes need not start at zero; positions encode exact values on linear scales unless logx/logy is explicitly set."], "warnings": warnings}


def _regression_overlay(ax: plt.Axes, x: np.ndarray, fit: dict[str, Any], color: str, style: dict[str, Any], *, band: bool = True, label: str | None = None) -> None:
    if fit.get("status") != "ok" or x.size < 3:
        return
    grid = np.linspace(float(np.min(x)), float(np.max(x)), 160)
    yhat, lo, hi = regression_band(fit, grid)
    if band:
        ax.fill_between(grid, lo, hi, color=color, alpha=0.14, linewidth=0, zorder=2, label=None)
    ax.plot(grid, yhat, color=color, linewidth=float(style.get("line_width", 1.6)) * 1.05, zorder=4, label=None, solid_capstyle="round")
    if label:
        # Direct label at right end; may be clipped by legend; kept small.
        pass


# --------------------------------------------------------------------------
# Correlation heatmap
# --------------------------------------------------------------------------
def _draw_heatmap(ax: plt.Axes, df: pd.DataFrame, spec: dict[str, Any], style: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    cols = spec.get("columns") or spec.get("x")
    if isinstance(cols, str):
        cols = [cols]
    if not cols:
        cols = [c for c in df.columns if _is_numeric_col(df, c) and not any(tok in norm(c) for tok in ("id", "index", "unnamed")) and df[c].nunique(dropna=True) > 1]
    cols = list(cols)
    _require_cols(df, cols)
    for c in cols:
        if not _is_numeric_col(df, c):
            raise FigureError(f"Heatmap correlation requires numeric columns; '{c}' is not numeric.")
    if len(cols) < 2:
        raise FigureError("Correlation heatmap requires at least two numeric columns.")
    if len(cols) > 24:
        raise FigureError(f"{len(cols)} columns is too many for one annotated heatmap; select columns explicitly (≤24).")
    method = str(spec.get("method", spec.get("corr_method", "pearson"))).lower()
    if method not in {"pearson", "spearman"}:
        raise FigureError("Heatmap method must be 'pearson' or 'spearman'.")
    res = correlation_matrix(df, cols, method)
    r = res["matrix"]
    n = len(cols)
    arr = r.to_numpy(float)
    mask = np.triu(np.ones_like(arr, dtype=bool), k=1)
    masked = np.ma.array(arr, mask=mask)
    # Dynamic size: ensure annotated cells are legible.
    fig = ax.figure
    cur_w, cur_h = fig.get_size_inches()
    want_w = max(cur_w, 0.56 * n + 2.15)
    want_h = max(cur_h, 0.50 * n + 1.45)
    if (want_w, want_h) != (cur_w, cur_h):
        try:
            fig.set_size_inches(want_w, want_h, forward=True)
            ctx.setdefault("resized_to", [float(want_w), float(want_h)])
        except Exception:
            pass
    cmap = matplotlib.colormaps.get_cmap(spec.get("cmap", CMAP_DIVERGING))
    cmap = cmap.copy() if hasattr(cmap, "copy") else cmap
    try:
        cmap.set_bad((1, 1, 1, 0))
    except Exception:
        pass
    # pcolormesh (not imshow) keeps the heatmap fully vector when exported to PDF/SVG.
    norm_corr = mcolors.Normalize(vmin=-1.0, vmax=1.0)
    mesh = ax.pcolormesh(np.arange(n + 1) - 0.5, np.arange(n + 1) - 0.5, masked, cmap=cmap, norm=norm_corr, shading="flat", antialiased=False, linewidth=0, edgecolors="none", rasterized=False)
    mesh.set_rasterized(False)
    ax.set_xlim(-0.5, n - 0.5)
    ax.set_ylim(n - 0.5, -0.5)
    labels = spec.get("tick_labels") or [pretty_name(c, df) for c in cols]
    ax.set_xticks(range(n)); ax.set_yticks(range(n))
    ax.set_xticklabels(labels, rotation=40, ha="right", rotation_mode="anchor")
    ax.set_yticklabels(labels)
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.grid(False)
    fs = float(style.get("annotation_font_pt", 7.8))
    # Annotate lower triangle + diagonal; upper triangle intentionally blank (no duplicate information).
    for i in range(n):
        for j in range(i + 1):
            v = arr[i, j]
            if not np.isfinite(v):
                txt = "NA"
                color = "#222222"
            else:
                txt = f"{v:.2f}".replace("-", "−")
                color = "white" if abs(v) >= 0.62 else "#111111"
            ax.text(j, i, txt, ha="center", va="center", fontsize=max(6.0, min(fs, 8.2)), color=color, fontweight="bold" if abs(v) >= 0.62 and np.isfinite(v) else "normal")
    # thin white grid lines between cells
    for k in range(n + 1):
        ax.plot([-0.5, n - 0.5], [k - 0.5, k - 0.5], color="white", lw=1.2, clip_on=False, zorder=5)
        ax.plot([k - 0.5, k - 0.5], [-0.5, n - 0.5], color="white", lw=1.2, clip_on=False, zorder=5)
    sm = matplotlib.cm.ScalarMappable(norm=norm_corr, cmap=cmap)
    sm.set_array([])
    cb = fig.colorbar(sm, ax=ax, fraction=0.046, pad=0.03, shrink=0.9, boundaries=np.linspace(-1.0, 1.0, 65))
    if hasattr(cb, "solids") and cb.solids is not None:
        cb.solids.set_rasterized(False)   # keep the colour bar as vector paths in SVG/PDF
    cb.set_label(("Pearson r" if method == "pearson" else "Spearman ρ") + " (colour scale fixed −1 to +1)")
    cb.set_ticks([-1, -0.5, 0, 0.5, 1])
    cb.ax.tick_params(labelsize=fs)
    cb.outline.set_linewidth(0.6)
    title = _title(spec, f"Pairwise {method.capitalize()} correlation matrix")
    body = f"Lower-triangular correlation heatmap with diagonal fixed at 1. Colour and printed numbers both encode the {method.capitalize()} correlation coefficient; colour scale is centred at 0 and fixed to [−1, +1]. Each cell uses all rows with finite values for that pair (pairwise-complete n = {res['pairwise_n_min']}" + (f"–{res['pairwise_n_max']}" if res["pairwise_n_max"] != res["pairwise_n_min"] else "") + f"); the number of variables is {n} and the input has {len(df)} rows. The upper triangle is left blank because the matrix is symmetric, not because data are missing. Correlation measures linear association (Pearson) or monotonic association (Spearman) and does not imply causation. No imputation was performed."
    if method == "pearson":
        body += " Pearson r is sensitive to outliers and to non-linear relationships; inspect scatterplots before interpretation."
    evidence = r.copy()
    evidence.index.name = "variable"
    return {"chart": "heatmap_corr", "title": title, "caption_body": body, "n_total_input": int(len(df)), "n_plotted": int(res["pairwise_n_max"]), "rows_excluded_missing": None,
            "encodings": {"rows": "variable i", "columns": "variable j (lower triangle)", "colour": f"{method} correlation coefficient", "text": "rounded r/ρ to 2 decimals", "colour_range": [-1.0, 1.0], "colour_center": 0.0}, "error_bar_definition": "No error bars; each cell is a sample correlation coefficient.",
            "stats": {"method": method, "pairwise_n_min": res["pairwise_n_min"], "pairwise_n_max": res["pairwise_n_max"], "columns": cols},
            "summary_rows": [{"variable": c, **{cols[j]: (float(arr[i, j]) if np.isfinite(arr[i, j]) else None) for j in range(i + 1)}} for i, c in enumerate(cols)],
            "extra_tables": [{"name": "correlation_matrix", "df": evidence.reset_index()}], "zero_baseline": False, "notes": ["Diverging colour map is centred at zero; upper triangle omitted as symmetric duplicate."], "warnings": list(ctx.get("warnings", []))}


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------
def _resolve_chart(name: Any) -> str:
    n = str(name or "").strip().lower().replace("-", "_").replace(" ", "_")
    n = CHART_ALIASES.get(n, n)
    if n not in SUPPORTED_CHARTS:
        raise FigureError(f"Unsupported chart '{name}'. Supported: {', '.join(SUPPORTED_CHARTS)}.")
    return n


def _draw(chart: str, ax: plt.Axes, df: pd.DataFrame, spec: dict[str, Any], style: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    if chart in {"histogram", "density"}:
        return _draw_density(ax, df, spec, style, ctx) if chart == "density" else _draw_hist(ax, df, spec, style, ctx)
    if chart in {"box", "box_strip", "boxplot"}:
        return _draw_box(ax, df, spec, style, ctx, violin=False)
    if chart == "violin":
        return _draw_violin(ax, df, spec, style, ctx)
    if chart in {"bar", "bar_error"}:
        return _draw_bar(ax, df, spec, style, ctx, horizontal=False)
    if chart == "barh":
        return _draw_bar(ax, df, spec, style, ctx, horizontal=True)
    if chart == "line":
        return _draw_line(ax, df, spec, style, ctx)
    if chart in {"scatter", "regression"}:
        return _draw_scatter(ax, df, spec, style, ctx, regression=(chart == "regression"))
    if chart == "heatmap_corr":
        return _draw_heatmap(ax, df, spec, style, ctx)
    if chart == "ecdf":
        return _draw_ecdf(ax, df, spec, style, ctx)
    raise FigureError(f"Chart '{chart}' not implemented.")


def render_figure(df: pd.DataFrame, spec: dict[str, Any], global_style: dict[str, Any], out_dir: str | os.PathLike, figure_index: int, source_label: str = "input data") -> dict[str, Any]:
    """Render one figure, export all requested formats, and return auditable metadata."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    evidence_dir = out_dir / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    chart = _resolve_chart(spec.get("chart"))
    style = {**DEFAULT_STYLE, **global_style, **{k: v for k, v in (spec.get("style") or {}).items()}}
    # per-figure style overrides at top level
    for k in list(DEFAULT_STYLE):
        if k in spec and k not in {"title"}:
            style[k] = spec[k]
    fid = str(spec.get("id") or f"fig{figure_index:02d}")
    base = _slug(spec.get("output_name") or f"fig{figure_index:02d}_{fid}")
    if base.lower().endswith(tuple(FIGURE_EXTS)):
        base = os.path.splitext(base)[0]
    # Allow explicit subdirectory in output_name, but never escape out_dir.
    if "/" in base or "\\" in base:
        rel = Path(base)
        if rel.is_absolute() or ".." in rel.parts:
            raise FigureError("output_name must be a relative path inside the output directory.")
        stem_dir = out_dir / rel.parent
        base_name = rel.name
    else:
        stem_dir = out_dir
        base_name = base
    stem_dir.mkdir(parents=True, exist_ok=True)
    formats = spec.get("formats") or style.get("formats") or ["png", "pdf", "svg"]
    if isinstance(formats, str):
        formats = [formats]
    formats = [str(f).lower().lstrip(".") for f in formats]
    bad = [f for f in formats if f not in {"png", "pdf", "svg"}]
    if bad:
        raise FigureError(f"Unsupported export formats {bad}; allowed png/pdf/svg.")
    formats = list(dict.fromkeys(formats))
    dpi = int(spec.get("dpi", style.get("dpi", 300)))
    if dpi < 300 and "png" in formats:
        # Do not silently lower publication resolution; allow only explicit override via allow_low_dpi.
        if not spec.get("allow_low_dpi", False):
            dpi = 300
    width = float(spec.get("width_in", style.get("width_in", 6.6)))
    height = float(spec.get("height_in", style.get("height_in", 4.3)))
    if not (1.5 <= width <= 20 and 1.2 <= height <= 20):
        raise FigureError(f"Figure size {width}×{height} in is outside the supported 1.5–20 in range.")
    # style info / fonts chosen from all text that may be rendered
    texts = [str(spec.get(k, "")) for k in ("title", "xlabel", "ylabel", "colorbar_label", "legend_title", "panel_label")]
    labels, _ = label_hints_for_columns(df.columns)
    texts += [str(v) for v in labels.values()]
    texts += [str(c) for c in df.columns]
    for _c in df.columns:
        if df[_c].dtype == object or str(df[_c].dtype).startswith("string"):
            try:
                texts += [str(v) for v in df[_c].dropna().unique()[:30]]
            except Exception:
                pass
    texts += [str(t) for t in spec.get("columns", [])] + [str(t) for t in spec.get("order", [])] + [str(t) for t in spec.get("hue_order", [])]
    font_info = configure_style(style, texts)
    warnings_list = list(font_info.get("warnings", []))
    ctx: dict[str, Any] = {"warnings": warnings_list, "style": style}
    fig = None
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            fig, ax = plt.subplots(figsize=(width, height), layout="constrained")
            work_df, filter_log = apply_filters(df, spec.get("filter"))
            meta = _draw(chart, ax, work_df, spec, style, ctx)
            _hue = spec.get("hue")
            if _hue and _hue in work_df.columns:
                _hs = work_df[_hue].dropna()
                _nlev = int(_hs.nunique())
                # Categorical hue with more levels than palette colours: colours repeat by design,
                # redundant marker/line/hatch channels remain; record the limitation.
                if _nlev > len(OKABE_ITO) and _nlev <= 20:
                    warnings_list.append(f"{_nlev} categorical hue levels exceed the seven Okabe–Ito colours; colours repeat and series rely on marker/line/hatch differences. Consider faceting or grouping levels.")
            title = meta.get("title") or _title(spec, fid)
            panel = spec.get("panel_label")
            shown_title = f"({panel}) {title}" if panel else title
            ax.set_title(shown_title, loc="left", fontweight="bold")
            caption = _compose_caption(figure_index, shown_title, meta.get("caption_body", ""), source_label, spec)
            # Save formats
            exports: dict[str, str] = {}
            file_sizes: dict[str, int] = {}
            save_common = dict(bbox_inches="tight", pad_inches=0.035, facecolor="white")
            for fmt in formats:
                fp = stem_dir / f"{base_name}.{fmt}"
                if fmt == "png":
                    md = {"Title": title, "Author": "sci-data-viz skill", "Description": (caption or "")[:1200], "Software": f"matplotlib {matplotlib.__version__}; sci-data-viz"}
                    fig.savefig(fp, format="png", dpi=dpi, metadata=md, **save_common)
                elif fmt == "pdf":
                    md = {"Title": title, "Author": "sci-data-viz skill", "Subject": (caption or "")[:1200], "Creator": f"matplotlib {matplotlib.__version__}; sci-data-viz", "Producer": "matplotlib pdf backend"}
                    fig.savefig(fp, format="pdf", metadata=md, **save_common)
                else:
                    md = {"Title": title, "Creator": f"matplotlib {matplotlib.__version__}; sci-data-viz"}
                    fig.savefig(fp, format="svg", metadata=md, **save_common)
                exports[fmt] = str(fp.resolve())
                file_sizes[fmt] = fp.stat().st_size
            plt.close(fig)
            fig = None
        glyph_warnings = [str(w.message) for w in caught if "Glyph" in str(w.message) or "missing from font" in str(w.message) or "findfont" in str(w.message)]
        if glyph_warnings:
            warnings_list.extend(sorted(set(glyph_warnings))[:5])
        # Evidence tables
        evidence_files: list[str] = []
        rows = meta.get("summary_rows") or []
        if rows:
            try:
                ev = pd.DataFrame(rows)
                evp = evidence_dir / f"{figfile_stem(base_name)}_summary.csv"
                ev.to_csv(evp, index=False, encoding="utf-8-sig")
                evidence_files.append(str(evp.resolve()))
            except Exception as exc:
                warnings_list.append(f"Could not serialise summary evidence: {exc}")
        for extra in meta.get("extra_tables") or []:
            try:
                evp = evidence_dir / f"{figfile_stem(base_name)}_{_slug(extra['name'])}.csv"
                extra["df"].to_csv(evp, index=False, encoding="utf-8-sig")
                evidence_files.append(str(evp.resolve()))
            except Exception as exc:
                warnings_list.append(f"Could not serialise evidence table: {exc}")
        record = {
            "id": fid, "index": figure_index, "chart": meta.get("chart", chart), "title": title, "caption": caption, "caption_body": meta.get("caption_body", ""),
            "exports": exports, "export_sizes_bytes": file_sizes, "formats": formats, "png_dpi": dpi if "png" in formats else None,
            "requested_size_in": [width, height], "style_used": {k: v for k, v in style.items() if k not in {"cjk_font_candidates", "font_candidates"}},
            "font_info": font_info, "filter_log": filter_log,
            "encodings": meta.get("encodings", {}), "error_bar_definition": meta.get("error_bar_definition", ""), "zero_baseline": meta.get("zero_baseline"),
            "stats": meta.get("stats", {}), "n_total_input": meta.get("n_total_input"), "n_plotted": meta.get("n_plotted"), "rows_excluded_missing": meta.get("rows_excluded_missing"),
            "summary_rows": rows, "evidence_files": evidence_files, "notes": meta.get("notes", []), "rationale": spec.get("rationale"),
            "warnings": sorted(set(warnings_list)), "status": "rendered", "rendered_at": now_utc(),
        }
        return record
    finally:
        if fig is not None:
            plt.close(fig)


def figfile_stem(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name)


def _compose_caption(index: int, title: str, body: str, source_label: str, spec: dict[str, Any]) -> str:
    prefix = f"Figure {index}. {title.rstrip('.')}. "
    body = body.strip()
    if body and not body.endswith("."):
        body += "."
    custom = spec.get("caption")
    if custom:
        base = str(custom).strip()
        if not base.startswith(f"Figure {index}"):
            base = prefix + base
        # Always retain explicit definitions appended by the engine to avoid ambiguous error bars.
        return base.rstrip() + (" " + body if body and body not in base else "") + f" Data source: {source_label}."
    return (prefix + body + f" Data source: {source_label}; plotting code and machine-readable evidence accompany this figure.").strip()


def save_captions_md(path: str | os.PathLike, records: Sequence[dict[str, Any]], source_label: str) -> None:
    lines = ["# Figure captions", "", f"Generated by sci-data-viz. Data source: {source_label}.", ""]
    for r in records:
        lines.append(f"## Figure {r['index']} — {r['title']}")
        lines.append("")
        lines.append(r["caption"])
        lines.append("")
        if r.get("error_bar_definition"):
            lines.append(f"- Error-bar / interval definition: {r['error_bar_definition']}")
        if r.get("n_plotted") is not None:
            lines.append(f"- Observations plotted: {r['n_plotted']}" + (f"; rows excluded pairwise for missingness: {r['rows_excluded_missing']}" if r.get("rows_excluded_missing") is not None else ""))
        lines.append(f"- Files: " + ", ".join(f"`{Path(p).name}`" for p in r.get("exports", {}).values()))
        if r.get("warnings"):
            lines.append("- Warnings: " + "; ".join(r["warnings"]))
        lines.append("")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
