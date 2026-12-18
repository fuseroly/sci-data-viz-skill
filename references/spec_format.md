# Declarative figure specification (`spec.json`)

`pubviz.py render --spec spec.json` reads a UTF-8 JSON object. `auto` writes a draft `work/spec.auto.json` in this format; copy/edit it to `work/spec.json` as the final auditable representation. Text fields accept English/Chinese; Unicode is preserved.

## 1. Top level

```json
{
  "schema_version": "sci-data-viz-spec/1.0",
  "case_id": "my-case-id",
  "data": {"path": "/input/data.csv"},
  "style": {"width_in": 6.6, "height_in": 4.3, "dpi": 300, "formats": ["png", "pdf", "svg"], "base_font_pt": 9, "error": "sd", "seed": 20261218},
  "figures": [ {"id": "fig1", "chart": "histogram", "x": "column_name"} ]
}
```

- `data.path`: CSV/TSV/TXT/XLSX/XLS/JSON/SQLite(.db/.sqlite/.sqlite3)/Parquet. Relative paths resolve against current working dir, directory of spec/`--work`, its parent, then `/input`.
- SQLite alternative: `{"path":"/input/x.sqlite","table":"measurements"}` or `{"path":"/input/x.sqlite","sql":"SELECT ... FROM ... WHERE ..."}`. SQL must be one read-only `SELECT`/`WITH`; no PRAGMA/ATTACH/INSERT/UPDATE/DELETE/stacked statements. Default table = largest table.
- Inline records: `{"inline_records":[{"a":1,"b":2}, ...]}` for small JSON-extracted tables. `auto` snapshots inline records to `work/inline_records_snapshot.csv` and records provenance.
- `case_id`: copied to manifest/result; final `result.json.case_id` must match official input. When `render --input /input/case.json` is supplied, `result.output_contract` and source hashes come from that file; manifest uses spec.case_id, so set it correctly.
- `style`: see table §3. Unknown style keys are ignored. Per-figure `style:{...}` and top-level keys matching style names override global for that figure.

## 2. Figure object (common fields)

| Field | Type | Meaning |
|---|---|---|
| `id` | str | Short unique identifier (default `figNN`) |
| `chart` | str | See §4. Aliases `hist`, `histogram`, `boxplot`, `bar_error`, `scatter`, `regression`/`reg`, `heatmap_corr`/`corr`, `ecdf`, etc. |
| `output_name` | str | Basename without extension (default `figNN_<id>`); may include relative subdirectory inside `--out`, not `..`/absolute. All requested formats produced. Explicit names from task (e.g. `figure1`) should be used here. |
| `title` | str | Figure title; default descriptive from variables. Avoid causal claims. |
| `xlabel`,`ylabel`,`colorbar_label`,`legend_title` | str | Explicit axis/legend text including units; default from column names + cosmetic unit hints for the three UCI-like snapshots. Units not supplied by data dictionary/hints stay unstated rather than invented. |
| `panel_label` | str | e.g. `"a"` → title becomes `(a) …` for multi-panel numbering. |
| `caption` | str | Optional custom caption base. Engine still appends automatic data/definition source text; custom should not contradict measured stats. Usually let engine generate and edit wording in final result if needed. |
| `x`,`y`,`hue`,`columns`,`size` | str/list | Column role mapping. See per-chart table. `hue` categorical (or continuous for scatter, producing colorbar). `columns` for heatmap list. `size` optional numeric marker-area encoding for scatter. |
| `error` | str | `sd`\|`se`\|`ci95`\|`none` for bar_error/line; default style.error=`sd`. IQR bars rejected → use box/violin. |
| `stats_test` | bool/str | `false` default; `true`→auto; `"welch_t"`,`"student_t"`,`"mann_whitney"`,`"anova_oneway"`,`"kruskal"`,`"chi_square"`; for bar counts `"chi_square"`/true. |
| `show_points` | bool | box_strip: overlay jittered raw observations (default true for box_strip/violin? violin ignores); `max_points` default 800 per group for visual drawing only; n in stats always full. |
| `order`,`hue_order` | list | Explicit category order for x / hue. Numeric x levels sort ascending by default; strings preserve first-appearance order unless order given. |
| `palette` | list/dict | Override Okabe–Ito; dict `{ "DrugA":"#0072B2" }` keeps semantics fixed across figures; list cycles. Use colourblind-safe choices and redundant channels. |
| `filter` | dict/list | Row subset applied before plotting only: `{"column":"sex","op":"in","value":["F","M"]}`. Operators `== != > >= < <= in notin contains notna isna between`. Logged in manifest `filter_log`; raw file untouched. |
| `formats` | list | e.g. `["png","pdf","svg"]`; subset override. |
| `width_in`,`height_in`,`dpi` | number | Per-figure size/DPI. |
| `rationale` | dict | Optional explanation recorded in manifest/result. Auto fills purpose/why/avoid and predictor selection. |

Not every chart uses every field. Unknown extra fields are ignored (so `/input/case.json`-style fields can be kept as annotations but not interpreted).

## 3. Style keys (`style` or top-level figure override)

`width_in` 6.6, `height_in` 4.3, `dpi` 300, `formats` ["png","pdf","svg"], `base_font_pt` 9.0, `title_font_pt` 10.5, `label_font_pt` 9.5, `tick_font_pt` 8.0, `annotation_font_pt` 7.8, `line_width` 1.6, `axis_line_width` 0.8, `grid` "y" (also "x","both","none"), `grid_alpha` 0.28, `seed` 20261218, `error` "sd", `alpha` 0.72, `font_candidates`, `cjk_font_candidates`, `palette` "okabe-ito". PNG dpi<300 is raised to 300 unless `allow_low_dpi:true` (not recommended). `hex_to_rgb` not needed.

## 4. Chart types

### `histogram` / `density` / `ecdf`

- Required: `x` numeric.
- Optional hue: categorical ≤12 for hist/ecdf; density independent curves max8 and each group needs ≥3 observations with nonzero variance.
- `histogram`: `bins` positive integer or `"auto"` (Freedman–Diaconis/Sturges clamp); `density` bool default false (count axis); `kde` only active when density=true; `show_summary` bool default true (single group inset n/mean/SD/median); `fill_alpha` default0.16 for hue overlays. Hue hist uses common bin edges for honest comparison, step outlines with distinct colours/line styles. Count-axis histogram does not overlay density curves on wrong scale. Caption reports bin count/excluded n; no error bars.
- `density`: Gaussian KDE per group, Scott bandwidth (`bw_method` can override with float), grid 256 points over observed group range; fill is visual only, no CI band. Small/constant groups skipped with warning; if none valid falls back to density-scaled histogram and records warning. Not for inference.
- `ecdf`: empirical cumulative probability 0–1, step lines per hue, no smoothing; `show_summary` not used. Caption excluded n.

```json
{"id":"hist1","chart":"histogram","x":"response_score","hue":"treatment","bins":12}
```

### `box_strip` / `box` / `boxplot` / `violin`

- Required: `y` numeric. Optional `x` grouping categorical/discrete; optional `hue` second grouping categorical ≤8 levels. If x omitted and hue given, boxes per hue; if both omitted one box.
- `show_points` default true except chart `box`/`violin`; `point_size` optional; `max_points` default800; `box_width` default0.62 single/0.72 grouped; `stats_test` applies across all displayed groups; two groups → exact p bracket; >2 → omnibus inset.
- Boxes: Q1–Q3, center median, whiskers 1.5×IQR, no outliers deleted; strip overlays raw points jittered deterministic. Violin: Gaussian KDE per group, median line; caption states bandwidth/multimodality caveats. Colour and hatch/marker redundant for hue.

```json
{"id":"box1","chart":"box_strip","x":"Age","y":"Compressive strength","show_points":true,"stats_test":"auto","error":null}
```

### `bar` / `bar_error` / `barh`

- `x`: categorical/discrete grouping. `y`: numeric column → **summary mode** arithmetic mean per group with error bars (`bar_error`; chart `bar` with numeric y is routed to summary mean±error too). `y` omitted/null or `"count"` → **count mode** raw frequencies per category, optionally grouped by `hue`; chart=`bar`/`barh`.
- `hue` (summary or count): second grouping ≤8 levels → dodged bars. Error `sd/se/ci95/none`; default sd. `stats_test` in summary mode runs across displayed groups; in count mode with hue runs χ² independence on table of counts. `order` controls category order; `hue_order` series order. `annotate_values` default true (counts as integers; means short numeric if ≤16 bars); `show_n_ticks` default true (n under categories when ≤12 x levels).
- `barh`: one series only (hue multiple raises); horizontal bars sorted per `order` (auto sorts means ascending→largest top); `bar_height` default0.62. Headroom extends for labels. Zero baseline. `bar_error`/`barh` support error bars except none. `logy` on vertical bars / `logx` on horizontal raises error.

```json
{"id":"means","chart":"bar_error","x":"treatment","y":"response_score","error":"sd","stats_test":"welch_t"}
{"id":"counts","chart":"bar","x":"treatment","y":null,"hue":"sex","stats_test":"chi_square"}
{"id":"rank","chart":"barh","x":"treatment","y":"response_score","error":"none"}
```

### `line`

- Required `x` (datetime/numeric/ordered category), `y` numeric. Optional `hue` ≤12. Replicate y at same x within series → arithmetic mean marker, error bars by `error` (`sd` default, `se`,`ci95`,`none`); single obs per x → no error bars. Numeric/datetime x uses actual numeric positions; categorical/string x uses ordered indices and tick labels (explicit `order` respected). `annotate_last` bool annotates last mean; `linestyle` str optional overrides all series style? Omit to let each series vary by index; `marker` fixed by series index. Caption: connecting lines are visual guide across ordered x, not interpolation/fitted trend; excluded n.

```json
{"id":"trend","chart":"line","x":"time_h","y":"response_score","hue":"treatment","error":"se"}
```

### `scatter` / `regression`

- Required numeric `x`,`y`. `hue` optional: categorical ≤12 → colours+markers and legend; numeric with >8 unique values → continuous viridis colorbar. `size` optional numeric → marker area scaled 18–180 (legend keys min/mid/max); if both categorical hue and size, size not applied to categorical branch (currently ignored; use single hue). `alpha` optional capped for overplotting. `point_size` area points² default by n.
- `scatter`: default `fit:false`; set `fit:true` to overlay OLS. `regression`: default `fit:true`; set false for pure scatter. `ci_band` default true → shaded 95% mean-response CI band. `show_stats` default true → inset equation/R²/r/p/n; grouped fits compact R²/p per group inset. `stats_loc` `"upper left"` etc. `logx`/`logy` false default; nonpositive values with log → error. `marker` for single series.
- `fit:true` categorical hue fits separate OLS per group with ≥3 complete pairs; overall fit only for single/continuous hue. No formal slope-homogeneity test done; state limitation. Caption full coefficients/CIs/assumptions. Evidence stats `fits`.

```json
{"id":"reg1","chart":"regression","x":"Cement content","y":"Compressive strength","hue":null,"fit":true,"ci_band":true}
{"id":"scat1","chart":"scatter","x":"petal_length","y":"petal_width","hue":"species","fit":false}
```

### `heatmap_corr`

- `columns`: list of ≥2 numeric columns (≤24) or `x` list; omitted → auto numeric continuous non-identifier. `method`: `"pearson"` default or `"spearman"`. `tick_labels` optional display labels; `cmap` optional diverging colormap. `figsize` auto expands to fit labels. Shows lower triangle + diagonal, upper triangle intentionally NaN/blank symmetric duplicate; printed values 2 decimals including diagonal1.00; diverging scale fixed −1…+1, centred0, colorbar vector labeled method & range. Pairwise-complete per pair with n_min–n_max recorded; writes `evidence/<stem>_correlation_matrix.csv`. No p-value per cell; caption warns correlation≠causation/nonlinear.

```json
{"id":"corr","chart":"heatmap_corr","columns":["Alcohol","Flavanoids","Color intensity"],"method":"spearman"}
```

## 5. Output naming and multi-figure

`output_name:"figure1"` + formats["png","pdf","svg"] → `figure1.png`, `.pdf`, `.svg` directly under `--out`. Evidence summaries → `--out/evidence/figure1_summary.csv`. Each figure is one Axes/figure; multiple entries produce multiple files numbered `manifest.figures[].index`. Same `output_name` would overwrite; keep unique. To make a composite multi-panel figure, render consistent panels then compose outside; record composition in work notes. Never put official prepared answers in Skill resources.

## 6. Worked minimal example

`examples/minimal_spec.json` + `examples/synthetic_example.csv` (synthetic, illustrative only):

```json
{
  "schema_version": "sci-data-viz-spec/1.0",
  "case_id": "illustrative-synthetic-example",
  "data": {"path": "synthetic_example.csv"},
  "style": {"width_in": 6.6, "height_in": 4.3, "dpi": 300, "formats": ["png", "pdf", "svg"], "base_font_pt": 9},
  "figures": [{
    "id": "fig1", "output_name": "fig1_response_by_treatment", "chart": "box_strip",
    "x": "treatment", "y": "response_score", "show_points": true, "stats_test": "auto",
    "title": "Response score by treatment group (illustrative synthetic data)",
    "xlabel": "Treatment group", "ylabel": "Response score (points)"
  }]
}
```

Run from any directory (paths relative to spec dir or pass absolute):

```bash
python /skills/weekly-skill/scripts/pubviz.py render --spec /skills/weekly-skill/examples/minimal_spec.json --out /app/work/example_run --work /app/work/example_work
```

This is an illustrative synthetic run, not a formal case answer.
