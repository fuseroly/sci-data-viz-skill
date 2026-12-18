# CLI reference and minimal illustrative example

All commands use the same entry point; run `python "$SKILL_DIR/scripts/pubviz.py" <command> -h` for built-in help. `$SKILL_DIR` is the directory containing `SKILL.md` (official runtime `/skills/weekly-skill`).

## 1. Environment

```bash
python "$SKILL_DIR/scripts/pubviz.py" doctor
```

Core stack: Python ≥3.10 (tested 3.12/3.15), numpy, pandas, scipy, matplotlib. Optional: Pillow (PNG QA; bundled with matplotlib normally), openpyxl (xlsx), xlrd (legacy xls), pypdf not required by renderer. SQLite uses stdlib `sqlite3`. If core missing: `python -m pip install -r "$SKILL_DIR/requirements.txt"` (in offline sandbox report missing dependency rather than pretending). Fonts are discovered from installed system/matplotlib fonts; `doctor` lists CJK candidates.

## 2. Commands

| Command | Purpose | Key options |
|---|---|---|
| `doctor` | Versions, core_ok, installed CJK fonts | — |
| `inspect` | Read-only case.json/task.md discovery; writes `case_brief.json/.md` | `--input`, optional `--task`, `--out` |
| `profile` | Read-only data profile + descriptive stats | `--data`, `--table`, `--sql`, `--name`, `--out`, `--save-snapshot` |
| `recommend` | Intent→roles→draft plan/spec from saved profile | `--profile`, `--data` optional, `--task-file`, `--task-text`, `--max-figures`, `--out` |
| `render` | Render explicit spec; writes figures, evidence, manifest, captions, QA, result.json | `--spec`, `--out`, `--work` optional, `--input` optional for provenance/contract, `--task`, `--debug` |
| `auto` | Generic baseline: inspect→load→profile→plan→render→QA→partial result.json | `--input` default `/input/case.json`, `--work` default `/app/work`, `--out` default `/app/output`, `--max-figures` default4 cap8, `--debug` |
| `qa` | Structural/export QA only | `--output` |

Return codes: 0 success/partial rendered; 2 render produced no figure; 3 auto blocked missing/unreadable data; 4 DataLoadError; 5 other error; QA CLI exits1 on fail. `--debug` re-raises and prints tracebacks/profile for development.

## 3. Recommended official-case runbook

```bash
# 0) self-check and inspect
python /skills/weekly-skill/scripts/pubviz.py doctor
python /skills/weekly-skill/scripts/pubviz.py inspect --input /input/case.json --out /app/work

# 1) generic baseline (honest partial; leaves editable spec)
python /skills/weekly-skill/scripts/pubviz.py auto --input /input/case.json --work /app/work --out /app/output

# 2) read task.md/case.json output contract + work/chart_selection.md + work/profile.md;
#    edit work/spec.auto.json -> work/spec.json with exact required artifact names/fields
#    (use absolute /input/... data.path if needed).

# 3) final verified render (status success only if all figures succeed)
python /skills/weekly-skill/scripts/pubviz.py render --spec /app/work/spec.json --out /app/output --work /app/work --input /input/case.json --task /input/task.md

# 4) QA and inspect outputs visually
python /skills/weekly-skill/scripts/pubviz.py qa --output /app/output
```

After step 4 edit `/app/output/result.json` only to add task-specific fields required by `output_contract` and to keep status/uncertainty accurate. Do not overwrite measured numbers in manifest/evidence with unsupported claims. If the official task asks for an artifact outside the renderer's vocabulary, produce what is possible, mark partial, and state the gap.

## 4. Minimal illustrative example (synthetic, NOT an official answer)

Files live in `examples/`: `synthetic_example.csv` (72 rows, 8 columns, generated deterministically for illustration only) and `minimal_spec.json`. The run command:

```bash
python /skills/weekly-skill/scripts/pubviz.py render \
  --spec /skills/weekly-skill/examples/minimal_spec.json \
  --out /app/work/example_run --work /app/work/example_work
```

Input columns (illustrative): `subject_id` (identifier), `treatment` (Control/DrugA/DrugB), `sex` (F/M), `time_h`, `dose_mg`, `response_score`, `biomarker_ng_ml`, `weight_kg`. Spec asks for `box_strip`: x=`treatment`, y=`response_score`, show_points=true, stats_test=`auto`, explicit title/axis labels. 

**Illustrative output (from this synthetic sample only):**

- Exit status `success`, `rendered=1`, `failed=0`, `qa_status=pass`.
- Files: `example_run/fig1_response_by_treatment.png` (1975×1285 px, DPI metadata ~300), `.pdf`, `.svg`; evidence summary CSV; `figures_manifest.json`, `captions.md`, `qa_report.json`, `result.json`.

```text
Figure 1. Response score by treatment group (illustrative synthetic data).
Box-and-whisker plot of response score by treatment. Box limits are the first and
third quartiles (Q1, Q3); the centre line is the median; whiskers extend to the
most extreme observations no farther than 1.5×IQR from the hinges. Open/filled
markers overlaid on each box are individual observations, horizontally jittered
for visibility (position along x carries no meaning). No outlier was removed.
n = 72 observations across 3 group(s); 0 of 72 input rows excluded for
missing/non-finite plotted variables. Hypothesis test requested: One-way ANOVA,
F = 0.0352; eta squared = 0.00102, p = 0.9654, α = 0.05. ... No post-hoc
pairwise tests are reported; the omnibus result does not identify which pair
differs. Data source: synthetic_example.csv; ...
```

(The final ellipses indicate omitted boilerplate; actual `captions.md` contains the complete sentence. This is an illustrative synthetic run, not a formal case result or leaderboard evidence.)

## 5. Other usage patterns

- SQLite profiling only: `python .../pubviz.py profile --data /input/foo.sqlite --table measurements --out /app/work/prof`.
- Explicit Chinese labels: `"xlabel":"处理组","ylabel":"响应评分（分）","title":"...（示例合成数据）"`; renderer resolves installed CJK font or records missing-glyph warning.
- Missing-data filter: `{"filter":{"column":"sex","op":"==","value":"F"}}`; caption/manifest report excluded count.
- Multiple figures: one spec `figures` list; deterministic basenames; `render` reports per-figure error independently.
- Reproduce exact outputs: keep `spec.json`, same package versions and fonts; random jitter uses fixed seed. Font substitution across OS may change glyph outlines but not data/positions.

## 6. Extending

Add chart drawer `_draw_<name>(ax, df, spec, style, ctx)` in `viz_render.py`, dispatch in `_draw`, add alias to `SUPPORTED_CHARTS`/`CHART_ALIASES`, ensure it returns title, caption_body, encodings, error definition, stats, summary_rows, zero_baseline and warnings; add QA/dimension check to `viz_qa.py`; update `references/*.md`, `examples/`, and version. Keep every Skill resource UTF-8 text ≤500KB and total ≤2MB/50 files. No symlinks or binary answers.
