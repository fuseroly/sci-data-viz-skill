#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Data I/O, profiling and reproducibility helpers for the sci-data-viz skill.

This module deliberately uses only numpy/pandas/scipy (plus matplotlib in the
renderer).  It never edits an input file: every transformation is recorded and
written to the work/output directory.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import re
import sqlite3
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote

import numpy as np
import pandas as pd

SKILL_VERSION = "1.0.0"
RANDOM_SEED = 20261218
DATA_EXTS = {".csv", ".tsv", ".tab", ".txt", ".xlsx", ".xls", ".json", ".db", ".sqlite", ".sqlite3", ".parquet"}
FIGURE_EXTS = {".png", ".pdf", ".svg"}
HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent


# --------------------------------------------------------------------------
# Small utilities
# --------------------------------------------------------------------------
def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: str | os.PathLike) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def clean_json(obj: Any) -> Any:
    """Recursively convert numpy/pandas scalars and non-finite floats to JSON-safe values."""
    if obj is None or isinstance(obj, (str, bool)):
        return obj
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        v = float(obj)
        return v if math.isfinite(v) else None
    if isinstance(obj, (np.ndarray,)):
        return [clean_json(x) for x in obj.tolist()]
    if isinstance(obj, (pd.Timestamp, datetime)):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): clean_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [clean_json(x) for x in obj]
    if pd.isna(obj):
        return None
    return obj


def write_json(path: str | os.PathLike, obj: Any) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(clean_json(obj), fh, ensure_ascii=False, indent=2, allow_nan=False)
        fh.write("\n")


def read_json(path: str | os.PathLike) -> Any:
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def norm(s: Any) -> str:
    """ASCII-folded, alphanumeric-only key used for fuzzy header matching."""
    text = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def safe_float(x: Any) -> float | None:
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except Exception:
        return None


def fmt_num(v: Any, digits: int = 3) -> str:
    """Compact human-readable number for captions and annotations."""
    v = safe_float(v)
    if v is None:
        return "NA"
    if v == 0:
        return "0"
    av = abs(v)
    if av >= 1e5 or av < 1e-3:
        return f"{v:.{max(1, digits-1)}e}"
    return f"{v:.{digits}g}"


def fmt_p(p: Any) -> str:
    p = safe_float(p)
    if p is None:
        return "NA"
    if p < 1e-4:
        return f"{p:.2e}"
    if p < 0.001:
        return f"{p:.2e}"
    return f"{p:.4f}".rstrip("0").rstrip(".")


def package_versions() -> dict[str, str]:
    out: dict[str, str] = {"python": sys.version.split()[0], "platform": platform.platform()}
    for name in ("numpy", "pandas", "scipy", "matplotlib", "PIL", "openpyxl", "pypdf"):
        try:
            mod = __import__(name)
            out[name] = str(getattr(mod, "__version__", "installed"))
        except Exception:
            out[name] = "not installed"
    return out


# --------------------------------------------------------------------------
# Optional cosmetic vocabulary for the three public UCI snapshots
# --------------------------------------------------------------------------
_HINTS_FALLBACK: dict[str, Any] = {
    "note": "Cosmetic label hints only. They never change values and are used only when the column fingerprint matches.",
    "families": {
        "concrete": {
            "required_any": ["cement", "compressivestrength"],
            "columns": {
                "cement": {"label": "Cement content", "unit": "kg/m³"},
                "blastfurnaceslag": {"label": "Blast-furnace slag", "unit": "kg/m³"},
                "flyash": {"label": "Fly ash", "unit": "kg/m³"},
                "water": {"label": "Water", "unit": "kg/m³"},
                "superplasticizer": {"label": "Superplasticizer", "unit": "kg/m³"},
                "coarseaggregate": {"label": "Coarse aggregate", "unit": "kg/m³"},
                "fineaggregate": {"label": "Fine aggregate", "unit": "kg/m³"},
                "age": {"label": "Age", "unit": "days"},
                "compressivestrength": {"label": "Compressive strength", "unit": "MPa"},
            },
        },
        "iris": {
            "required_any": ["sepallength", "petallength"],
            "columns": {
                "sepallength": {"label": "Sepal length", "unit": "cm"},
                "sepalwidth": {"label": "Sepal width", "unit": "cm"},
                "petallength": {"label": "Petal length", "unit": "cm"},
                "petalwidth": {"label": "Petal width", "unit": "cm"},
                "species": {"label": "Species", "unit": ""},
            },
        },
        "wine": {
            "required_any": ["flavanoids", "malicacid", "od280"],
            "columns": {
                "class": {"label": "Cultivar class", "unit": ""},
                "cultivar": {"label": "Cultivar class", "unit": ""},
                "alcohol": {"label": "Alcohol", "unit": ""},
                "malicacid": {"label": "Malic acid", "unit": ""},
                "ash": {"label": "Ash", "unit": ""},
                "alcalinityofash": {"label": "Ash alkalinity", "unit": ""},
                "magnesium": {"label": "Magnesium", "unit": ""},
                "totalphenols": {"label": "Total phenols", "unit": ""},
                "flavanoids": {"label": "Flavanoids", "unit": ""},
                "nonflavanoidphenols": {"label": "Non-flavanoid phenols", "unit": ""},
                "proanthocyanins": {"label": "Proanthocyanins", "unit": ""},
                "colorintensity": {"label": "Color intensity", "unit": ""},
                "hue": {"label": "Hue", "unit": ""},
                "od280od315ofdilutedwines": {"label": "OD280/OD315", "unit": ""},
                "od280od315": {"label": "OD280/OD315", "unit": ""},
                "proline": {"label": "Proline", "unit": ""},
            },
        },
    },
}


def load_label_hints() -> dict[str, Any]:
    p = SKILL_DIR / "references" / "dataset_hints.json"
    if p.exists():
        try:
            return read_json(p)
        except Exception:
            pass
    return _HINTS_FALLBACK


def label_hints_for_columns(columns: Iterable[Any]) -> tuple[dict[str, dict[str, str]], str | None]:
    """Return {original_column: {label, unit}} only for high-confidence matches."""
    cols = list(columns)
    nz = {c: norm(c) for c in cols}
    hints = load_label_hints()
    fams = hints.get("families", {})
    chosen: str | None = None
    for fam, spec in fams.items():
        req = spec.get("required_any", [])
        if req and sum(any(tok in z for z in nz.values()) for tok in req) < min(2, len(req)):
            continue
        # iris needs >=3 iris-like fields; wine needs >=4 wine-like fields; concrete >=1
        keys = spec.get("columns", {})
        hits = 0
        for z in nz.values():
            for key in keys:
                if z == key or (len(key) >= 5 and key in z):
                    hits += 1
                    break
        need = {"concrete": 2, "iris": 3, "wine": 4}.get(fam, 1)
        if hits >= need:
            chosen = fam
            break
    if not chosen:
        return {}, None
    out: dict[str, dict[str, str]] = {}
    table = fams[chosen]["columns"]
    for c in cols:
        z = nz[c]
        best = None
        for key, meta in table.items():
            if z == key or (len(key) >= 5 and key in z):
                if best is None or len(key) > len(best[0]):
                    best = (key, meta)
        if best:
            out[c] = dict(best[1])
    return out, chosen


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------
class DataLoadError(RuntimeError):
    pass


def _sqlite_uri(path: Path) -> str:
    return "file:" + quote(str(path.resolve()).replace("\\", "/"), safe="/:") + "?mode=ro"


def list_sqlite_tables(path: str | os.PathLike) -> list[dict[str, Any]]:
    p = Path(path).resolve()
    if not p.exists():
        raise DataLoadError(f"SQLite file not found: {p}")
    con = sqlite3.connect(_sqlite_uri(p), uri=True)
    try:
        rows = con.execute(
            "SELECT name, type FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        out = []
        for name, typ in rows:
            q = '"' + str(name).replace('"', '""') + '"'
            try:
                count = int(con.execute(f"SELECT COUNT(*) FROM {q}").fetchone()[0])
            except Exception:
                count = None
            try:
                cols = [r[1] for r in con.execute(f"PRAGMA table_info({q})").fetchall()]
            except Exception:
                cols = []
            out.append({"name": name, "type": typ, "rows": count, "columns": cols})
        return out
    finally:
        con.close()


def _read_delimited(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    errors = []
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            if path.suffix.lower() == ".tsv" or path.suffix.lower() == ".tab":
                sep = "\t"
            else:
                # Sniff the first line; fall back to comma / semicolon.
                sample = path.read_text(encoding=enc, errors="replace")[:8192]
                sep = ","
                try:
                    import csv as _csv
                    dial = _csv.Sniffer().sniff(sample, delimiters=",;\t|")
                    sep = dial.delimiter
                except Exception:
                    if sample.count(";") > sample.count(",") and sample.count(";") > sample.count("\t"):
                        sep = ";"
            df = pd.read_csv(path, sep=sep, encoding=enc)
            return df, {"format": "delimited", "encoding": enc, "delimiter": sep}
        except Exception as e:  # try next encoding
            errors.append(f"{enc}: {e}")
    raise DataLoadError("Could not read delimited file. " + " | ".join(errors))


def load_data(
    path: str | os.PathLike | None = None,
    *,
    table: str | None = None,
    sql: str | None = None,
    sheet: Any = None,
    inline_records: list[dict[str, Any]] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load a table read-only and return (DataFrame, provenance metadata)."""
    meta: dict[str, Any] = {"loaded_at": now_utc()}
    if inline_records is not None:
        df = pd.DataFrame(inline_records)
        meta.update({"format": "inline_json_records", "rows": int(len(df)), "columns": int(df.shape[1])})
        return df, meta
    if path is None:
        raise DataLoadError("No data path supplied.")
    p = Path(path).expanduser().resolve()
    if not p.exists():
        raise DataLoadError(f"Data path not found: {p}")
    meta.update({"path": str(p), "sha256": sha256_file(p), "bytes": p.stat().st_size})
    ext = p.suffix.lower()
    if ext in {".db", ".sqlite", ".sqlite3"}:
        tables = list_sqlite_tables(p)
        meta["tables"] = tables
        meta["format"] = "sqlite"
        con = sqlite3.connect(_sqlite_uri(p), uri=True)
        try:
            con.execute("PRAGMA query_only = ON")
            if sql:
                stripped = re.sub(r"/\*.*?\*/", "", sql, flags=re.S).strip()
                stripped = re.sub(r"--[^\n]*", "", stripped).strip()
                if not re.match(r"^(select|with)\b", stripped, flags=re.I):
                    raise DataLoadError("Read-only guard: only SELECT or WITH queries are allowed.")
                if ";" in stripped.rstrip(";"):
                    raise DataLoadError("Read-only guard: submit exactly one statement (no stacked SQL).")
                df = pd.read_sql_query(sql, con)
                meta.update({"format": "sqlite_query", "sql": sql, "table": None})
            else:
                if table is None:
                    if not tables:
                        raise DataLoadError("SQLite database contains no tables/views.")
                    # Prefer the largest table.  The agent can override with --table or --sql.
                    table = max(tables, key=lambda t: (t.get("rows") or 0))["name"]
                q = '"' + str(table).replace('"', '""') + '"'
                df = pd.read_sql_query(f"SELECT * FROM {q}", con)
                meta.update({"format": "sqlite_table", "table": table, "sql": f"SELECT * FROM {q}"})
        finally:
            con.close()
        meta.update({"rows": int(len(df)), "columns": int(df.shape[1])})
        return df, meta
    if sql or table:
        raise DataLoadError("--sql/--table are only valid for SQLite database inputs.")
    if ext in {".csv", ".tsv", ".tab", ".txt"}:
        df, info = _read_delimited(p)
        meta.update(info)
    elif ext in {".xlsx", ".xls"}:
        df = pd.read_excel(p, sheet_name=sheet if sheet is not None else 0)
        meta["format"] = f"excel:{ext}"
        meta["sheet"] = sheet if sheet is not None else 0
    elif ext == ".json":
        obj = read_json(p)
        if isinstance(obj, list):
            df = pd.DataFrame(obj)
        elif isinstance(obj, dict):
            # common wrappers: {"data": [...]} / {"records": [...]} / {"rows": [...]}
            for k in ("data", "records", "rows", "items", "observations"):
                if isinstance(obj.get(k), list):
                    df = pd.DataFrame(obj[k])
                    break
            else:
                df = pd.json_normalize(obj)
        else:
            raise DataLoadError("JSON input is not a table-like list/dict.")
        meta["format"] = "json"
    elif ext == ".parquet":
        try:
            df = pd.read_parquet(p)
        except Exception as e:
            raise DataLoadError(f"Parquet requires pyarrow/fastparquet: {e}")
        meta["format"] = "parquet"
    else:
        raise DataLoadError(f"Unsupported data extension '{ext}'. Supported: {sorted(DATA_EXTS)}")
    # Drop completely unnamed trailing columns produced by trailing delimiters.
    unnamed = [c for c in df.columns if str(c).startswith("Unnamed:")]
    if unnamed:
        nonempty = [c for c in unnamed if df[c].notna().any()]
        empty = [c for c in unnamed if c not in nonempty]
        if empty:
            df = df.drop(columns=empty)
        meta["dropped_empty_unnamed_columns"] = [str(c) for c in empty]
        if nonempty:
            meta["warning_unnamed_columns_with_data"] = [str(c) for c in nonempty]
    df.columns = [str(c).strip() for c in df.columns]
    meta.update({"rows": int(len(df)), "columns": int(df.shape[1])})
    return df, meta


# --------------------------------------------------------------------------
# Profiling
# --------------------------------------------------------------------------
_ID_RE = re.compile(r"^(id|index|idx|row|rowid|rownumber|no|number|unnamed.*|.*[_ ]id|subject|sample|patient|participant|specimen)$", re.I)
_DATETIME_RE = re.compile(r"(date|time|datetime|timestamp|created|updated|year|month|day|日期|时间|年月|年份|月份)", re.I)


def _describe_numeric(x: pd.Series) -> dict[str, Any]:
    a = pd.to_numeric(x, errors="coerce").astype(float)
    a = a[np.isfinite(a)]
    n = int(a.size)
    if n == 0:
        return {"n_finite": 0}
    sd = float(a.std(ddof=1)) if n > 1 else None
    q1 = float(a.quantile(0.25))
    q3 = float(a.quantile(0.75))
    iqr = q3 - q1
    lo = q1 - 1.5 * iqr
    hi = q3 + 1.5 * iqr
    out = {
        "n_finite": n,
        "mean": float(a.mean()),
        "sd": sd,
        "median": float(a.median()),
        "q1": q1,
        "q3": q3,
        "iqr": float(iqr),
        "min": float(a.min()),
        "max": float(a.max()),
        "range": float(a.max() - a.min()),
        "skew": float(a.skew()) if n > 2 else None,
        "iqr_outlier_count": int(((a < lo) | (a > hi)).sum()),
        "iqr_fences": [float(lo), float(hi)],
    }
    if sd and sd > 0:
        out["zero_count"] = int((a == 0).sum())
        out["negative_count"] = int((a < 0).sum())
    return out


def profile_dataframe(df: pd.DataFrame, *, name: str = "dataset", source: dict[str, Any] | None = None) -> dict[str, Any]:
    n = int(len(df))
    hints, family = label_hints_for_columns(df.columns)
    cols: list[dict[str, Any]] = []
    for c in df.columns:
        s = df[c]
        missing = int(s.isna().sum())
        nonnull = s.dropna()
        unique = int(nonnull.nunique())
        dtype = str(s.dtype)
        is_num = bool(pd.api.types.is_numeric_dtype(s)) and not bool(pd.api.types.is_bool_dtype(s))
        is_dt = bool(pd.api.types.is_datetime64_any_dtype(s))
        coerced_numeric = 0
        # Mixed-type numeric-looking text: report it, never rewrite in place.
        if not is_num and not is_dt and unique > 0:
            conv = pd.to_numeric(nonnull.astype(str).str.strip(), errors="coerce")
            ok = int(conv.notna().sum())
            if ok >= max(1, int(0.95 * len(nonnull))):
                coerced_numeric = int(len(nonnull) - ok)
                is_num = True
                dtype_effective = "numeric_coerced"
            else:
                dtype_effective = dtype
        else:
            dtype_effective = dtype
        if not is_dt and not is_num and _DATETIME_RE.search(str(c)) and unique > 0:
            try:
                parsed = pd.to_datetime(nonnull, errors="coerce")
                if parsed.notna().mean() >= 0.9:
                    is_dt = True
                    dtype_effective = "datetime_inferred"
            except Exception:
                pass
        identifier = bool(_ID_RE.match(str(c))) or bool(n > 20 and unique == n and is_num and str(c).lower() in {"id", "index", "index_"})
        info: dict[str, Any] = {
            "name": str(c),
            "dtype": dtype,
            "effective_type": dtype_effective,
            "missing": missing,
            "missing_pct": round(100.0 * missing / n, 3) if n else 0.0,
            "n_unique": unique,
            "identifier_like": identifier,
        }
        if str(c) in hints:
            info["label_hint"] = hints[str(c)].get("label")
            info["unit_hint"] = hints[str(c)].get("unit", "")
        if unique == 0:
            info["role"] = "empty"
        elif is_dt:
            dt = pd.to_datetime(s, errors="coerce").dropna()
            info["role"] = "datetime"
            if len(dt):
                info["range"] = [dt.min().isoformat(), dt.max().isoformat()]
        elif is_num:
            numdesc = _describe_numeric(s)
            info["numeric"] = numdesc
            info["coerced_non_numeric_count"] = coerced_numeric
            if coerced_numeric:
                info["quality_flag"] = "numeric_column_contains_unparseable_tokens"
            if identifier:
                info["role"] = "identifier"
            elif unique <= 1:
                info["role"] = "constant"
            elif unique <= min(20, max(2, int(0.10 * max(n, 1)))) and float(numdesc.get("iqr", 0) or 0) >= 0 and (
                float(numdesc.get("min", 0) or 0) >= 0
                and all(abs(float(v) - round(float(v))) < 1e-9 for v in nonnull.drop_duplicates().head(20).astype(float))
            ):
                info["role"] = "numeric_discrete"   # e.g. class codes, Age in days if few values
            else:
                info["role"] = "numeric_continuous"
        else:
            info["role"] = "text_high_cardinality" if unique > max(50, int(0.5 * max(n, 1))) else "categorical"
            vc = nonnull.astype(str).value_counts().head(12)
            info["top_values"] = [{"value": str(k), "count": int(v)} for k, v in vc.items()]
            if info["role"] == "categorical":
                info["levels"] = [str(k) for k in nonnull.astype(str).drop_duplicates().tolist()[:50]]
                if unique <= 12:
                    info["counts"] = {str(k): int(v) for k, v in nonnull.astype(str).value_counts().sort_index().items()}
        if missing:
            info.setdefault("quality_flags", []).append("missing_values")
        if unique <= 1 and n > 0:
            info.setdefault("quality_flags", []).append("constant_or_empty")
        cols.append(info)

    roles: dict[str, list[str]] = {}
    for c in cols:
        roles.setdefault(c["role"], []).append(c["name"])
    dup = int(df.duplicated().sum()) if n else 0
    dup_all = int(df.duplicated(keep=False).sum()) if dup else 0
    quality: list[str] = []
    if dup:
        quality.append(f"{dup} exact duplicate row(s) detected (kept by default; review before dropping).")
    miss_cols = [c["name"] for c in cols if c["missing"]]
    if miss_cols:
        quality.append(f"Missing values in {len(miss_cols)} column(s): {', '.join(miss_cols[:8])}.")
    out = {
        "dataset": name,
        "profile_version": "1.0",
        "created_at": now_utc(),
        "rows": n,
        "columns": int(df.shape[1]),
        "complete_rows": int(df.dropna().shape[0]),
        "rows_with_any_missing": int(df.isna().any(axis=1).sum()),
        "exact_duplicate_rows": dup,
        "rows_involved_in_duplicates": dup_all,
        "memory_bytes": int(df.memory_usage(deep=True).sum()),
        "inferred_family_hint": family,
        "hint_note": "Family/column labels are cosmetic hints from a bundled glossary, not a substitute for the case data dictionary.",
        "column_profiles": cols,
        "roles": roles,
        "quality_notes": quality,
        "cleaning_policy": {
            "drop_duplicates": False,
            "impute": False,
            "drop_outliers": False,
            "rows_dropped": 0,
            "values_modified": 0,
            "note": "Profiling is read-only. Plotting drops a row only pairwise when a variable required by that plot is missing; this is counted in figure metadata.",
        },
        "source": source or {},
    }
    return out


def profile_to_markdown(profile: dict[str, Any]) -> str:
    lines = [f"# Data profile — {profile.get('dataset')}", ""]
    lines.append(f"- Rows: **{profile['rows']}**; columns: **{profile['columns']}**; complete rows: **{profile['complete_rows']}**")
    lines.append(f"- Exact duplicate rows: **{profile['exact_duplicate_rows']}** (retained; review only)")
    lines.append(f"- Inferred family hint: `{profile.get('inferred_family_hint')}` (cosmetic only)")
    lines.append("")
    lines.append("| Column | Role | Missing | Unique | Summary |")
    lines.append("|---|---|---:|---:|---|")
    for c in profile["column_profiles"]:
        if c["role"] in {"numeric_continuous", "numeric_discrete", "identifier", "constant"} and c.get("numeric"):
            nd = c["numeric"]
            if nd.get("n_finite", 0):
                summ = f"mean={fmt_num(nd.get('mean'))}, SD={fmt_num(nd.get('sd'))}, median={fmt_num(nd.get('median'))}, IQR=[{fmt_num(nd.get('q1'))}, {fmt_num(nd.get('q3'))}], range=[{fmt_num(nd.get('min'))}, {fmt_num(nd.get('max'))}]"
                if nd.get("iqr_outlier_count"):
                    summ += f"; IQR outliers={nd['iqr_outlier_count']} (retained)"
            else:
                summ = "no finite numeric values"
        elif c.get("levels") is not None:
            summ = "levels: " + ", ".join(c["levels"][:12]) + (" …" if len(c["levels"]) > 12 else "")
        elif c.get("top_values"):
            summ = "; ".join(f"{t['value']}={t['count']}" for t in c["top_values"][:5]) + (" …" if c["n_unique"] > 5 else "")
        else:
            summ = ""
        lines.append(f"| `{c['name']}` | {c['role']} | {c['missing']} ({c['missing_pct']}%) | {c['n_unique']} | {summ} |")
    lines.append("")
    lines.append("## Quality notes")
    for q in profile.get("quality_notes", []):
        lines.append(f"- {q}")
    if not profile.get("quality_notes"):
        lines.append("- No missing values, duplicates or empty columns detected by exact checks.")
    lines.append("")
    lines.append("## Cleaning policy applied")
    lines.append("No value was imputed, changed or silently removed. No outlier was deleted; IQR outlier counts are diagnostic only. Missingness exclusions are pairwise per figure and recorded in that figure's metadata.")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Statistical helpers (used by renderer and for summary evidence)
# --------------------------------------------------------------------------
def numeric_series(df: pd.DataFrame, col: str) -> pd.Series:
    return pd.to_numeric(df[col], errors="coerce").astype(float)


def batch_summary(df: pd.DataFrame, profile: dict[str, Any]) -> dict[str, Any]:
    """Audit-friendly descriptive summary of every usable column."""
    out: dict[str, Any] = {"generated_at": now_utc(), "rows_total": int(len(df)), "columns": {}}
    for c in profile["column_profiles"]:
        name = c["name"]
        entry: dict[str, Any] = {"role": c["role"], "missing": c["missing"]}
        if c["role"] in {"numeric_continuous", "numeric_discrete"}:
            a = numeric_series(df, name).dropna()
            n = int(a.size)
            sd = float(a.std(ddof=1)) if n > 1 else None
            se = sd / math.sqrt(n) if sd is not None and n > 0 else None
            ci = None
            if se is not None and n > 1:
                try:
                    from scipy import stats as _st
                    ci = [float(a.mean() - _st.t.ppf(0.975, n - 1) * se), float(a.mean() + _st.t.ppf(0.975, n - 1) * se)]
                except Exception:
                    ci = None
            entry.update({
                "n": n, "mean": float(a.mean()) if n else None, "sd": sd, "se": se, "ci95_mean": ci,
                "median": float(a.median()) if n else None, "q1": float(a.quantile(0.25)) if n else None,
                "q3": float(a.quantile(0.75)) if n else None, "iqr": float(a.quantile(0.75) - a.quantile(0.25)) if n else None,
                "min": float(a.min()) if n else None, "max": float(a.max()) if n else None,
            })
        elif c["role"] in {"categorical", "numeric_discrete"} and c.get("counts") is not None:
            entry["counts"] = c.get("counts")
        elif c["role"] == "categorical":
            entry["counts"] = {str(k): int(v) for k, v in df[name].astype(str).value_counts().items()}
        out["columns"][name] = entry
    return out


if __name__ == "__main__":
    # Tiny self-check when invoked directly.
    print(json.dumps({"skill_dir": str(SKILL_DIR), "versions": package_versions()}, ensure_ascii=False, indent=2))
