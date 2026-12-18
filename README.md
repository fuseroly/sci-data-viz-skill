# sci-data-viz

**English** · [简体中文](README.zh-CN.md)

`sci-data-viz` is a reusable Agent Skill for turning structured research data into publication-grade figures that stay traceable to their source values. It combines an agent-facing workflow with a deterministic Python toolkit: inspect the task and inputs, profile the data without altering it, choose charts by data role and analytical intent, render annotated figures, export publication formats, and record reproducible evidence.

The project was developed for the Agentic Science Playground challenge [`challenge-9562cc8d` — Research Data Visualization](https://play.bohrium.com/#challenge/challenge-9562cc8d). It is also usable directly as a local command-line tool.

## Project positioning

Scientific visualization fails not only because of poor styling, but because of broken reasoning chains: silent missing-value handling, a chart type that does not fit the data, a truncated baseline, an unexplained error bar, inaccessible colour encoding, unreadable exports, or results that cannot be reproduced.

This repository addresses that full chain. It is **a runnable Skill, not a collection of plotting tips and not a bank of prepared answers**.

What the project is:

- An agent workflow defined in [`SKILL.md`](SKILL.md).
- A working Python CLI and rendering engine under [`scripts/`](scripts/).
- Explicit rules, specifications, examples, and quality checks under [`references/`](references/) and [`examples/`](examples/).
- A reproducible pipeline that records what was plotted, how, and with what uncertainty.

What it is not:

- It does not replace statistical consulting, causal inference, experimental design, or journal-specific copy editing.
- It does not include official evaluation cases or claim an official competition score.

## Core capabilities

### Read-only data handling and profiling

- Loads CSV, TSV/TXT, Excel (`.xlsx`/`.xls`, optional engines), JSON, SQLite databases, Parquet (when a pandas engine is available), and small inline JSON record sets.
- Handles common text encodings and delimiter detection; SQLite access is read-only (`mode=ro` and `PRAGMA query_only`), with `SELECT`/`WITH`-only input guards.
- Profiles every column: effective type and role, missing counts, exact duplicate rows, unique counts, numeric summary statistics, and IQR outlier diagnostics.
- **No silent cleaning:** it does not impute missing values, delete outliers, or drop duplicates automatically. Per-figure exclusions for missingness are counted and reported in captions, manifests, and `result.json`.
- Recognises Chinese and English date-like column names, optional date strings, numeric-looking text, identifiers, constants, and discrete group-code columns.

### Publication-grade charts

Implemented chart types include:

- Histograms (shared bins for overlays), Gaussian KDE density curves, and empirical CDF (ECDF).
- Box-and-whisker plots with optional deterministic jittered raw observations; violin plots with median lines.
- Zero-baseline bar charts for counts and group means, including grouped bars with hatch patterns, error bars, and horizontal ranked bars.
- Line charts with optional error bars for repeated x values; real numeric or datetime spacing where applicable.
- Scatter plots, optional marker-area encoding, and simple ordinary least-squares (OLS) regression with a 95% confidence band for the fitted mean response.
- Annotated lower-triangular Pearson or Spearman correlation heatmaps with a fixed diverging colour scale from −1 to +1.

Automatic planning is a transparent baseline, not a substitute for reading the task: `auto` interprets task keywords and column roles, proposes a draft spec, and marks its result as `partial` until an agent verifies it against the task contract.

### Statistics and honest annotation

- Descriptive statistics: n, arithmetic mean, sample SD, SEM, 95% t-based CI of the mean, median, quartiles, IQR, min/max.
- Group comparisons when requested: Welch or Student t-test, Mann–Whitney U, one-way ANOVA, Kruskal–Wallis, and Pearson χ² independence test for count tables.
- Effect sizes and assumption notes: Hedges' g, rank-biserial correlation, η², ε², Cramér's V, expected-cell diagnostics for χ².
- Correlation: Pearson, Spearman, and Kendall tau in the statistics module; heatmaps support Pearson and Spearman.
- Simple linear OLS with slope/intercept, slope 95% CI, R², adjusted R², residual SD, p-value, n, and mean-response CI band.
- Error-bar types are explicit: SD, SEM, 95% CI, or none. Unsupported/inapplicable requests (for example, a two-group t-test on three groups, or IQR bars around a mean) are refused or recorded as not run instead of being mislabelled.

### Encoding, readability, and captions

- Okabe–Ito colourblind-friendly chromatic palette with redundant marker shape, line style, and hatch channels; legends repeat the same mappings.
- Bars encode magnitude by length from zero on a linear scale; log-scale bars and invalid log transforms are rejected explicitly.
- Configurable publication defaults: 300 dpi PNG with DPI metadata, PDF using TrueType embedding (`pdf.fonttype=42`), and SVG with text as vector paths.
- Fully vector heatmaps and colour bars (`pcolormesh`, non-rasterised colour-bar solids); QA checks SVG for embedded raster images.
- Automatic CJK font discovery among installed fonts, with explicit warnings for missing glyphs or missing CJK fonts.
- Captions are generated from measured results and include: what is shown, encodings, error-bar/band definitions, sample sizes, excluded rows, statistical tests/effect sizes when run, data source, and interpretation limits.

### Reproducible evidence and QA

- Every render writes `figures_manifest.json`, self-contained `captions.md`, `qa_report.json`, `result.json`, a data profile, descriptive statistics, and machine-readable per-figure evidence tables.
- Provenance includes input SHA-256, file format/encoding, software versions, fixed random seed, saved editable spec, and a raw snapshot copy when the automated workflow runs.
- QA validates PNG decoding and DPI metadata, PDF structure and font references, SVG structure/vector-only content, caption presence, and zero-baseline records for bars.
- A structured `result.json` records `case_id`, status, primary results, sources, evidence paths, uncertainty, anomalies, change log, and reproducibility information.

## Requirements and installation

- Python 3.10 or newer.
- Core dependencies: `numpy`, `pandas`, `scipy`, `matplotlib`.
- Optional: `Pillow` for PNG QA metadata, `openpyxl` for `.xlsx`, `xlrd` for legacy `.xls`.
- SQLite support uses Python's standard library.

```bash
git clone https://github.com/fuseroly/sci-data-viz-skill.git
cd sci-data-viz-skill
python -m pip install -r requirements.txt
python scripts/pubviz.py doctor
```

Local validation in this repository used Python 3.15.2 with numpy 2.5.5, pandas 3.1.2, scipy 1.18.1, matplotlib 3.11.2, and Pillow 13.0.0. `requirements.txt` lists lower bounds rather than pinning those exact versions.

## Quick start

### 1. Run the bundled illustrative example

The files in [`examples/`](examples/) are **synthetic examples only** and are not official case data.

```bash
python scripts/pubviz.py render \
  --spec examples/minimal_spec.json \
  --out build/example \
  --work build/example-work
```

This renders `fig1_response_by_treatment.png`, `.pdf`, and `.svg` from `synthetic_example.csv`, generates captions and evidence tables, runs QA, and writes `build/example/result.json`. See [`examples/EXAMPLE_OUTPUT.md`](examples/EXAMPLE_OUTPUT.md) for the illustrative output; `build/` is ignored by Git.

### 2. Use the Skill in an agent runtime

When installed by the evaluator at `/skills/weekly-skill`, the standard workflow is:

```bash
python /skills/weekly-skill/scripts/pubviz.py doctor
python /skills/weekly-skill/scripts/pubviz.py inspect --input /input/case.json --out /app/work

# Generic baseline: profile, draft plan, render, QA, honest "partial" result
python /skills/weekly-skill/scripts/pubviz.py auto \
  --input /input/case.json --work /app/work --out /app/output

# After reviewing task.md, output_contract, work/profile.md and work/chart_selection.md,
# copy work/spec.auto.json to work/spec.json, edit it, then render the verified version.
python /skills/weekly-skill/scripts/pubviz.py render \
  --spec /app/work/spec.json --out /app/output --work /app/work \
  --input /input/case.json --task /input/task.md

python /skills/weekly-skill/scripts/pubviz.py qa --output /app/output
```

The task's `output_contract` is authoritative for exact filenames, formats, and fields. The automated baseline is explicitly `partial`; an agent must check task alignment before treating results as final.

### 3. Command overview

| Command | Purpose |
|---|---|
| `doctor` | Check installed packages and available fonts (including CJK candidates). |
| `inspect` | Read `case.json`/`task.md` only; discover data files, inline records, output contract, and mentioned output names. |
| `profile` | Read-only profiling and descriptive statistics for a dataset; optional loaded snapshot. |
| `recommend` | Produce a chart-selection record and draft spec from a profile and task text. |
| `render` | Render an explicit spec, write exports/captions/manifest/QA/`result.json`. |
| `auto` | Run the generic baseline end to end; marks its result as `partial`. |
| `qa` | Re-run structural/export/caption/baseline checks on an output directory. |

Full field documentation is in [`references/spec_format.md`](references/spec_format.md); CLI details and caveats are in [`references/cli_and_examples.md`](references/cli_and_examples.md).

## Repository layout

| Path | Contents |
|---|---|
| [`SKILL.md`](SKILL.md) | Agent-facing Skill contract: YAML metadata, five-phase workflow, hard rules, anomaly matrix, scope boundaries, resource map. |
| [`SUBMISSION.md`](SUBMISSION.md) | Competition write-up (in Chinese): problem, solution, local validation evidence, honest disclosures. |
| [`scripts/pubviz.py`](scripts/pubviz.py) | Main CLI. |
| [`scripts/viz_data.py`](scripts/viz_data.py) | Read-only loaders, SQLite guards, profiling, descriptive helpers, JSON utilities. |
| [`scripts/viz_stats.py`](scripts/viz_stats.py) | Statistics, effect sizes, tests, correlation matrices, OLS and confidence bands. |
| [`scripts/viz_render.py`](scripts/viz_render.py) | Matplotlib rendering engine, theme, annotations, captions, publication exports. |
| [`scripts/viz_qa.py`](scripts/viz_qa.py) | Export/caption/baseline/palette QA. |
| [`references/`](references/) | Detailed chart-selection, statistics/caption, export/QA, spec-format, and CLI documentation; cosmetic dataset label hints. |
| [`examples/`](examples/) | Deterministic synthetic CSV, minimal spec, and clearly labelled illustrative output. |
| [`requirements.txt`](requirements.txt) | Python dependency lower bounds and optional packages. |
| [`.gitignore`](.gitignore) | Ignores credentials/certificates, environments, caches, build artefacts, runtime outputs, and generated binary documents. |
| `README.md`, `README.zh-CN.md` | English and Simplified Chinese project overviews. |

## Competition highlights

The challenge asks for a reusable Skill that improves scientific data visualization in real execution, not just prose advice. This repository targets the five suggested directions in one runnable pipeline:

1. **Chart selection** — role- and intent-based recommendations with explicit anti-patterns.
2. **Encoding** — principled position/length mappings, colourblind-friendly palette plus redundant channels, explicit baseline and log-axis rules.
3. **Annotation and captions** — self-contained captions generated from the same statistics used to draw the figure.
4. **Readability** — accessible defaults, minimum font guidance, CJK handling, vector/300 dpi exports.
5. **Publication export and reproducibility** — validated PNG/PDF/SVG outputs, evidence tables, manifests and saved specs.

It further adds capabilities that generic one-off plotting scripts usually lack:

- machine-readable error-bar definitions and statistical annotations;
- a QA layer that inspects exported files instead of trusting the plotting call;
- honest handling of missing data, unsupported tests, unsuitable chart requests, and failed figures;
- a separation between a fast generic baseline (`partial`) and an agent-verified final spec/render.

### Local validation snapshot

The following checks were run on **synthetic local fixtures only**. They are not official cases, official whiteboard comparisons, or an official competition score.

| Synthetic fixture / test | Observed local result |
|---|---|
| Concrete-style CSV, 241 rows including missing values and a duplicate row | 4/4 figures rendered, QA `pass` |
| Wine-style SQLite database, 178 rows × 14 columns, multiple tables | 4/4 figures rendered, QA `pass`; heatmap and colour bars passed vector-only SVG checks |
| Iris-style CSV, 150 rows | 3/3 figures rendered, QA `pass` |
| Chinese column names, date strings, one missing response | 3/3 figures rendered, QA `pass`, no warnings; `Noto Sans SC` used |
| Chart-family matrix covering 14 configurations | 14/14 rendered; QA `pass_with_warnings` |
| Bundled synthetic example | 1/1 rendered, QA `pass` |

In the 14-configuration matrix, the only warning came from a deliberately inapplicable request (`welch_t` with three groups); the pipeline reported that the test was not run and drew no significance bracket. Local QA demonstrates structural/export correctness, not fitness for every scientific claim.

## Compliance, privacy, and scope

- **Text-only repository:** all tracked content is UTF-8 text (Markdown, Python, JSON, CSV, TXT). Generated images/PDF/SVG and runtime evidence are produced at run time and ignored by Git.
- **No credentials or secrets:** no API keys, tokens, passwords, private keys, certificates, personal email addresses, or private host/user paths are tracked. `.gitignore` covers common secret/credential files, certificates, keys, environments, caches, build outputs, logs, databases, generated figures, and office/archive artefacts.
- **Synthetic examples:** `examples/synthetic_example.csv` is deterministically generated illustrative data with no real personal information. The official fixed cases are supplied by the evaluation platform at run time and are not bundled here.
- **No prepared official answers:** `references/dataset_hints.json` contains only optional cosmetic column-label/unit hints for common UCI-style layouts. It does not contain datasets, target values, or official results and never changes data values.
- **No fabricated scores:** the repository reports local synthetic verification only. Official scoring is performed externally by the platform.
- **Explicit limitations:** statistical automation covers common descriptive statistics, independent-group tests, correlation, and simple linear OLS. It does not perform causal identification, survival analysis, mixed models, multiple imputation, or complex survey inference. Automatic intent parsing may be wrong and must be checked against the task. Each renderer figure is single-panel; composite layouts are outside the automated path. No license file is currently included in the repository.

For the full rules and boundaries, read [`SKILL.md`](SKILL.md) and the references under [`references/`](references/).
