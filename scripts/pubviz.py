#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pubviz — one executable entry point for the sci-data-viz skill.

Commands
--------
doctor     check the scientific Python stack and font availability
inspect    read /input/case.json + task.md, discover data/contract/images
profile    read-only data profiling (missingness, duplicates, outliers, roles)
recommend  intent -> chart-selection plan from a saved profile
render     render an explicit declarative figure specification
auto       profile + plan + render + QA + result.json (honest baseline)
qa         structural/export/caption QA for a rendered output directory
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import sys
import traceback
from collections import OrderedDict
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

from viz_data import (
    DATA_EXTS, RANDOM_SEED, SKILL_DIR, SKILL_VERSION, DataLoadError, batch_summary, clean_json,
    fmt_num, fmt_p, label_hints_for_columns, list_sqlite_tables, load_data, norm, now_utc,
    package_versions, profile_dataframe, profile_to_markdown, read_json, sha256_file, write_json,
)
from viz_render import DEFAULT_STYLE, OKABE_ITO, SUPPORTED_CHARTS, render_figure, save_captions_md
from viz_qa import qa_output
from viz_stats import correlation, test_groups


# --------------------------------------------------------------------------
# Case / input discovery
# --------------------------------------------------------------------------
def _flatten_strings(obj: Any, skip_keys: Iterable[str] = ()) -> list[str]:
    out: list[str] = []

    def walk(x: Any) -> None:
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, dict):
            for k, v in x.items():
                if str(k).lower() in skip_keys:
                    continue
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)

    walk(obj)
    return out


def _flatten_pathlike(obj: Any) -> list[str]:
    """Collect values that look like file paths or bare filenames with a known extension."""
    out: list[str] = []
    exts = "|".join(sorted((e.lstrip(".") for e in DATA_EXTS), key=len, reverse=True))
    pat = re.compile(r".+\.(?:" + exts + r")$", re.I)

    def walk(x: Any, key: str = "") -> None:
        if isinstance(x, str):
            s = x.strip().strip('"\'')
            if not s or s.startswith(("http://", "https://", "data:", "/app/output")):
                return
            if pat.match(s) or (key.lower() in {"path", "file", "filename", "filepath", "data_path", "database"} and len(s) < 400 and "\n" not in s):
                out.append(s)
        elif isinstance(x, dict):
            for k, v in x.items():
                walk(v, str(k))
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v, key)

    walk(obj)
    return out


def _resolve_existing(candidate: str, base: Path, extra_roots: Iterable[Path] = ()) -> Path | None:
    s = candidate.strip().strip('"\'')
    p = Path(s).expanduser()
    tries: list[Path] = []
    if p.is_absolute():
        tries.append(p)
    else:
        tries += [base / p, base / "data" / p, base.parent / p, Path.cwd() / p, Path("/input") / p]
        tries += [root / p for root in extra_roots]
    # normalize without requiring existence of intermediate '..'
    for t in tries:
        try:
            if t.exists() and t.is_file():
                return t.resolve()
        except OSError:
            continue
    return None


def _find_inline_records(obj: Any) -> list[dict[str, Any]] | None:
    keys = {"records", "rows", "observations", "data", "dataset", "table_data"}
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in keys and isinstance(v, list) and len(v) > 0 and all(isinstance(r, dict) for r in v):
                return v
        for v in obj.values():
            r = _find_inline_records(v)
            if r:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_inline_records(v)
            if r:
                return r
    return None


def _extract_contract(case: Any) -> Any:
    if not isinstance(case, dict):
        return None
    for k in ("output_contract", "outputs_contract", "contract", "required_outputs", "outputs", "expected_outputs", "deliverables"):
        if k in case and case[k] not in (None, "", [], {}):
            return case[k]
    # common nesting: task/input/output specs
    for parent in ("output", "expected", "verification", "grading", "task"):
        sub = case.get(parent)
        if isinstance(sub, dict):
            for k in ("contract", "output_contract", "required_outputs", "outputs"):
                if k in sub and sub[k] not in (None, "", [], {}):
                    return sub[k]
    return None


def _extract_case_id(case: Any, fallback: str) -> str:
    if isinstance(case, dict):
        for k in ("case_id", "caseId", "instance_id", "uid", "id", "name", "title"):
            v = case.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                return str(v).strip()
        for parent in ("meta", "metadata", "input", "case"):
            sub = case.get(parent)
            if isinstance(sub, dict):
                got = _extract_case_id(sub, "")
                if got:
                    return got
    return fallback


_OUTPUT_MENTION_RE = re.compile(r"(?<![\w/])(?:\.?/?(?:app/)?output/)?([A-Za-z0-9_\-][A-Za-z0-9_\-./]*\.(?:png|pdf|svg|json|csv|md|txt|tsv|xlsx))", re.I)


def _explicit_output_mentions(text: str) -> list[str]:
    found: list[str] = []
    for m in _OUTPUT_MENTION_RE.finditer(text or ""):
        s = m.group(1).strip("./")
        # avoid version numbers / URLs / things that are obviously inputs
        if s.lower() in {"task.md", "case.json", "config.json", "result.json", "results.json"} or s.lower().endswith(("environment/resources.yaml",)):
            continue
        if s.lower().startswith(("http", "www.")):
            continue
        if s not in found:
            found.append(s)
    return found


def inspect_case(input_path: str | os.PathLike, task_path: str | os.PathLike | None = None) -> dict[str, Any]:
    inp = Path(input_path).expanduser().resolve()
    brief: dict[str, Any] = {"inspected_at": now_utc(), "input_path": str(inp), "exists": inp.exists(), "notes": [], "warnings": []}
    case: Any = None
    if inp.exists():
        try:
            case = read_json(inp)
            brief["input_sha256"] = sha256_file(inp)
            brief["input_bytes"] = inp.stat().st_size
        except Exception as exc:
            brief["warnings"].append(f"Could not parse {inp.name} as JSON: {exc}")
    else:
        brief["warnings"].append(f"Input case file does not exist: {inp}")
    base = inp.parent if inp.exists() else Path("/input")
    # Locate task.md
    task_candidates: list[Path] = []
    if task_path:
        task_candidates.append(Path(task_path).expanduser())
    if isinstance(case, dict):
        for k in ("task_path", "task_file", "task_md", "instruction_path", "instructions_path"):
            v = case.get(k)
            if isinstance(v, str):
                task_candidates.append(Path(v))
                if not Path(v).is_absolute():
                    task_candidates.append(base / v)
    task_candidates += [base / "task.md", base / "TASK.md", Path("/input/task.md"), Path("/app/task.md")]
    task_file = next((p.resolve() for p in task_candidates if p.exists() and p.is_file()), None)
    task_text = ""
    if task_file:
        try:
            task_text = task_file.read_text(encoding="utf-8-sig", errors="replace")
        except Exception as exc:
            brief["warnings"].append(f"Could not read task file {task_file}: {exc}")
    else:
        brief["notes"].append("No task.md found next to case.json or at /input/task.md; only case.json metadata is available.")
    brief["task_path"] = str(task_file) if task_file else None
    brief["task_sha256"] = sha256_file(task_file) if task_file else None
    brief["case_id"] = _extract_case_id(case, inp.stem if inp.exists() else "unknown-case")
    # Title / question strings from case
    title = None
    question = None
    if isinstance(case, dict):
        for k in ("title", "title_zh", "name"):
            if isinstance(case.get(k), str) and case[k].strip():
                title = case[k].strip()
                break
        for k in ("question", "prompt", "task", "user_query", "query", "instruction", "description"):
            v = case.get(k)
            if isinstance(v, str) and v.strip():
                question = v.strip()
                break
    brief["title"] = title
    brief["question_in_case"] = question
    case_strings = _flatten_strings(case, skip_keys=("content", "task_md", "markdown")) if case is not None else []
    # Join task + case strings, but avoid dumping massive HTML/base64.
    joined = "\n".join([task_text] + [s for s in case_strings if len(s) < 5000])
    brief["task_text_chars"] = len(task_text)
    brief["_task_text_all"] = joined  # stripped before writing to disk
    # Resources declared in metadata
    resources = None
    if isinstance(case, dict):
        for k in ("resources", "provided_resources", "assets", "tools"):
            if k in case:
                resources = case[k]
                break
    brief["declared_resources"] = resources
    # Data files
    discovered: list[dict[str, Any]] = []
    seen: set[str] = set()
    for s in (_flatten_pathlike(case) if case is not None else []):
        p = _resolve_existing(s, base)
        if p and str(p) not in seen and p != inp and p.suffix.lower() in DATA_EXTS:
            # don't treat the output-contract JSON itself as data
            seen.add(str(p))
            discovered.append({"path": str(p), "name": p.name, "ext": p.suffix.lower(), "bytes": p.stat().st_size, "sha256": sha256_file(p), "discovery": "referenced_in_case_json"})
    # Scan input directory for data files (shallow, never output/work/log dirs)
    scan_roots = []
    for cand in [base, task_file.parent if task_file else None]:
        if cand and cand.exists() and cand.is_dir() and cand not in scan_roots:
            scan_roots.append(cand)
    skip_dirs = {"__pycache__", ".git", "node_modules", ".venv", "venv", "work", "output", "outputs", ".dsh", "logs"}
    if task_text or discovered or case is not None:
        for root in scan_roots:
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if not d.startswith(".") and d.lower() not in skip_dirs][:50]
                if Path(dirpath).resolve() != root.resolve() and len(Path(dirpath).resolve().relative_to(root.resolve()).parts) > 4:
                    dirnames[:] = []
                    continue
                for fn in filenames:
                    p = (Path(dirpath) / fn).resolve()
                    if p == inp or p.suffix.lower() not in DATA_EXTS:
                        continue
                    if fn.lower() in {"config.json", "case.json", "challenge.json", "task.json", "package.json"} or str(p) in seen:
                        continue
                    # Skip obvious metadata JSON; accept all tabular/data formats.
                    if p.suffix.lower() == ".json":
                        try:
                            obj = read_json(p)
                            if not (isinstance(obj, list) or (isinstance(obj, dict) and any(isinstance(obj.get(k), list) for k in ("data", "records", "rows", "observations")))):
                                continue
                        except Exception:
                            continue
                    seen.add(str(p))
                    discovered.append({"path": str(p), "name": p.name, "ext": p.suffix.lower(), "bytes": p.stat().st_size, "sha256": sha256_file(p), "discovery": "input_directory_scan"})
    brief["discovered_datasets"] = discovered
    inline = _find_inline_records(case)
    brief["inline_records_present"] = bool(inline)
    brief["inline_record_count"] = len(inline) if inline else 0
    brief["_inline_records"] = inline
    # Output contract and output mentions
    contract = _extract_contract(case)
    brief["output_contract"] = contract
    mentions = _explicit_output_mentions(task_text + "\n" + ("\n".join(case_strings) if case is not None else ""))
    if contract is not None:
        for s in _flatten_strings(contract):
            mentions += [x for x in _explicit_output_mentions(s) if x not in mentions]
    brief["explicit_output_mentions"] = list(dict.fromkeys(mentions))
    # Resource honesty notes
    if not discovered and not inline:
        brief["notes"].append("No readable dataset file was found in case.json references or the input directory. Do not invent data; report the missing material and request/await the official dataset.")
    if resources:
        url_resources = [r for r in (resources if isinstance(resources, list) else []) if isinstance(r, dict) and any(isinstance(v, str) and v.startswith("http") for v in r.values())]
        brief["resource_urls_in_metadata"] = len(url_resources)
        if not url_resources:
            brief["notes"].append("case.json declares resource kinds/names but no dataset download URL. Official cases are supplied at execution time under /input.")
    return brief


def brief_for_disk(brief: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in brief.items() if not k.startswith("_")}


def brief_to_markdown(brief: dict[str, Any]) -> str:
    lines = ["# Case brief (read-only inspection)", ""]
    lines.append(f"- Case ID: `{brief.get('case_id')}`")
    lines.append(f"- Input: `{brief.get('input_path')}`" + (f" (sha256 `{brief.get('input_sha256')}`)" if brief.get("input_sha256") else ""))
    lines.append(f"- Task file: `{brief.get('task_path')}`")
    lines.append(f"- Title: {brief.get('title') or '—'}")
    lines.append(f"- Task text characters: {brief.get('task_text_chars')}")
    lines.append(f"- Discovered datasets: {len(brief.get('discovered_datasets', []))}")
    for d in brief.get("discovered_datasets", []):
        lines.append(f"  - `{d['path']}` — {d['bytes']} bytes, sha256 `{d['sha256'][:16]}…`, via {d['discovery']}")
    if brief.get("inline_records_present"):
        lines.append(f"- Inline records in case.json: {brief.get('inline_record_count')}")
    lines.append(f"- Declared resources: `{json.dumps(brief.get('declared_resources'), ensure_ascii=False)}`")
    lines.append(f"- Output contract present: {brief.get('output_contract') is not None}")
    if brief.get("explicit_output_mentions"):
        lines.append("- Output file names mentioned in task/contract: " + ", ".join(f"`{x}`" for x in brief["explicit_output_mentions"]))
    lines.append("")
    if brief.get("notes"):
        lines.append("## Notes")
        lines += [f"- {n}" for n in brief["notes"]]
        lines.append("")
    if brief.get("warnings"):
        lines.append("## Warnings")
        lines += [f"- {w}" for w in brief["warnings"]]
        lines.append("")
    lines += ["## Next step", "Read task.md and the actual data dictionary. The generic auto runner is only a baseline; map every required artifact name/schema from the contract explicitly before finalizing."]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Intent and role selection
# --------------------------------------------------------------------------
INTENT_KEYWORDS: dict[str, list[str]] = {
    "distribution": ["distribution", "distributed", "histogram", "density", "spread", "variability", "dispersion", "skew", "ecdf", "分布", "直方图", "密度", "离散"],
    "comparison": ["compare", "comparison", "difference", "differ", "higher", "lower", "greater", "across", "between groups", "by group", "by species", "by class", "grouped", "versus", " vs ", "比较", "差异", "各组", "对比"],
    "relationship": ["relationship", "relation", "correlation", "correlate", "associated", "association", "scatter", "regression", "linear fit", "fitted line", "predict", "predictor", "effect of", "influence", "相关", "回归", "关系", "散点", "拟合"],
    "trend": ["trend", "over time", "time series", "over the years", "change with", "changes with", "as a function of", "against age", "by age", "随年龄", "趋势", "随时间", "时间序列", "变化"],
    "ranking": ["ranking", "rank", "top ", "most important", "importance", "highest", "lowest", "排序", "排名", "重要性"],
    "composition": ["composition", "proportion", "percentage", "percent", "share", "makeup", "counts", "count of", "frequency", "构成", "占比", "比例", "频数", "计数"],
    "multivariable": ["multivariate", "multiple variables", "multi-variable", "all variables", "correlation matrix", "correlation structure", "correlations among", "correlation among", "correlation across", "pairwise correlation", "correlate the", "heatmap", "heat map", "profile", "clustering", "pca", "principal component", "多变量", "聚类", "主成分", "热图", "相关矩阵"],
    "classification": ["classify", "classification", "class", "species", "cultivar", "groups differ", "separate", "separates", "discriminat", "分类", "品种", "物种", "类别"],
}


def detect_intent(text: str) -> dict[str, Any]:
    lower = (text or "").lower()
    found: dict[str, list[str]] = {}
    for intent, kws in INTENT_KEYWORDS.items():
        hits = [k for k in kws if k in lower]
        if hits:
            found[intent] = hits
    return {"intents": list(found.keys()), "evidence_keywords": found}


def chart_hints_from_text(text: str) -> list[str]:
    lower = (text or "").lower()
    ordered_patterns: list[tuple[str, list[str]]] = [
        ("bar_error", ["bar chart with error", "bar plot with error", "bar graph with error", "bar with error", "error bars", "error bar", "带误差线", "误差线", "误差棒"]),
        ("heatmap_corr", ["correlation heatmap", "correlation matrix", "heatmap", "heat map", "相关热图", "相关性热图", "热图", "相关矩阵"]),
        ("regression", ["linear regression", "regression line", "scatter plot with fit", "scatter plot with a fitted", "fitted line", "linear fit", "regression", "ols", "回归", "拟合线"]),
        ("scatter", ["scatter plot", "scatterplot", "scatter", "散点图"]),
        ("violin", ["violin", "小提琴"]),
        ("box_strip", ["box plot with points", "boxplot with points", "box-and-whisker", "box and whisker", "boxplot", "box plot", "box plots", "箱线图", "箱形图"]),
        ("histogram", ["histogram", "直方图"]),
        ("density", ["density plot", "density curve", "kde", "核密度", "密度图"]),
        ("ecdf", ["ecdf", "empirical cumulative", "经验累积"]),
        ("barh", ["horizontal bar", "横向条形", "水平条形"]),
        ("bar", ["bar chart", "bar plot", "bar graph", "column chart", "柱状图", "条形图", "柱形图"]),
        ("line", ["line chart", "line plot", "line graph", "折线图", "time series plot", "trend line"]),
        ("pie", ["pie chart", "饼图"]),
    ]
    found: list[tuple[int, str]] = []
    for chart, pats in ordered_patterns:
        positions = [lower.find(p) for p in pats if p in lower]
        if positions:
            found.append((min(positions), chart))
    found.sort()
    return list(dict.fromkeys(c for _, c in found))


def error_hint_from_text(text: str) -> str | None:
    lower = (text or "").lower()
    if any(k in lower for k in ["standard error", "sem", "± sem", "+/- sem", "标准误"]):
        return "se"
    if any(k in lower for k in ["95% confidence", "95% ci", "confidence interval", "置信区间"]):
        return "ci95"
    if any(k in lower for k in ["standard deviation", "± sd", "+/- sd", "error bars of sd", "标准差"]):
        return "sd"
    return None


def _mentioned_columns(text: str, cols: Iterable[str]) -> list[tuple[int, str]]:
    """Columns explicitly named in the task, with first character position."""
    lower = (text or "").lower()
    low_norm = norm(text)
    hits: list[tuple[int, str]] = []
    for c in cols:
        s = str(c).lower().strip()
        # Whole-token matching avoids treating "class" as named inside "classes" or "age" inside "average".
        pos = -1
        if len(s) >= 2:
            m = re.search(r"(?<![a-z0-9])" + re.escape(s) + r"(?![a-z0-9])", lower)
            if m:
                pos = m.start()
        if pos < 0:
            nc = norm(c)
            if len(nc) >= 4:
                p2 = low_norm.find(nc)
                if p2 >= 0:
                    # approximate character position in original lowercase text
                    pos = lower.find(s.split()[0]) if s.split() else -1
                    if pos < 0:
                        pos = 10**6  # matched normalized only; keep after literal matches
        if pos >= 0:
            hits.append((pos, str(c)))
    hits.sort(key=lambda t: (t[0], t[1]))
    return hits


_TARGET_TOKENS = ["strength", "target", "outcome", "response", "dependent", "price", "yield", "score", "performance", "sales", "profit", "concentration", "amount", "rate", "accuracy", "mpg", "medv", "quality", "risk", "severity", "survival", "value", "content", "level", "index", "产量", "得率", "强度", "价格", "浓度", "目标", "响应"]
_GROUP_TOKENS = ["species", "class", "cultivar", "type", "group", "category", "treatment", "condition", "site", "batch", "sex", "gender", "age", "grade", "stage", "region", "品种", "类别", "物种", "分组", "处理", "年龄", "组别"]


def _group_like(profile: dict[str, Any], col: str) -> bool:
    for c in profile["column_profiles"]:
        if c["name"] == col:
            if c["role"] == "categorical":
                return 2 <= c["n_unique"] <= 20
            if c["role"] == "numeric_discrete":
                return 2 <= c["n_unique"] <= 20
    return False


def choose_roles(df: pd.DataFrame, profile: dict[str, Any], text: str) -> dict[str, Any]:
    roles = profile["roles"]
    numeric = [c for c in roles.get("numeric_continuous", []) + roles.get("numeric_discrete", []) if c in df.columns and df[c].notna().sum() >= 2]
    numeric_cont = [c for c in numeric if c in roles.get("numeric_continuous", [])]
    numeric_disc = [c for c in numeric if c in roles.get("numeric_discrete", [])]
    categorical = [c for c in roles.get("categorical", []) if c in df.columns]
    datetime_cols = roles.get("datetime", [])
    all_named = numeric + categorical + datetime_cols
    mentions = _mentioned_columns(text, all_named)
    mentioned_order = [c for _, c in mentions]
    mentioned_numeric = [c for c in mentioned_order if c in numeric]
    mentioned_cat = [c for c in mentioned_order if c in categorical]
    # Target numeric. Discrete group codes (e.g. wine `class`) are not treated as a numeric response.
    response_pool = [c for c in mentioned_numeric if (not _group_like(profile, c)) or any(tok in str(c).lower() or tok in norm(c) for tok in _TARGET_TOKENS)]
    explicit_target = [c for c in response_pool if any(tok in str(c).lower() or tok in norm(c) for tok in _TARGET_TOKENS)]
    # Ignore target-token names that are actually the grouping variable (Age is a trend x, not response)
    explicit_target = [c for c in explicit_target if not (len(response_pool) >= 2 and c == response_pool[0] and _group_like(profile, c))]
    target = None
    target_reason = None
    if explicit_target:
        target = explicit_target[0]; target_reason = "named in task with outcome-like semantics"
    elif response_pool:
        # First named numeric variable is the primary subject for distribution/comparison charts.
        target = response_pool[0]; target_reason = "numeric variable explicitly named in task"
    if target is None and mentioned_numeric and not numeric_cont:
        target = mentioned_numeric[-1]; target_reason = "only numeric variables named in task are discrete"
    # A numeric target can still be a named response even if it is discrete
    if target is None and numeric_cont:
        # Conservative generic fallback: last continuous numeric column in source order.
        target = list(reversed([c for c in df.columns if c in numeric_cont]))[0]
        target_reason = "no numeric variable named; last continuous column used as generic baseline target"
    # Categorical target for counts
    cat_target = None
    for c in mentioned_cat:
        if any(k in str(c).lower() for k in ["species", "class", "type", "group", "category", "品种", "类别"]):
            cat_target = c; break
    if cat_target is None and not mentioned_numeric and mentioned_cat:
        cat_target = mentioned_cat[0]
    # Group
    mentioned_groups = [c for c in mentioned_order if c != target and _group_like(profile, c)]
    group = None; group_reason = None
    if mentioned_groups:
        group = mentioned_groups[0]; group_reason = "grouping variable explicitly named in task"
    if group is None:
        cands = [c for c in categorical + numeric_disc if c != target and _group_like(profile, c)]
        scored = []
        for i, c in enumerate(cands):
            lc = str(c).lower()
            score = 0
            if any(t in lc for t in _GROUP_TOKENS):
                score += 5
            if c in categorical:
                score += 2
            # prefer balanced modest cardinality
            n_uniq = int(df[c].nunique(dropna=True))
            if 2 <= n_uniq <= 10:
                score += 2
            score -= i * 0.01
            scored.append((score, c))
        if scored:
            scored.sort(reverse=True)
            group = scored[0][1]; group_reason = "highest-priority group-like column (semantic tokens, categorical type, modest cardinality)"
    # Trend/time x
    time_x = None; time_reason = None
    explicit_time = [c for c in datetime_cols if c in mentioned_order] or datetime_cols
    if explicit_time:
        time_x = explicit_time[0]; time_reason = "datetime column"
    elif group and any(t in str(group).lower() for t in ["age", "time", "year", "day", "week", "month", "年龄", "时间"]) and group in mentioned_order:
        time_x = group; time_reason = "ordered numeric time-like grouping variable named in task"
    # For bivariate charts the later-named variable is the conventional response (y); earlier-named is x.
    if explicit_target:
        response_target = explicit_target[0]
    elif response_pool:
        response_target = response_pool[-1]
    else:
        response_target = target
    # Explicit numeric x for bivariate
    x_explicit = None
    for c in response_pool + [c for c in mentioned_numeric if c not in response_pool]:
        if c != response_target and not _group_like(profile, c):
            x_explicit = c; break
    # Categorical grouping if chart hint uses hue different from x
    return {"numeric": numeric, "numeric_continuous": numeric_cont, "numeric_discrete": numeric_disc, "categorical": categorical, "datetime": list(datetime_cols),
            "mentioned": mentioned_order, "mentioned_numeric": mentioned_numeric, "mentioned_categorical": mentioned_cat,
            "target": target, "response_target": response_target, "target_reason": target_reason, "categorical_target": cat_target, "group": group, "group_reason": group_reason,
            "time_x": time_x, "time_reason": time_reason, "x_explicit": x_explicit}


def _safe_corr(df: pd.DataFrame, a: str, b: str, method: str = "pearson") -> float | None:
    try:
        r = correlation(df[a], df[b], method)
        if r.get("status") == "ok" and r.get("statistic") is not None and math.isfinite(float(r["statistic"])):
            return float(r["statistic"])
    except Exception:
        pass
    return None


def _best_predictor(df: pd.DataFrame, target: str, candidates: list[str]) -> dict[str, Any] | None:
    best = None
    for c in candidates:
        if c == target:
            continue
        rp = _safe_corr(df, c, target, "pearson")
        rs = _safe_corr(df, c, target, "spearman")
        strength = max(abs(rp) if rp is not None else 0.0, abs(rs) if rs is not None else 0.0)
        if rp is None and rs is None:
            continue
        rec = {"column": c, "pearson_r": rp, "spearman_rho": rs, "absolute_strength": strength}
        if best is None or strength > best["absolute_strength"]:
            best = rec
    return best


def _eta_squared_groups(df: pd.DataFrame, ycol: str, gcol: str) -> float | None:
    y = pd.to_numeric(df[ycol], errors="coerce")
    ok = y.notna() & df[gcol].notna()
    vals = y[ok].to_numpy(float)
    if vals.size < 3:
        return None
    grand = vals.mean()
    sst = float(np.sum((vals - grand) ** 2))
    if sst <= 0:
        return None
    ssb = 0.0
    for _, idx in df[ok].groupby(gcol).groups.items():
        a = y.loc[idx].to_numpy(float)
        ssb += len(a) * (a.mean() - grand) ** 2
    return ssb / sst


# --------------------------------------------------------------------------
# Auto planning
# --------------------------------------------------------------------------
_RATIONALES: dict[str, dict[str, str]] = {
    "histogram": {"purpose": "distribution of one continuous variable", "why": "Position along a common binned scale preserves shape, spread, skew and gaps without smoothing.", "avoid": "Pie/donut charts lose ordering and density; bar charts of individual values hide shape; boxplots alone hide multimodality."},
    "density": {"purpose": "smoothed continuous distribution", "why": "A continuous density estimate makes shape comparisons easy when n is adequate.", "avoid": "Not ideal for small n or bounded/discrete data; bandwidth smooths real gaps. Histogram is safer for small samples."},
    "ecdf": {"purpose": "distribution without bin choices", "why": "Every observation is represented; good for comparing quantiles and stochastic ordering.", "avoid": "Less intuitive for broad audiences; boxplot may communicate medians/IQR more directly."},
    "box_strip": {"purpose": "compare distributions across groups", "why": "Boxes encode median and spread on a common vertical scale; overlaid raw points expose sample size, skew and outliers.", "avoid": "Bars of means hide spread/outliers; pie charts cannot show distributions; dual axes are unnecessary."},
    "box": {"purpose": "compare medians and spread", "why": "Compact summary of median, quartiles and 1.5×IQR whiskers on a common scale.", "avoid": "Do not use when n is very small and raw points matter; use box_strip instead."},
    "violin": {"purpose": "compare distribution shape", "why": "Symmetrical density shows multimodality while median marks central tendency.", "avoid": "Density tails can be an artefact of smoothing for small n; strip/box more honest then."},
    "bar_error": {"purpose": "compare group means/summary magnitudes", "why": "Bar length from a zero baseline is the clearest encoding for magnitude comparisons of a summary statistic, with explicit error bars.", "avoid": "Truncated-axis bars exaggerate differences; 3D/pie/radial bars distort length; error-bar type must be stated."},
    "bar_count": {"purpose": "compare category frequencies", "why": "Bar length from zero maps counts exactly for unordered categories.", "avoid": "Pie charts make close counts hard to compare; connecting lines imply order that categories may not have."},
    "barh": {"purpose": "rank magnitudes with long category labels", "why": "Horizontal length from zero supports precise ranking and readable long labels.", "avoid": "Avoid when dozens of categories would clutter; consider dot plot/table."},
    "line": {"purpose": "change across an ordered x (time/ordered levels)", "why": "Position and connecting segments show direction and turning points across an ordered sequence.", "avoid": "Lines across unordered categories falsely imply continuity; bar charts are better for isolated category comparisons."},
    "regression": {"purpose": "bivariate association with OLS fit", "why": "Scatter shows every pair; line summarises linear trend with a clearly labelled 95% mean-response CI band and reported slope/R²/p/n.", "avoid": "Correlation alone hides non-linearity and outliers; a fitted line does not establish causation; do not use with strong omitted confounding or extrapolate."},
    "scatter": {"purpose": "bivariate relationship/pattern", "why": "Position on shared linear scales maps two continuous variables directly and reveals clusters, curvature and outliers.", "avoid": "Avoid when overplotting is severe without transparency/aggregation; line charts imply order not present in pairs."},
    "heatmap_corr": {"purpose": "multivariable pairwise association overview", "why": "Colour and printed values on a diverging scale centred at zero show many pairwise correlations compactly.", "avoid": "Correlation heatmaps do not reveal non-linear dependence or causation; colour alone is not sufficient for exact values, so numbers are printed."},
}


def build_auto_specs(df: pd.DataFrame, profile: dict[str, Any], brief: dict[str, Any], max_figures: int = 4) -> tuple[dict[str, Any], dict[str, Any]]:
    text = brief.get("_task_text_all") or brief.get("title") or " ".join(map(str, df.columns))
    intent = detect_intent(text)
    hints = chart_hints_from_text(text)
    # A regression figure already contains the scatter of raw observations; do not emit a duplicate pure-scatter panel.
    if "regression" in hints and "scatter" in hints:
        hints = [h for h in hints if h != "scatter"]
    roles = choose_roles(df, profile, text)
    target = roles["target"]
    response_target = roles.get("response_target") or target
    group = roles["group"]
    err = error_hint_from_text(text) or "sd"
    figs: list[dict[str, Any]] = []
    rationale_log: list[dict[str, Any]] = []
    cap = max(int(max_figures), len([h for h in hints if h != "pie"]))
    cap = min(max(cap, 1), 8)

    def short(c: Any) -> str:
        return re.sub(r"[^A-Za-z0-9]+", "_", str(c)).strip("_")[:28] or "var"

    def add(chart: str, **kw: Any) -> None:
        if len(figs) >= cap:
            return
        # skip exact duplicate role signature
        sig = (chart, kw.get("x"), kw.get("y"), kw.get("hue"))
        if any((f["chart"], f.get("x"), f.get("y"), f.get("hue")) == sig for f in figs):
            return
        fig = {"id": f"{chart}_{len(figs)+1:02d}", "chart": chart, **kw}
        rat = _RATIONALES.get(chart, {})
        fig["rationale"] = rat
        figs.append(fig)

    # ---------- primary figure from explicit chart hints or intent ----------
    primary_hint = hints[0] if hints else None
    if primary_hint == "pie":
        # Deliberately do not produce pie charts; substitute a zero-based bar.
        brief.setdefault("_auto_notes", []).append("Task text mentioned a pie chart; the skill renders sorted zero-baseline bars instead because angle/area encodings are less accurate for comparing magnitudes.")
        primary_hint = None
    heat_cols = [c for c in roles["numeric_continuous"] if df[c].nunique(dropna=True) > 1][:15]
    if len(heat_cols) < 2:
        heat_cols = [c for c in roles["numeric"] if df[c].nunique(dropna=True) > 1][:15]

    # helper to add a chart requested by hint/type
    def add_for(chart: str, primary: bool = False) -> bool:
        before = len(figs)
        if chart in {"histogram", "density", "ecdf"}:
            if target and target in df.columns and pd.api.types.is_numeric_dtype(pd.to_numeric(df[target], errors="coerce")):
                kw: dict[str, Any] = {"x": target}
                if chart == "histogram":
                    kw["bins"] = "auto"
                add(chart, **kw)
        elif chart in {"box_strip", "box", "violin"}:
            if target and group and target != group:
                add(chart, x=group, y=target, show_points=(chart != "box"))
            elif group and roles["numeric_cont"]:
                y = roles["numeric_cont"][-1]
                add(chart, x=group, y=y, show_points=(chart != "box"))
        elif chart == "bar_error":
            if target and group and target != group:
                add("bar_error", x=group, y=target, hue=None, error=err, stats_test=False)
            elif target and not group:
                # one bar is legal but rarely useful; fall back to histogram
                pass
        elif chart == "bar":
            if roles["categorical_target"] or (not target):
                x = roles["categorical_target"] or (roles["categorical"][0] if roles["categorical"] else None)
                if x:
                    add("bar", x=x, y=None, hue=None, annotate_values=True)
            elif target and group:
                add("bar_error", x=group, y=target, hue=None, error=err, stats_test=False)
            elif roles["categorical"]:
                add("bar", x=roles["categorical"][0], y=None, hue=None, annotate_values=True)
        elif chart == "barh":
            if target and group and target != group:
                # mean by group, sorted ascending so largest at top
                try:
                    tmp = df[[group, target]].copy(); tmp[target] = pd.to_numeric(tmp[target], errors="coerce"); tmp = tmp.dropna()
                    means = tmp.groupby(group)[target].mean().sort_values(ascending=True)
                    order = [k.item() if hasattr(k, "item") else k for k in means.index.tolist()]
                    add("barh", x=group, y=target, hue=None, error="none", order=order, show_n_ticks=True, annotate_values=True)
                except Exception:
                    add("barh", x=group, y=target, hue=None, error="none")
            elif roles["categorical"]:
                add("barh", x=roles["categorical"][0], y=None, hue=None, annotate_values=True)
        elif chart == "line":
            x = roles["time_x"] or roles["x_explicit"]
            y = target
            if x and y and x != y:
                add("line", x=x, y=y, hue=None, error=err if err != "none" else "none")
            elif group and y and group != y:
                add("line", x=group, y=y, hue=None, error=err)
        elif chart in {"scatter", "regression"}:
            y = response_target
            x = roles["x_explicit"]
            if not x and y:
                bp = _best_predictor(df, y, [c for c in roles["numeric_continuous"] if c != y])
                if bp:
                    x = bp["column"]
            if x and y and x != y:
                if chart == "scatter":
                    add("scatter", x=x, y=y, hue=None, fit=False)
                else:
                    add("regression", x=x, y=y, hue=None, fit=True)
        elif chart == "heatmap_corr":
            if len(heat_cols) >= 2:
                m = "spearman" if any(k in text.lower() for k in ["spearman", "monotonic", "秩"]) else "pearson"
                add("heatmap_corr", columns=heat_cols, method=m)
        elif chart == "pie":
            pass
        return len(figs) > before

    # Process explicit hints in order (first valid becomes primary)
    for h in hints:
        add_for(h)
    # If none yielded anything, choose by intent.
    if not figs:
        ints = set(intent["intents"])
        if ("multivariable" in ints or "ranking" in ints) and len(heat_cols) >= 2 and "ranking" not in ints:
            add_for("heatmap_corr")
        elif "trend" in ints or "时间" in text or "趋势" in text:
            add_for("line")
        elif "relationship" in ints and roles["x_explicit"]:
            add_for("regression")
        elif "composition" in ints and roles["categorical"]:
            add_for("bar")
        elif "comparison" in ints and group and target and group != target:
            add_for("box_strip")
        elif target:
            add_for("histogram")
        elif roles["categorical"]:
            add_for("bar")
    if not figs:
        # Absolutely generic fallbacks
        if roles["categorical"]:
            add_for("bar")
        elif target:
            add_for("histogram")

    # ---------- supplementary high-value figures (cheap -> informative) ----------
    if target and target in df.columns and pd.api.types.is_numeric_dtype(pd.to_numeric(df[target], errors="coerce")):
        # When both "correlation structure" and "compare across groups" are requested, add the group comparison early.
        if group and group != target and "comparison" in intent["intents"] and not any(f["chart"] in {"box_strip", "box", "violin", "bar_error"} for f in figs) and len(figs) < cap:
            add_for("box_strip")
        if not any(f["chart"] in {"histogram", "density", "ecdf"} for f in figs) and len(figs) < cap:
            add_for("histogram")
        if group and group != target and not any(f["chart"] in {"box_strip", "box", "violin", "bar_error"} for f in figs) and len(figs) < cap:
            add_for("box_strip")
        if not any(f["chart"] in {"scatter", "regression", "line"} for f in figs) and len(figs) < cap:
            if roles["x_explicit"]:
                add_for("regression")
            else:
                bp = _best_predictor(df, response_target, [c for c in roles["numeric_continuous"] if c != response_target])
                if bp:
                    add("regression", x=bp["column"], y=response_target, hue=None, fit=True,
                        rationale={**_RATIONALES["regression"], "predictor_selection": f"strongest absolute Pearson/Spearman association with target among numeric columns: {bp['column']} (Pearson r={fmt_num(bp['pearson_r'])}, Spearman ρ={fmt_num(bp['spearman_rho'])}). This is an exploratory choice, not a causal model."})
        if len(figs) < cap and len(heat_cols) >= 3 and not any(f["chart"] == "heatmap_corr" for f in figs) and ("multivariable" in intent["intents"] or len(figs) < 2):
            add_for("heatmap_corr")
    else:
        # No numeric target: try to find the numeric feature that differs most across a categorical group.
        if group and roles["numeric_continuous"] and not any(f["chart"] in {"box_strip", "violin", "box"} for f in figs):
            scores = [(float(e or 0.0), c) for c in roles["numeric_continuous"] if (e := _eta_squared_groups(df, c, group)) is not None]
            if scores:
                scores.sort(reverse=True)
                best = scores[0][1]
                target = best
                add("box_strip", x=group, y=best, show_points=True,
                    rationale={**_RATIONALES["box_strip"], "target_selection": f"With no numeric outcome named in the task, '{best}' has the largest observed between-group share of variance (η²={scores[0][0]:.3f}) among numeric features; descriptive only."})
                roles["target"] = best
        if len(figs) < cap and len(heat_cols) >= 3 and not any(f["chart"] == "heatmap_corr" for f in figs):
            add_for("heatmap_corr")
    # Assign deterministic output basenames; explicit requested image name overrides the first figure.
    for i, f in enumerate(figs, start=1):
        role_bits = [f.get("chart", "fig")]
        if f.get("y") is not None:
            role_bits.append(short(f["y"]))
        elif f.get("x") is not None:
            role_bits.append(short(f["x"]))
        if f.get("x") is not None and f.get("y") is not None:
            role_bits.append("by")
            role_bits.append(short(f["x"]))
        if f.get("chart") == "heatmap_corr":
            role_bits = ["corr_heatmap"]
        if f.get("chart") == "regression" and f.get("y") is not None:
            role_bits = ["regression", short(f["y"]), "vs", short(f["x"])]
        f["output_name"] = f"fig{i:02d}_" + "_".join(role_bits)
    image_mentions = [m for m in brief.get("explicit_output_mentions", []) if Path(m).suffix.lower() in {".png", ".pdf", ".svg"}]
    if image_mentions:
        stems = [Path(m).stem for m in image_mentions]
        if len(stems) == 1 and figs:
            figs[0]["output_name"] = stems[0]
            brief.setdefault("_auto_notes", []).append(f"Primary figure basename set to '{stems[0]}' to match the filename mentioned in the task; PNG/PDF/SVG exports share that basename.")
        elif len(stems) > 1:
            for st, f in zip(stems, figs):
                f["output_name"] = st
    style = {k: v for k, v in DEFAULT_STYLE.items() if k in {"width_in", "height_in", "dpi", "formats", "base_font_pt", "grid", "error", "palette", "seed"}}
    if any(Path(m).suffix.lower() == ".pdf" for m in image_mentions) and not any(Path(m).suffix.lower() == ".png" for m in image_mentions):
        pass
    spec = {"schema_version": "sci-data-viz-spec/1.0", "case_id": brief.get("case_id"), "style": style, "figures": figs}
    for i, f in enumerate(figs, start=1):
        rationale_log.append({"id": f["id"], "chart": f["chart"], "roles": {k: f.get(k) for k in ("x", "y", "hue", "columns", "error") if f.get(k) is not None}, "rationale": f.get("rationale", {})})
    plan = {"generated_at": now_utc(), "intent": intent, "chart_hints": [h for h in hints if h != "pie"], "ignored_hints": ["pie"] if "pie" in hints else [],
            "roles": {k: v for k, v in roles.items() if k not in {"numeric", "numeric_continuous", "numeric_discrete", "categorical", "datetime"}},
            "available_roles": {k: roles[k] for k in ("numeric_continuous", "numeric_discrete", "categorical", "datetime")}, "figures": rationale_log}
    return spec, plan


def plan_to_markdown(plan: dict[str, Any]) -> str:
    lines = ["# Chart selection record", "", f"Detected intents: {', '.join(plan['intent']['intents']) or 'none explicit (generic baseline)'}", ""]
    lines.append(f"- Target/response candidate: `{plan['roles'].get('target')}` — {plan['roles'].get('target_reason')}")
    if plan['roles'].get('response_target') and plan['roles'].get('response_target') != plan['roles'].get('target'):
        lines.append(f"- Bivariate response (y): `{plan['roles'].get('response_target')}`; bivariate predictor (x): `{plan['roles'].get('x_explicit')}`")
    lines.append(f"- Grouping candidate: `{plan['roles'].get('group')}` — {plan['roles'].get('group_reason')}")
    lines.append(f"- Chart hints in task text: {', '.join(plan.get('chart_hints', [])) or 'none'}")
    if plan.get("ignored_hints"):
        lines.append(f"- Deliberately substituted: {', '.join(plan['ignored_hints'])} (area/angle encodings are not recommended for precise magnitude comparison; zero-based bars used instead).")
    lines.append("")
    for i, f in enumerate(plan["figures"], start=1):
        r = f["rationale"]
        lines.append(f"## Figure {i}: {f['chart']} ({f['id']})")
        lines.append(f"- Roles: `{json.dumps(f['roles'], ensure_ascii=False)}`")
        if r:
            lines.append(f"- Purpose: {r.get('purpose', '')}")
            lines.append(f"- Why recommended: {r.get('why', '')}")
            lines.append(f"- Alternatives / failure modes: {r.get('avoid', '')}")
        for k in ("predictor_selection", "target_selection"):
            if r.get(k):
                lines.append(f"- {k}: {r[k]}")
        lines.append("")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Rendering / result.json
# --------------------------------------------------------------------------
def _resolve_data_path(raw: str, spec_dir: Path) -> str:
    p = Path(raw).expanduser()
    if p.is_absolute():
        return str(p)
    for t in [Path.cwd() / p, spec_dir / p, spec_dir.parent / p, Path("/input") / p]:
        if t.exists():
            return str(t.resolve())
    return str(p)


def run_render_spec(spec: dict[str, Any], out_dir: str | os.PathLike, work_dir: str | os.PathLike | None = None, *, source_label: str | None = None, debug: bool = False) -> tuple[dict[str, Any], pd.DataFrame, dict[str, Any], dict[str, Any]]:
    out = Path(out_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    spec_dir = Path(work_dir).expanduser().resolve() if work_dir else out
    data_spec = spec.get("data") or {}
    if not isinstance(data_spec, dict):
        raise DataLoadError("spec.data must be an object with path/table/sql/inline_records.")
    path = data_spec.get("path")
    if path is not None and not Path(path).is_absolute():
        data_spec = dict(data_spec)
        data_spec["path"] = _resolve_data_path(str(path), spec_dir)
    df, dmeta = load_data(data_spec.get("path"), table=data_spec.get("table"), sql=data_spec.get("sql"), inline_records=data_spec.get("inline_records"))
    profile = profile_dataframe(df, name=Path(str(dmeta.get("path", spec.get("case_id", "dataset")))).name, source=dmeta)
    style = {**DEFAULT_STYLE, **{k: v for k, v in (spec.get("style") or {}).items()}}
    label = source_label or Path(str(dmeta.get("path", "input data"))).name
    records: list[dict[str, Any]] = []
    figs = spec.get("figures") or []
    if not isinstance(figs, list) or not figs:
        raise DataLoadError("spec.figures must be a non-empty list.")
    for i, fig in enumerate(figs, start=1):
        fid = str(fig.get("id") or f"fig{i:02d}") if isinstance(fig, dict) else f"fig{i:02d}"
        title = str(fig.get("title") or "") if isinstance(fig, dict) else ""
        if not isinstance(fig, dict):
            records.append({"id": fid, "index": i, "chart": None, "title": "", "status": "error", "error": "Figure specification is not an object.", "exports": {}, "warnings": []})
            continue
        try:
            rec = render_figure(df, fig, style, out, i, source_label=label)
            records.append(rec)
        except Exception as exc:
            if debug:
                raise
            records.append({"id": fid, "index": i, "chart": fig.get("chart"), "title": title, "status": "error", "error": f"{type(exc).__name__}: {exc}", "exports": {}, "warnings": []})
    manifest = {"schema_version": "sci-data-viz-manifest/1.0", "generated_at": now_utc(), "case_id": spec.get("case_id"), "data": dmeta, "style": style, "figures": records,
                "counts": {"requested": len(figs), "rendered": sum(1 for r in records if r.get("status") == "rendered"), "failed": sum(1 for r in records if r.get("status") != "rendered")}}
    write_json(out / "figures_manifest.json", manifest)
    rendered = [r for r in records if r.get("status") == "rendered"]
    if rendered:
        save_captions_md(out / "captions.md", rendered, label)
    return manifest, df, profile, dmeta


def _collect_contract_field_names(contract: Any) -> list[str]:
    names: list[str] = []

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                kl = str(k).lower()
                if kl in {"required_fields", "fields", "required_keys", "columns", "field_names"}:
                    if isinstance(v, list):
                        names.extend(str(i) for i in v if isinstance(i, str))
                    elif isinstance(v, dict):
                        names.extend(str(i) for i in v.keys())
                elif kl in {"properties"} and isinstance(v, dict):
                    names.extend(str(i) for i in v.keys())
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(contract)
    return list(dict.fromkeys(names))


def build_result(manifest: dict[str, Any], profile: dict[str, Any], brief: dict[str, Any] | None, *, status: str, command: str, spec_path: str | None = None, extra_limitations: list[str] | None = None) -> dict[str, Any]:
    out = Path(manifest.get("_out_dir")) if manifest.get("_out_dir") else None
    figs = [r for r in manifest.get("figures", []) if r.get("status") == "rendered"]
    failed = [r for r in manifest.get("figures", []) if r.get("status") != "rendered"]
    notes = list((brief or {}).get("notes", [])) + list((brief or {}).get("_auto_notes", []))
    warnings_all: list[str] = []
    for f in manifest.get("figures", []):
        for w in f.get("warnings", []) or []:
            if w not in warnings_all:
                warnings_all.append(w)
    dmeta = manifest.get("data", {})
    src = {"role": "input_data", "path": dmeta.get("path"), "format": dmeta.get("format"), "sha256": dmeta.get("sha256"), "bytes": dmeta.get("bytes"), "rows": dmeta.get("rows"), "columns": dmeta.get("columns"), "table": dmeta.get("table"), "sql": dmeta.get("sql")}
    sources = [src]
    if brief and brief.get("task_path"):
        sources.append({"role": "task_instructions", "path": brief.get("task_path"), "sha256": brief.get("task_sha256")})
    if brief and brief.get("input_path") and brief.get("input_sha256"):
        sources.append({"role": "case_metadata", "path": brief.get("input_path"), "sha256": brief.get("input_sha256")})
    uncert: list[str] = []
    if profile.get("exact_duplicate_rows", 0):
        uncert.append(f"{profile['exact_duplicate_rows']} exact duplicate row(s) detected and retained; if they are data-entry artefacts rather than genuine repeats, effective sample size is smaller than the row count.")
    if profile.get("rows_with_any_missing", 0):
        uncert.append(f"{profile['rows_with_any_missing']} row(s) contain at least one missing value. No imputation was performed; each figure uses observations complete for its plotted variables and reports excluded n.")
    out_count = sum(int(c.get("numeric", {}).get("iqr_outlier_count", 0) or 0) for c in profile.get("column_profiles", []) if isinstance(c.get("numeric"), dict))
    if out_count:
        uncert.append("IQR outlier counts are diagnostic only; extreme but plausible values were retained. Sensitivity to these points was not assessed unless explicitly reported.")
    for f in figs:
        st = f.get("stats", {})
        if isinstance(st, dict):
            for fit in st.get("fits", []) or []:
                if isinstance(fit, dict) and fit.get("status") == "ok":
                    uncert.append("OLS fits describe linear association in the observed x-range; they are not causal models and were not extrapolated beyond the data range.")
                    break
            if st.get("test"):
                uncert.append("Hypothesis tests are two-sided at α=0.05 unless stated; p-values are not effect sizes and no undocumented multiple-comparison correction is implied.")
    if status != "success":
        uncert.append("This result.json was produced by the generic baseline. Task-specific output names, required fields and analytical choices must be checked by the agent against task.md/case.json before treating it as final.")
    if not uncert:
        uncert.append("Descriptive figures summarise the supplied observations only; no causal or population-level inference is made.")
    if warnings_all:
        uncert += [f"Renderer warning: {w}" for w in warnings_all]
    if extra_limitations:
        uncert += extra_limitations
    result: dict[str, Any] = {
        "schema_version": "sci-data-viz-result/1.0",
        "skill": "sci-data-viz",
        "skill_version": SKILL_VERSION,
        "generated_at": now_utc(),
        "case_id": manifest.get("case_id") or (brief or {}).get("case_id"),
        "status": status,
        "summary": (f"Rendered {len(figs)} publication-quality figure(s) with structured captions and machine-readable evidence."
                    if status == "success" else f"Generic baseline rendered {len(figs)} figure(s); task-specific alignment is not yet verified and is honestly marked partial."),
        "figures": [{"id": f.get("id"), "index": f.get("index"), "chart": f.get("chart"), "title": f.get("title"), "caption": f.get("caption"),
                     "files": f.get("exports", {}), "formats": f.get("formats"), "png_dpi": f.get("png_dpi"),
                     "encodings": f.get("encodings"), "error_bar_definition": f.get("error_bar_definition"), "n_plotted": f.get("n_plotted"), "rows_excluded_missing": f.get("rows_excluded_missing"),
                     "zero_baseline": f.get("zero_baseline"), "stats": f.get("stats"), "warnings": f.get("warnings", []), "status": f.get("status"), "rationale": f.get("rationale")} for f in figs],
        "failed_figures": [{"id": f.get("id"), "chart": f.get("chart"), "error": f.get("error")} for f in failed],
        "output_contract": (brief or {}).get("output_contract"),
        "analysis_results": {
            "dataset": {"rows": profile.get("rows"), "columns": profile.get("columns"), "complete_rows": profile.get("complete_rows"), "exact_duplicate_rows": profile.get("exact_duplicate_rows"), "roles": profile.get("roles"), "quality_notes": profile.get("quality_notes", [])},
            "figures_generated": len(figs), "figure_formats": sorted({fmt for f in figs for fmt in (f.get("formats") or [])}),
        },
        "sources": sources,
        "evidence": {"manifest": "figures_manifest.json", "captions": "captions.md", "qa_report": "qa_report.json", "data_profile": "evidence/data_profile.json", "descriptive_statistics": "evidence/descriptive_statistics.json", "figure_evidence_tables": sorted({p for f in figs for p in f.get("evidence_files", [])})},
        "uncertainty": list(dict.fromkeys(uncert)),
        "anomalies": {"data_quality_notes": profile.get("quality_notes", []), "figure_warnings": warnings_all, "render_failures": [f.get("error") for f in failed], "unexpected_or_unexplained": [] if not failed and not warnings_all else ["See figure warnings/failures above; no warning was suppressed."]},
        "change_log": [
            {"rule": "read_only_input", "action": "Original input file was opened read-only; no cell was edited, imputed, rounded or deleted."},
            {"rule": "duplicates_retained", "action": f"{profile.get('exact_duplicate_rows', 0)} exact duplicate row(s) retained unless an explicit spec.filter states otherwise."},
            {"rule": "outliers_retained", "action": "No outlier removed; IQR diagnostics only."},
            {"rule": "pairwise_missingness", "action": "Each figure excludes rows missing any variable required by that figure; per-figure excluded counts are recorded."},
        ],
        "reproducibility": {"command": command, "entry_point": str((SKILL_DIR / "scripts" / "pubviz.py").resolve()), "spec_path": spec_path, "spec_sha256": sha256_file(spec_path) if spec_path and Path(spec_path).exists() else None,
                            "versions": package_versions(), "random_seed": RANDOM_SEED, "deterministic": True, "notes": "Jitter and subsampling use the fixed seed; plot text is deterministic. Font fallback can change glyph shapes across machines but not encoded values."},
        "output_files": {"figures": [p for f in figs for p in f.get("exports", {}).values()], "supporting_text": ["figures_manifest.json", "captions.md", "qa_report.json", "result.json"]},
    }
    contract = (brief or {}).get("output_contract")
    if contract is not None:
        result["output_contract_field_names"] = _collect_contract_field_names(contract)
        if isinstance(contract, dict):
            for k, v in contract.items():
                if k not in result:
                    result[k] = v
        result["contract_field_status"] = {k: ("present" if k in result else "to_fill_by_agent") for k in result["output_contract_field_names"]}
    return clean_json(result)


def _write_support(out: Path, work: Path, profile: dict[str, Any], plan: dict[str, Any] | None, brief: dict[str, Any] | None, spec: dict[str, Any] | None, df: pd.DataFrame | None = None) -> None:
    ev = out / "evidence"
    ev.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    write_json(ev / "data_profile.json", profile)
    (ev / "data_profile.md").write_text(profile_to_markdown(profile), encoding="utf-8")
    write_json(work / "profile.json", profile)
    (work / "profile.md").write_text(profile_to_markdown(profile), encoding="utf-8")
    if df is not None:
        stats = batch_summary(df, profile)
        write_json(ev / "descriptive_statistics.json", stats)
        write_json(work / "descriptive_statistics.json", stats)
    if plan is not None:
        write_json(work / "chart_selection.json", plan)
        (work / "chart_selection.md").write_text(plan_to_markdown(plan), encoding="utf-8")
        write_json(ev / "chart_selection.json", plan)
    if brief is not None:
        write_json(work / "case_brief.json", brief_for_disk(brief))
        (work / "case_brief.md").write_text(brief_to_markdown(brief_for_disk(brief)), encoding="utf-8")
        write_json(ev / "case_brief.json", brief_for_disk(brief))
    if spec is not None:
        spec_disk = {k: v for k, v in spec.items() if not k.startswith("_")}
        write_json(work / "spec.auto.json", spec_disk)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------
def cmd_doctor(args: argparse.Namespace) -> int:
    versions = package_versions()
    core = {}
    for name in ("numpy", "pandas", "scipy", "matplotlib"):
        core[name] = bool(versions.get(name) not in {None, "not installed"})
    info: dict[str, Any] = {"skill": "sci-data-viz", "version": SKILL_VERSION, "skill_dir": str(SKILL_DIR), "versions": versions, "core_ok": all(core.values()), "core": core,
                            "optional": {"Pillow_for_png_qa": versions.get("PIL") not in {None, "not installed"}, "openpyxl_for_xlsx": versions.get("openpyxl") not in {None, "not installed"}},
                            "sqlite": "stdlib sqlite3 available"}
    try:
        from matplotlib import font_manager
        names = sorted({f.name for f in font_manager.fontManager.ttflist})
        info["font_count"] = len(names)
        info["cjk_fonts_available"] = [f for f in DEFAULT_STYLE["cjk_font_candidates"] if f in names]
        info["recommended_font"] = next((f for f in DEFAULT_STYLE["font_candidates"] if f in names), names[0] if names else None)
    except Exception as exc:
        info["font_probe_error"] = str(exc)
        info["cjk_fonts_available"] = []
    info["install_hint"] = "pip install -r <skill_dir>/requirements.txt" if not info["core_ok"] else "No install needed for core plotting."
    print(json.dumps(clean_json(info), ensure_ascii=False, indent=2))
    return 0 if info["core_ok"] else 1


def cmd_inspect(args: argparse.Namespace) -> int:
    brief = inspect_case(args.input, args.task)
    if args.out:
        outd = Path(args.out); outd.mkdir(parents=True, exist_ok=True)
        write_json(outd / "case_brief.json", brief_for_disk(brief))
        (outd / "case_brief.md").write_text(brief_to_markdown(brief_for_disk(brief)), encoding="utf-8")
    print(json.dumps(clean_json(brief_for_disk(brief)), ensure_ascii=False, indent=2))
    return 0


def _profile_from_args(path: str, table: str | None, sql: str | None, name: str | None) -> tuple[pd.DataFrame, dict[str, Any], dict[str, Any], dict[str, Any]]:
    df, meta = load_data(path, table=table, sql=sql)
    profile = profile_dataframe(df, name=name or Path(path).name, source=meta)
    return df, meta, profile, batch_summary(df, profile)


def cmd_profile(args: argparse.Namespace) -> int:
    df, meta, profile, stats = _profile_from_args(args.data, args.table, args.sql, args.name)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    write_json(out / "profile.json", profile)
    (out / "profile.md").write_text(profile_to_markdown(profile), encoding="utf-8")
    write_json(out / "descriptive_statistics.json", stats)
    # Snapshot for reproducibility: original is never modified; CSV is a lossless-as-read copy of the loaded table.
    if args.save_snapshot:
        try:
            df.to_csv(out / "loaded_snapshot.csv", index=False, encoding="utf-8")
        except Exception as exc:
            profile.setdefault("warnings", []).append(f"Snapshot failed: {exc}")
    print(json.dumps(clean_json({"rows": profile["rows"], "columns": profile["columns"], "complete_rows": profile["complete_rows"], "exact_duplicate_rows": profile["exact_duplicate_rows"], "roles": profile["roles"], "quality_notes": profile["quality_notes"], "profile_path": str((out / "profile.json").resolve())}), ensure_ascii=False, indent=2))
    return 0


def cmd_recommend(args: argparse.Namespace) -> int:
    profile = read_json(args.profile)
    # Reconstruct a minimal DataFrame schema from the original data so role-mentioned checks can inspect values.
    df = None
    if args.data:
        df, _ = load_data(args.data, table=args.table, sql=args.sql)
    elif profile.get("source", {}).get("path"):
        try:
            df, _ = load_data(profile["source"]["path"], table=profile["source"].get("table"), sql=profile["source"].get("sql"))
        except Exception:
            df = None
    if df is None:
        # Schema-only dummy frame filled with NaNs; planning still works from roles.
        df = pd.DataFrame({c["name"]: pd.Series(dtype=float if c["role"].startswith("numeric") or c["role"] == "identifier" else object) for c in profile["column_profiles"]})
    text = args.task_text or ""
    if args.task_file and Path(args.task_file).exists():
        text = Path(args.task_file).read_text(encoding="utf-8-sig", errors="replace") + "\n" + text
    if not text:
        text = " ".join(df.columns)
    brief = {"case_id": args.case_id or profile.get("dataset"), "_task_text_all": text, "explicit_output_mentions": [], "notes": []}
    spec, plan = build_auto_specs(df, profile, brief, max_figures=args.max_figures)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    write_json(out / "chart_selection.json", plan)
    (out / "chart_selection.md").write_text(plan_to_markdown(plan), encoding="utf-8")
    write_json(out / "spec.auto.json", {k: v for k, v in spec.items() if not k.startswith("_")})
    print(json.dumps(clean_json(plan), ensure_ascii=False, indent=2))
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    spec_path = Path(args.spec).expanduser().resolve()
    spec = read_json(spec_path)
    # Resolve a relative data.path against the spec's own directory (not only --work), so
    # bundled examples run correctly even when the skill directory is read-only.
    if isinstance(spec.get("data"), dict) and isinstance(spec["data"].get("path"), str) and not Path(spec["data"]["path"]).expanduser().is_absolute():
        spec["data"] = dict(spec["data"])
        spec["data"]["path"] = _resolve_data_path(spec["data"]["path"], spec_path.parent)
    out = Path(args.out).expanduser().resolve()
    work = Path(args.work).expanduser().resolve() if args.work else (out.parent / "work")
    out.mkdir(parents=True, exist_ok=True)
    # Make spec path available to result provenance
    manifest, df, profile, dmeta = run_render_spec(spec, out, work, debug=args.debug)
    brief = None
    if args.input and Path(args.input).exists():
        try:
            brief = inspect_case(args.input, args.task)
        except Exception:
            brief = None
    _write_support(out, work, profile, None, brief, None, df)
    qa = qa_output(out)
    status = "success" if manifest["counts"]["failed"] == 0 and manifest["counts"]["rendered"] > 0 else ("partial" if manifest["counts"]["rendered"] > 0 else "failed")
    manifest2 = dict(manifest); manifest2["_out_dir"] = str(out)
    result = build_result(manifest2, profile, brief, status=status, command=f"pubviz.py render --spec {spec_path} --out {out}")
    result["qa_status"] = qa.get("status")
    write_json(out / "result.json", result)
    print(json.dumps(clean_json({"status": status, "rendered": manifest["counts"]["rendered"], "failed": manifest["counts"]["failed"], "out": str(out), "qa_status": qa.get("status"), "qa_errors": qa.get("errors", []), "figures": [{"id": r.get("id"), "chart": r.get("chart"), "exports": r.get("exports"), "warnings": r.get("warnings")} for r in manifest["figures"]]}), ensure_ascii=False, indent=2))
    return 0 if manifest["counts"]["rendered"] > 0 else 2


def _choose_sqlite_table(path: Path, text: str) -> str | None:
    try:
        tables = list_sqlite_tables(path)
    except Exception:
        return None
    if not tables:
        return None
    lower = (text or "").lower()
    scored = []
    for t in tables:
        score = 0.0
        name = str(t["name"])
        if name.lower() in lower:
            score += 100
        if any(bad in name.lower() for bad in ("meta", "sqlite_", "migration", "schema", "version", "log", "audit")):
            score -= 20
        score += min((t.get("rows") or 0), 100000) / 100000.0 * 10
        score += len(t.get("columns") or []) * 0.2
        scored.append((score, name))
    scored.sort(reverse=True)
    return scored[0][1]


def cmd_auto(args: argparse.Namespace) -> int:
    inp = Path(args.input).expanduser().resolve()
    work = Path(args.work).expanduser().resolve()
    out = Path(args.out).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True); out.mkdir(parents=True, exist_ok=True)
    brief = inspect_case(inp, args.task)
    write_json(work / "case_brief.json", brief_for_disk(brief))
    (work / "case_brief.md").write_text(brief_to_markdown(brief_for_disk(brief)), encoding="utf-8")
    extra_limitations: list[str] = []
    df: pd.DataFrame | None = None
    dmeta: dict[str, Any] | None = None
    chosen_path: Path | None = None
    try:
        if brief.get("_inline_records"):
            df, dmeta = load_data(inline_records=brief["_inline_records"])
            snap = work / "inline_records_snapshot.csv"
            df.to_csv(snap, index=False, encoding="utf-8")
            dmeta = {**dmeta, "path": str(snap.resolve()), "sha256": sha256_file(snap), "bytes": snap.stat().st_size, "note": "Records were inline in case.json; a verbatim CSV snapshot was written to work/ for reproducible re-rendering."}
            chosen_path = snap
        elif brief.get("discovered_datasets"):
            # Prefer tabular CSV/TSV over DB if both present; otherwise first discovered.
            ds = sorted(brief["discovered_datasets"], key=lambda d: (0 if d["ext"] in {".csv", ".tsv"} else 1 if d["ext"] in {".xlsx", ".xls"} else 2, -d.get("bytes", 0)))
            chosen = ds[0]
            chosen_path = Path(chosen["path"])
            snapdir = work / "raw_snapshot"; snapdir.mkdir(parents=True, exist_ok=True)
            snap = snapdir / chosen_path.name
            try:
                if not snap.exists() or sha256_file(snap) != chosen["sha256"]:
                    shutil.copy2(chosen_path, snap)
            except Exception as exc:
                extra_limitations.append(f"Could not copy raw snapshot to work/raw_snapshot: {exc}")
            text_all = brief.get("_task_text_all", "")
            table = _choose_sqlite_table(chosen_path, text_all) if chosen["ext"] in {".db", ".sqlite", ".sqlite3"} else None
            df, dmeta = load_data(chosen_path, table=table)
            # Record snapshot for provenance without altering original metadata path.
            dmeta["snapshot_copy"] = str(snap.resolve()) if snap.exists() else None
        else:
            raise DataLoadError("No dataset was found. This skill never fabricates data. Check the official resources tab / input materials.")
    except Exception as exc:
        err_result = {"schema_version": "sci-data-viz-result/1.0", "skill": "sci-data-viz", "skill_version": SKILL_VERSION, "generated_at": now_utc(), "case_id": brief.get("case_id"), "status": "blocked_missing_or_unreadable_material", "summary": "Could not load a dataset for visualization; no scientific data were invented.", "error": f"{type(exc).__name__}: {exc}", "sources": [{"path": brief.get("input_path"), "task_path": brief.get("task_path")}], "uncertainty": ["Result is blocked, not successful."], "output_contract": brief.get("output_contract")}
        write_json(out / "result.json", err_result)
        if args.debug:
            traceback.print_exc()
        print(json.dumps(clean_json(err_result), ensure_ascii=False, indent=2))
        return 3
    profile = profile_dataframe(df, name=chosen_path.name if chosen_path else "dataset", source=dmeta)
    stats = batch_summary(df, profile)
    out_ev = out / "evidence"; out_ev.mkdir(parents=True, exist_ok=True)
    write_json(out_ev / "data_profile.json", profile); (out_ev / "data_profile.md").write_text(profile_to_markdown(profile), encoding="utf-8")
    write_json(out_ev / "descriptive_statistics.json", stats)
    write_json(work / "profile.json", profile); (work / "profile.md").write_text(profile_to_markdown(profile), encoding="utf-8")
    write_json(work / "descriptive_statistics.json", stats)
    write_json(out_ev / "input_provenance.json", {"source": dmeta, "brief": brief_for_disk(brief), "snapshot_copy": dmeta.get("snapshot_copy")})
    spec, plan = build_auto_specs(df, profile, brief, max_figures=args.max_figures)
    spec["case_id"] = brief.get("case_id")
    spec["data"] = {"path": str(chosen_path) if chosen_path else str(dmeta.get("path")), **({"table": dmeta.get("table")} if dmeta.get("table") else {}), **({"sql": dmeta.get("sql")} if dmeta.get("sql") and dmeta.get("format") == "sqlite_query" else {})}
    if dmeta.get("format") == "inline_json_records":
        spec["data"] = {"inline_records": brief["_inline_records"]}
    spec_path = work / "spec.auto.json"
    write_json(spec_path, {k: v for k, v in spec.items() if not k.startswith("_")})
    write_json(work / "chart_selection.json", plan); (work / "chart_selection.md").write_text(plan_to_markdown(plan), encoding="utf-8")
    write_json(out_ev / "chart_selection.json", plan)
    # Render using the in-memory frame directly so inline records also work.
    style = {**DEFAULT_STYLE, **spec.get("style", {})}
    records: list[dict[str, Any]] = []
    for i, fig in enumerate(spec["figures"], start=1):
        try:
            rec = render_figure(df, fig, style, out, i, source_label=chosen_path.name if chosen_path else "inline dataset")
            records.append(rec)
        except Exception as exc:
            if args.debug:
                raise
            records.append({"id": fig.get("id"), "index": i, "chart": fig.get("chart"), "title": fig.get("title", ""), "status": "error", "error": f"{type(exc).__name__}: {exc}", "exports": {}, "warnings": []})
    manifest = {"schema_version": "sci-data-viz-manifest/1.0", "generated_at": now_utc(), "case_id": brief.get("case_id"), "data": dmeta, "style": style, "figures": records,
                "counts": {"requested": len(spec["figures"]), "rendered": sum(1 for r in records if r.get("status") == "rendered"), "failed": sum(1 for r in records if r.get("status") != "rendered")}}
    write_json(out / "figures_manifest.json", manifest)
    rendered = [r for r in records if r.get("status") == "rendered"]
    if rendered:
        save_captions_md(out / "captions.md", rendered, chosen_path.name if chosen_path else "inline dataset")
    qa = qa_output(out)
    manifest["_out_dir"] = str(out)
    extra_limitations.append("No hidden/official golden values were available; only the supplied input was analysed.")
    if any(r.get("status") != "rendered" for r in records):
        extra_limitations.append("At least one planned figure failed; inspect failed_figures and figures_manifest.json.")
    result = build_result(manifest, profile, brief, status="partial", command=f"pubviz.py auto --input {inp} --work {work} --out {out}", spec_path=str(spec_path), extra_limitations=extra_limitations)
    result["qa_status"] = qa.get("status")
    result["next_actions"] = [
        "Read task.md and case.json output_contract; verify required artifact names/formats/fields.",
        "Review chart_selection.md and profile anomalies; adjust work/spec.auto.json (save as work/spec.json) or render an explicit spec.",
        "If figures meet the task, rerun render with the final spec, update status to success only after verifying all required deliverables.",
    ]
    write_json(out / "result.json", result)
    summary = {"status": "partial", "case_id": brief.get("case_id"), "dataset": dmeta.get("path"), "rows": int(len(df)), "columns": int(df.shape[1]), "figures_rendered": manifest["counts"]["rendered"], "figures_failed": manifest["counts"]["failed"], "out": str(out), "work": str(work), "qa_status": qa.get("status"), "qa_errors": qa.get("errors", []), "qa_warnings": qa.get("warnings", []), "figures": [{"index": r.get("index"), "id": r.get("id"), "chart": r.get("chart"), "title": r.get("title"), "exports": r.get("exports"), "warnings": r.get("warnings", [])} for r in records], "result_json": str((out / "result.json").resolve()), "note": "Generic baseline is marked partial until the agent verifies task alignment."}
    if args.debug:
        print(json.dumps(clean_json({"summary": summary, "profile": profile, "plan": plan}), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(clean_json(summary), ensure_ascii=False, indent=2))
    return 0 if manifest["counts"]["rendered"] > 0 else 2


def cmd_qa(args: argparse.Namespace) -> int:
    report = qa_output(args.output)
    print(json.dumps(clean_json(report), ensure_ascii=False, indent=2))
    return 0 if report.get("status") in {"pass", "pass_with_warnings"} else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pubviz.py", description="Publication-grade scientific data visualization toolkit (sci-data-viz skill).", formatter_class=argparse.RawDescriptionHelpFormatter, epilog="Typical runtime workflow:\n  python pubviz.py auto --input /input/case.json --work /app/work --out /app/output\n  # review, then optionally edit /app/work/spec.auto.json -> /app/work/spec.json\n  python pubviz.py render --spec /app/work/spec.json --out /app/output --work /app/work --input /input/case.json\n  python pubviz.py qa --output /app/output")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("doctor", help="Check Python packages and fonts.")
    p.add_argument("--json", action="store_true", help=argparse.SUPPRESS)
    p.set_defaults(func=cmd_doctor)
    p = sub.add_parser("inspect", help="Inspect case.json/task.md read-only and discover inputs/contract.")
    p.add_argument("--input", required=True, help="Path to case.json")
    p.add_argument("--task", help="Optional explicit task.md path")
    p.add_argument("--out", help="Directory for case_brief.json/.md")
    p.set_defaults(func=cmd_inspect)
    p = sub.add_parser("profile", help="Read-only data profiling and descriptive statistics.")
    p.add_argument("--data", required=True, help="CSV/TSV/TXT/XLSX/XLS/JSON/SQLite/Parquet path")
    p.add_argument("--table", help="SQLite table/view (default: largest table)")
    p.add_argument("--sql", help="Read-only SELECT/WITH query for SQLite")
    p.add_argument("--name", help="Dataset display name")
    p.add_argument("--out", required=True, help="Output directory for profile.json/.md and statistics")
    p.add_argument("--save-snapshot", action="store_true", help="Also write loaded_snapshot.csv")
    p.set_defaults(func=cmd_profile)
    p = sub.add_parser("recommend", help="Produce a chart-selection plan and draft spec from profile + task text.")
    p.add_argument("--profile", required=True, help="profile.json produced by `profile`")
    p.add_argument("--data", help="Original data path (for value-level role checks)")
    p.add_argument("--table"); p.add_argument("--sql")
    p.add_argument("--task-file", help="task.md or plain task text file")
    p.add_argument("--task-text", help="Task text directly")
    p.add_argument("--case-id")
    p.add_argument("--max-figures", type=int, default=4)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_recommend)
    p = sub.add_parser("render", help="Render an explicit declarative figure spec (spec.json).")
    p.add_argument("--spec", required=True, help="Path to spec JSON (see references/spec_format.md)")
    p.add_argument("--out", required=True, help="Final output directory (/app/output)")
    p.add_argument("--work", help="Work directory containing the spec; default: directory of spec")
    p.add_argument("--input", help="Optional /input/case.json for provenance/contract")
    p.add_argument("--task", help="Optional task.md path when --input is given")
    p.add_argument("--debug", action="store_true", help="Show tracebacks instead of recording figure errors")
    p.set_defaults(func=cmd_render)
    p = sub.add_parser("auto", help="Run the generic baseline: inspect, profile, plan, render, QA, result.json.")
    p.add_argument("--input", default="/input/case.json", help="Path to /input/case.json")
    p.add_argument("--task", help="Optional task.md path")
    p.add_argument("--work", default="/app/work", help="Scratch/evidence directory")
    p.add_argument("--out", default="/app/output", help="Final output directory")
    p.add_argument("--max-figures", type=int, default=4, help="Supplementary figure cap (explicit chart hints may raise it, max 8)")
    p.add_argument("--debug", action="store_true")
    p.set_defaults(func=cmd_auto)
    p = sub.add_parser("qa", help="Validate figures, captions, DPI/vector exports and baseline rules.")
    p.add_argument("--output", required=True)
    p.set_defaults(func=cmd_qa)
    args = ap.parse_args(argv)
    try:
        return int(args.func(args))
    except DataLoadError as exc:
        print(json.dumps({"status": "error", "error_type": "DataLoadError", "message": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 4
    except Exception as exc:
        if getattr(args, "debug", False):
            raise
        print(json.dumps({"status": "error", "error_type": type(exc).__name__, "message": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 5


if __name__ == "__main__":
    raise SystemExit(main())
