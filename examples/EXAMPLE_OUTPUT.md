# Illustrative example output (SYNTHETIC, NOT AN OFFICIAL CASE)

This file records what the bundled `synthetic_example.csv` + `minimal_spec.json` produce, to show the interface and full workflow. It is **example output only**, not a formal case answer, whiteboard, or benchmark score. The CSV was generated deterministically for illustration; it is not UCI data or any official participant data.

## Command

```bash
python /skills/weekly-skill/scripts/pubviz.py render \
  --spec /skills/weekly-skill/examples/minimal_spec.json \
  --out /app/work/example_run --work /app/work/example_work
```

## Illustrative result (from the synthetic sample)

- Run status: `success`; rendered 1, failed 0; QA `pass`.
- Files: `fig1_response_by_treatment.png`, `fig1_response_by_treatment.pdf`, `fig1_response_by_treatment.svg`, plus `figures_manifest.json`, `captions.md`, `qa_report.json`, `result.json`, `evidence/fig1_response_by_treatment_summary.csv`, `evidence/data_profile.json`, `evidence/descriptive_statistics.json`.
- PNG measured 1975×1285 px with DPI metadata 300 in the local Windows test; actual pixel dimensions may vary slightly by font version/machine because tight bounding boxes follow rendered text. Vector files scale without loss.

## Illustrative caption (verbatim from local synthetic run)

> Figure 1. Response score by treatment group (illustrative synthetic data). Box-and-whisker plot of response score by treatment. Box limits are the first and third quartiles (Q1, Q3); the centre line is the median; whiskers extend to the most extreme observations no farther than 1.5×IQR from the hinges. Open/filled markers overlaid on each box are individual observations, horizontally jittered for visibility (position along x carries no meaning). No outlier was removed. n = 72 observations across 3 group(s); 0 of 72 input rows excluded for missing/non-finite plotted variables. Hypothesis test requested: One-way ANOVA, F = 0.0352; eta squared = 0.00102, p = 0.9654, α = 0.05. Statistical significance is not effect magnitude or practical importance. No post-hoc pairwise tests are reported; the omnibus result does not identify which pair differs. Data source: synthetic_example.csv; plotting code and machine-readable evidence accompany this figure.

All numbers above are computed from the synthetic sample supplied here; they deliberately describe an illustrative no-effect-like sample and must not be cited as research findings.
