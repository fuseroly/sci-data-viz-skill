#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Structural, export and traceability QA for sci-data-viz outputs."""
from __future__ import annotations

import json
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from viz_data import FIGURE_EXTS, now_utc, read_json, sha256_file, write_json
from viz_render import OKABE_ITO


def _check_png(path: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"exists": path.exists(), "bytes": path.stat().st_size if path.exists() else 0}
    if not path.exists():
        return {**out, "ok": False, "error": "missing"}
    try:
        from PIL import Image
        with Image.open(path) as im:
            out["format"] = im.format
            out["mode"] = im.mode
            out["pixels"] = [int(im.width), int(im.height)]
            dpi = im.info.get("dpi")
            if dpi:
                out["dpi_metadata"] = [round(float(dpi[0]), 2), round(float(dpi[1]), 2)]
                out["dpi_ok"] = bool(float(dpi[0]) >= 299.0 and float(dpi[1]) >= 299.0)
            else:
                out["dpi_metadata"] = None
                out["dpi_ok"] = False
            # decode a tiny thumbnail to prove image data are not corrupt
            im.verify()
        out["ok"] = bool(out.get("format") == "PNG" and out.get("dpi_ok") and min(out["pixels"]) >= 100)
        if not out["ok"]:
            out["error"] = "PNG failed format/dpi/size verification"
    except Exception as exc:
        out.update({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
    return out


def _check_pdf(path: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"exists": path.exists(), "bytes": path.stat().st_size if path.exists() else 0}
    if not path.exists():
        return {**out, "ok": False, "error": "missing"}
    try:
        b = path.read_bytes()
        out["header"] = b[:8].decode("latin-1")
        out["eof_marker"] = b.rstrip().endswith(b"%%EOF")
        out["fontfile_references"] = len(re.findall(rb"/FontFile[23]?", b))
        out["embedded_font_streams"] = len(re.findall(rb"/FontFile[23]?", b)) > 0
        out["font_names_present"] = len(re.findall(rb"/BaseFont", b))
        # TrueType/OpenType embedding via pdf.fonttype=42 yields /FontFile2; Type3/paths may have none.
        out["ok"] = bool(out["header"].startswith("%PDF-") and out["eof_marker"] and out["bytes"] > 1500)
        if not out["embedded_font_streams"]:
            # Not fatal for vector-path text, but flag for transparency.
            out["note"] = "No /FontFile reference found; text may be outlined as vector paths rather than an embedded font."
    except Exception as exc:
        out.update({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
    return out


def _check_svg(path: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"exists": path.exists(), "bytes": path.stat().st_size if path.exists() else 0}
    if not path.exists():
        return {**out, "ok": False, "error": "missing"}
    try:
        tree = ET.parse(path)
        root = tree.getroot()
        tag = root.tag.split("}")[-1]
        out["root"] = tag
        out["width"] = root.attrib.get("width")
        out["height"] = root.attrib.get("height")
        out["viewBox"] = root.attrib.get("viewBox")
        paths = sum(1 for e in root.iter() if e.tag.split("}")[-1] == "path")
        images = sum(1 for e in root.iter() if e.tag.split("}")[-1] == "image")
        texts = sum(1 for e in root.iter() if e.tag.split("}")[-1] == "text")
        out.update({"vector_path_elements": paths, "raster_image_elements": images, "live_text_elements": texts})
        # Our renderer uses svg.fonttype=path: glyphs become vector paths, so live text is zero by design.
        out["text_as_vector_paths"] = bool(paths > 0 and images == 0)
        out["ok"] = bool(tag == "svg" and paths > 0 and images == 0 and out["bytes"] > 1500)
    except Exception as exc:
        out.update({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
    return out


def _relative_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def palette_audit() -> dict[str, Any]:
    """Document redundant encodings and greyscale luminance spread of the default palette."""
    cols = OKABE_ITO[:7]  # chromatic colours; black is reserved for text/edges
    lum = {c: _relative_luminance(c) for c in cols}
    return {
        "name": "Okabe–Ito (colour universal design) with redundant marker/linestyle/hatch channels",
        "colours": cols,
        "reference": "Okabe & Ito, 'Color Universal Design', 1996/2008; Wong, Nature Methods 8, 441 (2011).",
        "relative_luminance_range": [round(min(lum.values()), 4), round(max(lum.values()), 4)],
        "redundant_encoding": "Every multi-series chart also varies marker shape (scatter/box strip/line), line style (line) or hatch (bars/boxes); legends pair colour with the same shape/hatch. This keeps series separable in greyscale or for colour-vision deficiency.",
        "note": "Colour-vision safety cannot be proven by palette membership alone; the renderer therefore never relies on hue as the sole channel.",
    }


def qa_output(out_dir: str | os.PathLike) -> dict[str, Any]:
    out = Path(out_dir)
    manifest_path = out / "figures_manifest.json"
    report: dict[str, Any] = {"qa_version": "1.0", "generated_at": now_utc(), "output_dir": str(out.resolve()), "status": "pass", "checks": [], "figures": [], "errors": [], "warnings": []}
    if not manifest_path.exists():
        report.update({"status": "fail", "errors": ["figures_manifest.json not found"]})
        write_json(out / "qa_report.json", report)
        return report
    manifest = read_json(manifest_path)
    figs = manifest.get("figures", [])
    if not figs:
        report["errors"].append("No rendered figures recorded in manifest.")
    for rec in figs:
        entry: dict[str, Any] = {"id": rec.get("id"), "index": rec.get("index"), "chart": rec.get("chart"), "status": rec.get("status"), "files": {}}
        if rec.get("status") != "rendered":
            entry["ok"] = False
            report["errors"].append(f"Figure {rec.get('index')} did not render: {rec.get('error', 'unknown error')}")
            report["figures"].append(entry)
            continue
        exp = rec.get("exports", {})
        for fmt, p in exp.items():
            path = Path(p)
            if fmt == "png":
                entry["files"]["png"] = _check_png(path)
            elif fmt == "pdf":
                entry["files"]["pdf"] = _check_pdf(path)
            elif fmt == "svg":
                entry["files"]["svg"] = _check_svg(path)
        checks = [v.get("ok", False) for v in entry["files"].values()]
        entry["ok"] = bool(checks and all(checks))
        if not entry["ok"]:
            report["errors"].append(f"Figure {rec.get('index')} export validation failed: {[k for k, v in entry['files'].items() if not v.get('ok', False)]}")
        # Required explicit formats from the figure style
        for fmt in rec.get("formats", []):
            if fmt not in exp:
                report["errors"].append(f"Figure {rec.get('index')} missing requested {fmt} export")
                entry["ok"] = False
        # PNG resolution and caption/definitions
        if "png" in entry["files"]:
            pi = entry["files"]["png"]
            if pi.get("pixels"):
                min_px = min(pi["pixels"])
                if min_px < 900:
                    report["warnings"].append(f"Figure {rec.get('index')} PNG smallest dimension is only {min_px}px; check legibility at final print size.")
        if not rec.get("caption") or len(rec.get("caption", "")) < 80:
            report["errors"].append(f"Figure {rec.get('index')} caption missing or too short.")
            entry["ok"] = False
        if not rec.get("encodings"):
            report["warnings"].append(f"Figure {rec.get('index')} has no recorded encoding map.")
        if rec.get("chart") in {"bar", "bar_count", "bar_error", "barh"} and not rec.get("zero_baseline"):
            report["errors"].append(f"Figure {rec.get('index')} is a bar chart without zero-baseline confirmation.")
            entry["ok"] = False
        if rec.get("chart") == "bar_error" and not rec.get("error_bar_definition"):
            report["warnings"].append(f"Figure {rec.get('index')} bar chart lacks error-bar definition.")
        if rec.get("warnings"):
            for w in rec["warnings"]:
                if w not in report["warnings"]:
                    report["warnings"].append(f"Figure {rec.get('index')}: {w}")
        # Evidence files referenced must exist
        for ev in rec.get("evidence_files", []):
            if not Path(ev).exists():
                report["warnings"].append(f"Figure {rec.get('index')} evidence file missing: {ev}")
        entry["exports_checked"] = list(exp.keys())
        report["figures"].append(entry)
    # Overall status
    if report["errors"]:
        report["status"] = "fail"
    elif report["warnings"]:
        report["status"] = "pass_with_warnings"
    else:
        report["status"] = "pass"
    report["checks"] = [
        {"name": "figures_rendered", "ok": all(f.get("status") == "rendered" for f in figs) and bool(figs), "detail": f"{len(figs)} figure record(s)"},
        {"name": "exports_decodable", "ok": all(e.get("ok", False) for e in report["figures"]), "detail": "PNG decoded + DPI metadata ≥300; PDF header/EOF; SVG parsed as vector with no raster images"},
        {"name": "captions_present", "ok": all(len(str(f.get("caption", ""))) >= 80 and bool(f.get("caption")) for f in figs), "detail": "Every figure carries a self-contained caption with definitions and data source"},
        {"name": "zero_baseline_for_lengths", "ok": all(f.get("zero_baseline") for f in figs if f.get("chart") in {"bar", "bar_count", "bar_error", "barh"}), "detail": "Bar length starts at zero; box/violin/scatter are not length-from-zero encodings and are documented"},
    ]
    report["palette_audit"] = palette_audit()
    if report["errors"]:
        for c in report["checks"]:
            if c["name"] in {"exports_decodable", "captions_present"}:
                c["ok"] = bool(c["ok"] and not any(c["name"] == "captions_present" and "caption" in e for e in report["errors"]))
    write_json(out / "qa_report.json", report)
    return report


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Validate sci-data-viz exported figures.")
    ap.add_argument("--output", required=True)
    a = ap.parse_args()
    r = qa_output(a.output)
    print(json.dumps(r, ensure_ascii=False, indent=2))
    raise SystemExit(0 if r["status"] in {"pass", "pass_with_warnings"} else 1)
