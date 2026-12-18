# Statistics, error bars, annotations and captions

## 1. Descriptive statistics

For each numeric column (`descriptive_statistics.json`): finite n, arithmetic mean, sample SD (ddof=1), standard error SD/√n, 95% CI for the mean using t(0.975,n−1), median, Q1/Q3 (linear quantile), IQR, min/max, missing count. Group summaries in each figure's `evidence/*_summary.csv` use the same definitions. Do not report SD as SEM or vice versa.

## 2. Error bars and intervals

| `error` value | Meaning | Formula | When |
|---|---|---|---|
| `sd` | sample standard deviation | √(Σ(xᵢ−x̄)²/(n−1)) | Describing spread of raw observations around mean; default for mean±SD bars |
| `se` | standard error of mean | SD/√n | Uncertainty of estimated mean; NOT spread of individual observations |
| `ci95` | 95% confidence interval of the mean | x̄ ± t₀.₉₇₅,ₙ₋₁·SE | Uncertainty estimate with approx. normal sampling; asymmetric upper/lower for bars |
| `iqr` | not accepted for mean bars/lines | — | IQR is a spread interval around the median; renderer raises a clear error directing to `box_strip`/`violin` instead of drawing an incoherent mean±IQR bar |
| `none` | no error bars | — | Raw counts, single observation per point, or when intervals unavailable |

- n=1 → no SD/SE/CI can be computed; renderer draws zero-length (invisible) error and caption states n. Never invent error from zero.
- Error bars on mean bars show chosen uncertainty; they do not show individual spread unless `sd`.
- Regression shaded band = 95% **confidence interval of the fitted mean response** `ŷ ± t(0.975,n−2)·s·√(1/n+(x−x̄)²/Sxx)`, where s=√(SSE/(n−2)). It is not a prediction interval for new observations and not a confidence region for all points.
- Every figure manifest records `error_bar_definition`; every caption repeats it in words.

## 3. Independent-group tests

Only run when task asks for statistical comparison or `stats_test` set. All tests two-sided, default α=0.05. Effect sizes and assumptions recorded.

| Design | `stats_test` | Statistic | Effect size | Assumptions / notes |
|---|---|---|---|---|
| 2 independent groups, approx normal | `welch_t` (auto if Shapiro p≥0.01 both, n≥5) | t, Welch–Satterthwaite df | Hedges' g (bias-corrected standardized mean difference) | Robust to unequal variance; outliers/skew still matter; n small → low power |
| 2 groups, non-normal/ordinal/small | `mann_whitney` (auto fallback) | U | rank-biserial correlation 1−2U/(n₁n₂) | Ties handled by scipy `method='auto'`; tests distributional difference, not only medians unless equal shapes |
| ≥3 independent groups, approx normal | `anova_oneway` (auto if all Shapiro p≥0.01) | F(df_between,df_within) | η² = SS_between/SS_total | Homoscedasticity not formally tested here; omnibus only; no post-hoc claims |
| ≥3 groups, non-normal/ordinal | `kruskal` (auto fallback) | H, df=k−1 | ε²=(H−k+1)/(n−k), floored at 0 | Omnibus rank test; equal shape assumption for interpreting as median shift |
| 2 categorical variables | `chi_square` on count bars | χ², df=(r−1)(c−1) | Cramér's V=√(χ²/(n·min(r−1,c−1))) | Records % expected counts <5; if >20% warns Cochran rule not met; no continuity correction |
| 2 continuous | `pearson`/`spearman`/`kendall` | r/ρ/τ, R²=r² | — | Pearson linear & sensitive to outliers; Spearman monotonic ranks; no causality |

- `auto` for groups: Shapiro–Wilk per group (n 3–5000) at p≥0.01; both/all pass → Welch t / one-way ANOVA; any fail → Mann–Whitney / Kruskal–Wallis. This is transparent heuristic, **not proof assumptions hold**; record rule and p-values.
- Pairwise annotation: only for exactly two groups with t or U. Bracket spans group positions at top with exact p and `*** p<0.001, ** p<0.01, * p<0.05, ns`. Multi-group gives omnibus statistic/p in inset/caption. No unrequested pairwise star hunting. `holm` style multiple-comparison correction is not applied automatically; if user requests pairwise tests, do outside or extend spec and record correction.
- Test not applicable (e.g. Welch t with 3 groups) → `status=not_run`, warning on figure, no fake bracket, caption states reason.
- Report p as `p < 0.001` or numeric; tiny p from scipy formatted scientific; never write `p=0.000`. Say significant vs not at α, plus effect magnitude and uncertainty; never “no difference proven”.

## 4. Regression (OLS)

Simple linear OLS y = a + b·x on complete pairs, n≥3, nonconstant x. Reported in stats/manifest/caption/inset: slope b and 95% CI b±t·SE_b; intercept; R² and adjusted R²; Pearson r; residual SD s; slope t-test p (df=n−2); n; observed x range. With categorical hue: separate per-group fits/lines/bands and compact R²/p labels; no formal interaction test is done, so do not claim slopes differ. Check scatter for curvature/outliers/heteroscedasticity; if present, say OLS line is descriptive only. Do not extrapolate beyond observed x. Do not write causal verbs (“causes”, “leads to”, “drives”) from observational association.

## 5. Caption template

Every generated caption follows:

> **Figure N.** *Descriptive title*: chart type of Y (unit) by X (unit), markers/colour/line/hatch mapping. Definition of boxes/whiskers/error bars/CI band. Inset/significance/test statistic, effect size, p, alpha (if run). n plotted, missing exclusions, no imputation/outlier deletion. Interpretation limits (descriptive, non-causal, smoothing caveats, OLS range). Data source file.

`captions.md` also lists error-bar definition, n plotted, rows excluded, files, warnings per figure. Captions are saved both in `figures_manifest.json` and `result.json.figures[].caption`. A caption must be understandable without the main text.

## 6. Wording cautions

- Association not causation; “associated with”, “differs across”, “higher median” not “causes/increases due to”.
- Exploratory auto-selected best predictor is labelled exploratory, not a validated model or feature importance.
- KDE describes shape only; bandwidth choice can hide boundedness/multimodality.
- Missing entirely: no claim of zero; excluded n reported.
- Sampling bias/external validity not fixable by plotting; describe population/limits briefly when task context gives it.
