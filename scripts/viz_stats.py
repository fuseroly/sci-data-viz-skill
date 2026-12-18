#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Transparent, assumption-aware statistics used for figures and captions."""
from __future__ import annotations

import math
import warnings
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd
from scipy import stats


def finite(x: Iterable[Any]) -> np.ndarray:
    a = pd.to_numeric(pd.Series(list(x)), errors="coerce").to_numpy(dtype=float)
    return a[np.isfinite(a)]


def describe(x: Iterable[Any]) -> dict[str, Any]:
    a = finite(x)
    n = int(a.size)
    out: dict[str, Any] = {"n": n, "n_missing_or_excluded": None}
    if n == 0:
        return out
    mean = float(np.mean(a))
    sd = float(np.std(a, ddof=1)) if n > 1 else None
    se = float(sd / math.sqrt(n)) if sd is not None else None
    out.update({
        "mean": mean,
        "sd": sd,
        "se": se,
        "median": float(np.median(a)),
        "q1": float(np.quantile(a, 0.25)),
        "q3": float(np.quantile(a, 0.75)),
        "iqr": float(np.quantile(a, 0.75) - np.quantile(a, 0.25)),
        "min": float(np.min(a)),
        "max": float(np.max(a)),
    })
    if se is not None and n > 1:
        tcrit = float(stats.t.ppf(0.975, n - 1))
        out["ci95_low"] = mean - tcrit * se
        out["ci95_high"] = mean + tcrit * se
        out["ci95_halfwidth"] = tcrit * se
    return out


ERROR_DEFINITIONS = {
    "sd": "Error bars represent ±1 sample standard deviation (SD, ddof = 1).",
    "se": "Error bars represent ±1 standard error of the mean (SEM = SD/√n).",
    "ci95": "Error bars represent 95% confidence intervals for the mean (t distribution, n − 1 df).",
    "iqr": "Error bars/boxes represent the interquartile range (Q1–Q3).",
    "none": "No error bars are drawn.",
}


def error_bars(a: Iterable[Any], kind: str = "sd") -> tuple[float, np.ndarray]:
    """Return (center, asymmetric yerr[2,n] in the format expected by matplotlib)."""
    a = finite(a)
    d = describe(a)
    kind = (kind or "none").lower()
    if kind == "none" or d["n"] == 0:
        return (d.get("mean", float("nan")), np.zeros((2, 1)))
    if kind == "sd" and d.get("sd") is not None:
        return d["mean"], np.array([[d["sd"]], [d["sd"]]])
    if kind == "se" and d.get("se") is not None:
        return d["mean"], np.array([[d["se"]], [d["se"]]])
    if kind == "ci95" and d.get("ci95_halfwidth") is not None:
        lo = max(0.0, d["mean"] - d["ci95_low"])
        hi = max(0.0, d["ci95_high"] - d["mean"])
        return d["mean"], np.array([[lo], [hi]])
    # n == 1 or unknown kind -> no honest interval can be formed
    return d["mean"], np.array([[0.0], [0.0]])


def _hedges_g(a: np.ndarray, b: np.ndarray) -> float | None:
    n1, n2 = a.size, b.size
    if n1 < 2 or n2 < 2:
        return None
    s1, s2 = np.var(a, ddof=1), np.var(b, ddof=1)
    sp = math.sqrt(((n1 - 1) * s1 + (n2 - 1) * s2) / (n1 + n2 - 2))
    if sp == 0:
        return None
    d = (np.mean(a) - np.mean(b)) / sp
    J = 1 - 3 / (4 * (n1 + n2) - 9)
    return float(J * d)


def _eta_squared(groups: Sequence[np.ndarray]) -> float | None:
    allv = np.concatenate(groups)
    grand = np.mean(allv)
    ss_tot = float(np.sum((allv - grand) ** 2))
    if ss_tot <= 0:
        return None
    ss_between = float(sum(g.size * (np.mean(g) - grand) ** 2 for g in groups))
    return ss_between / ss_tot


def _epsilon_squared(groups: Sequence[np.ndarray], H: float) -> float | None:
    n = int(sum(g.size for g in groups))
    k = len(groups)
    if n <= k:
        return None
    return float(max(0.0, (H - k + 1) / (n - k)))


def test_groups(group_values: dict[str, Iterable[Any]], kind: str = "auto", alpha: float = 0.05) -> dict[str, Any]:
    """Compare independent groups. Returns a serialisable record; never raises on rank deficiency."""
    groups: dict[str, np.ndarray] = {str(k): finite(v) for k, v in group_values.items()}
    groups = {k: v for k, v in groups.items() if v.size > 0}
    out: dict[str, Any] = {
        "requested_test": kind,
        "alpha": alpha,
        "groups": {k: int(v.size) for k, v in groups.items()},
    }
    if len(groups) < 2:
        out.update({"status": "not_run", "reason": "Fewer than two non-empty groups."})
        return out
    arrays = list(groups.values())
    names = list(groups.keys())
    kind = (kind or "auto").lower()
    if kind == "auto":
        if len(arrays) == 2:
            a, b = arrays
            normal_ok = True
            details = []
            for arr in (a, b):
                if 3 <= arr.size <= 5000:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        stat, p = stats.shapiro(arr)
                    details.append({"shapiro_p": float(p)})
                    if p < 0.01:
                        normal_ok = False
                elif arr.size > 5000:
                    # rely on CLT for large samples
                    pass
            kind = "welch_t" if normal_ok and min(a.size, b.size) >= 5 else "mann_whitney"
            out["auto_rule"] = "Welch t-test when both groups pass Shapiro–Wilk p≥0.01 and n≥5; otherwise two-sided Mann–Whitney U."
            out["assumption_checks"] = details
        else:
            normal_ok = True
            details = []
            for arr in arrays:
                if 3 <= arr.size <= 5000:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        stat, p = stats.shapiro(arr)
                    details.append({"shapiro_p": float(p)})
                    if p < 0.01:
                        normal_ok = False
            kind = "anova_oneway" if normal_ok else "kruskal"
            out["auto_rule"] = "One-way ANOVA when every group passes Shapiro–Wilk p≥0.01; otherwise Kruskal–Wallis H."
            out["assumption_checks"] = details
    try:
        if kind in {"welch_t", "student_t"}:
            if len(arrays) != 2:
                return {**out, "status": "not_run", "reason": "t-test requires exactly two groups."}
            a, b = arrays
            if a.size < 2 or b.size < 2:
                return {**out, "status": "not_run", "reason": "Each group needs n≥2."}
            res = stats.ttest_ind(a, b, equal_var=(kind == "student_t"), alternative="two-sided")
            v1, v2 = np.var(a, ddof=1) / a.size, np.var(b, ddof=1) / b.size
            df = (v1 + v2) ** 2 / (v1 ** 2 / (a.size - 1) + v2 ** 2 / (b.size - 1)) if (v1 + v2) > 0 else float("nan")
            g = _hedges_g(a, b)
            out.update({"status": "ok", "test": "Welch's two-sample t-test (two-sided)" if kind == "welch_t" else "Student's two-sample t-test (two-sided)",
                        "statistic_name": "t", "statistic": float(res.statistic), "df": float(df) if math.isfinite(df) else None,
                        "p_value": float(res.pvalue), "effect_size_name": "Hedges' g", "effect_size": g,
                        "mean_difference_first_minus_second": float(np.mean(a) - np.mean(b)),
                        "significant_at_alpha": bool(res.pvalue < alpha) if math.isfinite(float(res.pvalue)) else None})
        elif kind == "mann_whitney":
            if len(arrays) != 2:
                return {**out, "status": "not_run", "reason": "Mann–Whitney U requires exactly two groups."}
            a, b = arrays
            res = stats.mannwhitneyu(a, b, alternative="two-sided", method="auto")
            U = float(res.statistic)
            r_rb = 1 - 2 * U / (a.size * b.size)
            out.update({"status": "ok", "test": "Mann–Whitney U test (two-sided)", "statistic_name": "U",
                        "statistic": U, "p_value": float(res.pvalue), "effect_size_name": "rank-biserial correlation",
                        "effect_size": float(r_rb), "median_difference_first_minus_second": float(np.median(a) - np.median(b)),
                        "significant_at_alpha": bool(res.pvalue < alpha)})
        elif kind == "anova_oneway":
            if any(a.size < 2 for a in arrays):
                return {**out, "status": "not_run", "reason": "Every group needs n≥2."}
            res = stats.f_oneway(*arrays)
            out.update({"status": "ok", "test": "One-way ANOVA", "statistic_name": "F",
                        "statistic": float(res.statistic), "df_between": len(arrays) - 1,
                        "df_within": int(sum(a.size for a in arrays) - len(arrays)), "p_value": float(res.pvalue),
                        "effect_size_name": "eta squared", "effect_size": _eta_squared(arrays),
                        "significant_at_alpha": bool(res.pvalue < alpha)})
        elif kind == "kruskal":
            allv = np.concatenate(arrays)
            if np.unique(allv).size < 2:
                return {**out, "status": "not_run", "reason": "All values are identical."}
            res = stats.kruskal(*arrays)
            H = float(res.statistic)
            out.update({"status": "ok", "test": "Kruskal–Wallis H test", "statistic_name": "H", "statistic": H,
                        "df": len(arrays) - 1, "p_value": float(res.pvalue),
                        "effect_size_name": "epsilon squared (rank)", "effect_size": _epsilon_squared(arrays, H),
                        "significant_at_alpha": bool(res.pvalue < alpha)})
        else:
            return {**out, "status": "not_run", "reason": f"Unknown test '{kind}'."}
    except Exception as exc:
        return {**out, "status": "error", "reason": f"{type(exc).__name__}: {exc}"}
    out["multiple_comparisons"] = "No post-hoc pairwise tests are reported; the omnibus result does not identify which pair differs."
    out["interpretation_note"] = "Statistical significance is not effect magnitude or practical importance."
    return out


def chi_square(table: pd.DataFrame) -> dict[str, Any]:
    """Chi-square test of independence for a non-degenerate r×c contingency table."""
    try:
        arr = table.to_numpy(dtype=float)
        if arr.shape[0] < 2 or arr.shape[1] < 2 or np.any(arr < 0) or arr.sum() <= 0:
            return {"status": "not_run", "reason": "Contingency table must be at least 2×2 with non-negative counts."}
        chi2, p, dof, expected = stats.chi2_contingency(arr, correction=False)
        n = arr.sum()
        k = min(arr.shape) - 1
        v = math.sqrt(chi2 / (n * k)) if n * k > 0 else None
        small = float(np.mean(expected < 5))
        return {"status": "ok", "test": "Pearson chi-square test of independence", "statistic_name": "χ²",
                "statistic": float(chi2), "df": int(dof), "p_value": float(p), "n": int(n),
                "effect_size_name": "Cramér's V", "effect_size": float(v) if v is not None else None,
                "assumption_note": f"{small*100:.1f}% of expected cell counts are <5." + (" Cochran's rule is not met; interpret the asymptotic p-value cautiously." if small > 0.2 else ""),
                "expected_min": float(expected.min())}
    except Exception as exc:
        return {"status": "error", "reason": f"{type(exc).__name__}: {exc}"}


def correlation(x: Iterable[Any], y: Iterable[Any], method: str = "pearson") -> dict[str, Any]:
    a = pd.to_numeric(pd.Series(list(x)), errors="coerce")
    b = pd.to_numeric(pd.Series(list(y)), errors="coerce")
    ok = a.notna() & b.notna()
    a, b = a[ok].astype(float), b[ok].astype(float)
    n = int(ok.sum())
    method = method.lower()
    out: dict[str, Any] = {"method": method, "n": n}
    if n < 3 or a.nunique() < 2 or b.nunique() < 2:
        out.update({"status": "not_run", "reason": "Need at least 3 complete pairs and variation in both variables."})
        return out
    try:
        if method == "pearson":
            r, p = stats.pearsonr(a, b)
            out.update({"status": "ok", "statistic_name": "Pearson r", "statistic": float(r), "p_value": float(p), "r_squared": float(r * r)})
        elif method == "spearman":
            r, p = stats.spearmanr(a, b)
            out.update({"status": "ok", "statistic_name": "Spearman ρ", "statistic": float(r), "p_value": float(p), "r_squared": float(r * r)})
        elif method == "kendall":
            r, p = stats.kendalltau(a, b)
            out.update({"status": "ok", "statistic_name": "Kendall τ", "statistic": float(r), "p_value": float(p)})
        else:
            return {"status": "not_run", "reason": f"Unknown correlation method '{method}'."}
    except Exception as exc:
        return {**out, "status": "error", "reason": f"{type(exc).__name__}: {exc}"}
    out["two_sided"] = True
    out["interpretation_note"] = "Correlation quantifies linear/monotonic association only; it does not establish causation."
    return out


def correlation_matrix(df: pd.DataFrame, columns: Sequence[str], method: str = "pearson") -> dict[str, Any]:
    cols = list(columns)
    r = pd.DataFrame(np.nan, index=cols, columns=cols, dtype=float)
    nmin, nmax = 10**18, 0
    for i, a in enumerate(cols):
        for j, b in enumerate(cols):
            if j < i:
                r.iloc[i, j] = r.iloc[j, i]
                continue
            x = pd.to_numeric(df[a], errors="coerce").astype(float)
            y = pd.to_numeric(df[b], errors="coerce").astype(float)
            ok = x.notna() & y.notna()
            n = int(ok.sum())
            nmin, nmax = min(nmin, n), max(nmax, n)
            if i == j:
                r.iloc[i, j] = 1.0 if n > 0 else np.nan
            elif n >= 3 and x[ok].nunique() > 1 and y[ok].nunique() > 1:
                try:
                    if method == "spearman":
                        r.iloc[i, j] = float(stats.spearmanr(x[ok], y[ok]).statistic)
                    else:
                        r.iloc[i, j] = float(stats.pearsonr(x[ok], y[ok])[0])
                except Exception:
                    r.iloc[i, j] = np.nan
    return {"matrix": r, "method": method, "pairwise_n_min": int(nmin) if cols else 0, "pairwise_n_max": int(nmax), "pairwise_complete": True}


def ols_fit(x: Iterable[Any], y: Iterable[Any]) -> dict[str, Any]:
    """Ordinary least-squares simple regression with mean-response confidence band inputs."""
    xv = pd.to_numeric(pd.Series(list(x)), errors="coerce")
    yv = pd.to_numeric(pd.Series(list(y)), errors="coerce")
    ok = xv.notna() & yv.notna()
    xa, ya = xv[ok].to_numpy(float), yv[ok].to_numpy(float)
    n = int(xa.size)
    out: dict[str, Any] = {"model": "y = intercept + slope * x (ordinary least squares)", "n": n}
    if n < 3 or np.ptp(xa) == 0:
        out.update({"status": "not_run", "reason": "Need at least 3 complete pairs with variation in x."})
        return out
    try:
        lr = stats.linregress(xa, ya)
        slope, intercept = float(lr.slope), float(lr.intercept)
        fit = intercept + slope * xa
        resid = ya - fit
        sse = float(np.sum(resid ** 2))
        sst = float(np.sum((ya - np.mean(ya)) ** 2))
        r2 = 1.0 - sse / sst if sst > 0 else float("nan")
        df_resid = n - 2
        mse = sse / df_resid if df_resid > 0 else float("nan")
        xbar = float(np.mean(xa))
        sxx = float(np.sum((xa - xbar) ** 2))
        tcrit = float(stats.t.ppf(0.975, df_resid)) if df_resid > 0 else float("nan")
        out.update({
            "status": "ok", "slope": slope, "intercept": intercept,
            "slope_stderr": float(lr.stderr) if lr.stderr is not None and math.isfinite(float(lr.stderr)) else None,
            "intercept_stderr": float(lr.intercept_stderr) if lr.intercept_stderr is not None and math.isfinite(float(lr.intercept_stderr)) else None,
            "slope_ci95": [slope - tcrit * float(lr.stderr), slope + tcrit * float(lr.stderr)] if lr.stderr is not None and math.isfinite(float(lr.stderr)) else None,
            "intercept_ci95": [intercept - tcrit * float(lr.intercept_stderr), intercept + tcrit * float(lr.intercept_stderr)] if lr.intercept_stderr is not None and math.isfinite(float(lr.intercept_stderr)) else None,
            "r": float(lr.rvalue), "r_squared": float(r2), "adjusted_r_squared": float(1 - (1 - r2) * (n - 1) / df_resid) if df_resid > 0 and math.isfinite(r2) else None,
            "p_value_slope": float(lr.pvalue), "df_resid": int(df_resid), "sse": sse, "sst": sst, "mse": float(mse),
            "residual_sd": float(math.sqrt(mse)) if math.isfinite(float(mse)) else None,
            "tcrit": tcrit, "xbar": xbar, "sxx": sxx, "x_min": float(xa.min()), "x_max": float(xa.max()),
            "ci_mean": "95% confidence interval of the fitted mean response: ŷ ± t(0.975,n−2)·s·sqrt(1/n + (x−x̄)²/Sxx)",
            "assumption_note": "Simple OLS describes a linear association in the observed range; it does not establish causation, rule out confounding, or justify extrapolation beyond x_min–x_max.",
        })
    except Exception as exc:
        out.update({"status": "error", "reason": f"{type(exc).__name__}: {exc}"})
    return out


def regression_band(fit: dict[str, Any], x_grid: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    yhat = fit["intercept"] + fit["slope"] * x_grid
    half = fit["tcrit"] * math.sqrt(fit["mse"]) * np.sqrt(1.0 / fit["n"] + (x_grid - fit["xbar"]) ** 2 / fit["sxx"])
    return yhat, yhat - half, yhat + half
