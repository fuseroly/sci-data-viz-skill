# Publication export, typography, accessibility and QA

## 1. Defaults (`DEFAULT_STYLE` in `scripts/viz_render.py`)

| Item | Default | Override |
|---|---|---|
| Canvas | 6.6×4.3 in double-column-like; allowed 1.5–20 in | `style.width_in/height_in` or per-figure |
| PNG | dpi=300 minimum; below 300 requests are raised to 300 unless `allow_low_dpi:true` (not recommended). Pixel size via bbox tight ≈ width×dpi, validated by PIL metadata | `dpi` |
| Vector | PDF + SVG for every figure by default | `formats:["png","pdf","svg"]` subset |
| Font stacks | DejaVu Sans → Noto Sans → Liberation Sans → Arial → Helvetica; CJK Noto Sans CJK SC/JP, Noto Sans SC, Source Han Sans, WenQuanYi, Microsoft YaHei, SimHei, PingFang SC, Heiti SC, Arial Unicode MS | `style.font_candidates/cjk_font_candidates`, `style.base_font_pt` |
| Font sizes | base 9 pt; title 10.5 pt bold left; axis label 9.5 pt; ticks 8 pt; annotation 7.8 pt | `base_font_pt`, `title_font_pt`, `label_font_pt`, `tick_font_pt`, `annotation_font_pt` |
| Lines/marks | axes 0.8 pt, line 1.6 pt, markers 5 pt, thin grid 0.55 pt alpha0.28 y-only, top/right spines removed | `line_width`, `axis_line_width`, `grid`, `grid_alpha` |
| Font embedding | PDF `pdf.fonttype=42` TrueType; PS type42; SVG `svg.fonttype="path"` outlines text as vector paths | rcParams in renderer |
| Metadata | PNG Title/Author/Description/Software; PDF Title/Author/Subject/Creator/Producer; SVG Title/Creator | automatic |
| White background | `figure.facecolor=white`, savefig facecolor white, opaque | automatic |

## 2. Journal/layout adaptation

- Single-column 3.5 in (≈88.9 mm) common; double-column 6.6–7.2 in (≈178 mm). Set width to target before font decisions; shrinking a wide figure later reduces effective pt size and readability.
- Keep smallest text ≥7 pt in final size; default ticks 8 pt. Long category names: shorten only with a legend/data dictionary, or use horizontal bars; rotate labels 35–40° only when needed.
- Constrained layout + `bbox_inches="tight", pad_inches=0.035` prevents clipping of long labels/annotations. Heatmap dynamically enlarges canvas for legible cells.
- Multi-panel: each figure currently one Axes; for composite panels, render panels separately with `panel_label` and consistent style/scales/colorbars, then compose in an editable layout tool/report (not included as binary in Skill submission). Do not merge plots from different scales without labels on each panel.
- SVG text becomes paths: portable and no missing-font glyphs, but text is not live-editable. PDF retains embedded TrueType fonts; PNG raster at 300+ dpi. Deliver all three for maximum reusability.
- Required names/formats from task override defaults. `output_name` controls basename; formats append extension.

## 3. Accessibility

- Okabe–Ito palette (1996; Wong, *Nature Methods* 8, 441, 2011) avoids red–green reliance.
- Redundant channels: markers per series (scatter, box strip, line, grouped box strip); line styles (line, hist strokes); hatch patterns (grouped bars, grouped boxes). Legends pair colour with these markers/hatches.
- Greyscale: luminance range of chromatic palette is reported in `qa_report.palette_audit`; redundant shape/hatch/line-style keeps series separable even when luminance is similar (e.g. orange/vermilion). Never rely on hue alone for a conclusion; annotate values (bar values, heatmap numbers, n under ticks).
- Check final render by eye at intended size; increase figure width/height or lower annotation count rather than tiny fonts.
- CVD/grayscale audit here is design-level, not a human usability study.

## 4. Automated QA (`viz_qa.py`)

`qa_report.json` records per figure:

- **PNG**: PIL opens/verifies, format PNG, pixel dimensions, DPI metadata both axes ≥299.0 (dpi=300 writes 300). Warn if smallest side <900 px.
- **PDF**: bytes>1500, header `%PDF-`, trailing `%%EOF`, count `/FontFile`, `/FontFile2`, `/FontFile3` references and `/BaseFont`. Missing font refs noted (could be outlined text) but not fatal. Our `pdf.fonttype=42` outputs embedded TrueType references.
- **SVG**: parses as XML, root `svg`, has width/height/viewBox, >0 `<path>` elements, `raster_image_elements==0`. Heatmap uses vector `QuadMesh` pcolormesh plus vector colorbar solids (`set_rasterized(False)`, 65 boundaries); continuous scatter colorbar likewise. Text outlines are paths.
- **Caption**: exists, ≥80 chars.
- **Bar baseline**: bar/bar_error/bar_count/barh records must have `zero_baseline=true`; bar with log axis raises during rendering.
- **Warnings propagation**: missing CJK font/glyphs, statistical test not run, KDE skipped small groups, >7 hue levels etc. are recorded per fig and in `result.json.uncertainty/anomalies`.
- Overall `pass`, `pass_with_warnings`, `fail`; exit 1 on fail (warnings still pass exit 0).

Automated QA proves files decode and required annotations/metadata exist; it does **not** prove the plot answers the task. Agent must view PNG and compare to task.md.

## 5. Reproducibility checklist

1. Original input sha256/bytes in manifest.sources and profile.source; auto copies raw snapshot to `work/raw_snapshot/` without changing original.
2. Final `work/spec.json` saved; result records path + sha256; versions of Python/numpy/pandas/scipy/matplotlib/Pillow recorded.
3. Random seed 20261218 for jitter/subsample; rest deterministic.
4. Evidence: `evidence/data_profile.json|md`, `descriptive_statistics.json`, `*_summary.csv`, heatmap `*_correlation_matrix.csv`, `figures_manifest.json`, `captions.md`, `qa_report.json`, `work/chart_selection.json|md`, `work/spec.json`.
5. Raw missing/outliers/duplicates and all applied filters logged; no hidden cleaning.
