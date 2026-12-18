# Chart-selection rules

This reference expands the compact table in `SKILL.md`. Selection is driven by **data role** (continuous, discrete numeric, categorical, datetime, identifier, text) and **analytical intent** (distribution, comparison, relationship, trend, ranking, composition, multivariable structure), not by habit.

## 1. Decision procedure

1. Read the task's question and verbs (compare, relate, predict, trend, distribution, rank, composition).
2. Identify the response/target and grouping variable from the task text and data dictionary. Do not treat integer class codes as a continuous outcome.
3. Map the pair/triple of roles to a chart family below.
4. Check sample size, missingness, number of categories, skew/multimodality, bounded/discrete support.
5. Prefer the simplest encoding that preserves the analysis: position on a common scale first; length for magnitude; colour/shape only as redundancy or grouping.

## 2. Matrix: purpose × data → recommendation

| Purpose | Data | Recommend | Avoid / reason |
|---|---|---|---|
| Distribution | 1 continuous, n moderate/large | Histogram with common bins + n/mean/SD/median summary; optionally ECDF | Pie/donut (no spread), mean bar only (hides shape), KDE alone on bounded/discrete data |
| Distribution | 1 continuous, small n (<~20) or zero-inflated/discrete | Dot/strip plot or ECDF; histogram with coarse sensible bins | KDE: bandwidth can create spurious modes/negative-looking tails; violin with 4 points pretends precision |
| Distribution | 1 categorical | Zero-based bar chart of counts, sorted or natural order | Pie for >4 categories or near-equal values |
| Compare distributions | continuous × categorical (2–12 groups) | Box-and-whisker + jittered raw points; n under labels | Mean±SD bars alone hide skew/outliers/multimodality; 3D bars; dual y-axis |
| Compare shape | continuous × categorical, each group n≳20 | Violin + median lines (optionally strip) | Violin for n<10; density tails are kernel artefacts |
| Compare means/magnitudes | task explicitly requests means with SD/SE/95% CI | Bar from zero + declared error bars; overlay raw points optional | Truncated baseline; error bars without definition; bars for reciprocal/ratio data where zero arbitrary |
| Compare counts/composition | categorical × categorical | Grouped zero-based bars (or 100% stacked only if parts-of-whole explicitly requested, with n) | Angle/area pie; stacked bars make middle segments hard to compare; many series clutter |
| Rank | magnitudes × many categories with long names | Horizontal zero-based bars or dot/lollipop plot, sorted | Rainbow colour per bar (colour duplicates x label); 3D; pie |
| Trend | continuous × time/datetime/ordered dose | Line + point markers, group by hue; error bars on replicated x | Connecting unordered categories; fitting a line without checking linearity; dual y-axes |
| Association | 2 continuous | Scatter with transparency/markers; optional OLS fit + 95% mean-response CI band | Binning scatter into bars/heatmap hides individuals; regression line without range/p/n/R² |
| Multivariable structure | 3–24 continuous | Lower-triangular annotated correlation heatmap on fixed −1…+1 diverging scale | Inferring causality; over-interpreting with n small; >24 variables unreadable (select/facet) |
| Time-to-event/causal/survival etc. | beyond descriptive scope | Do not fake; state limitation / partial | This skill does not estimate survival curves, causal effects, mixed models |

## 3. Encoding hierarchy (decreasing perceptual accuracy)

1. Position on a common aligned scale (scatter, dot, line points) — best for comparing exact values.
2. Length from a common zero baseline (bar/horizontal bar) — accurate magnitude judgments if baseline zero and linear.
3. Position/interval in boxplot — median, quartiles, whiskers, points; not a length-from-zero magnitude.
4. Angle/area/volume/3D — least accurate; avoid unless required by domain convention and explicitly justified.

## 4. Colour and redundant channels

- Default palette: Okabe–Ito seven chromatic colours `#0072B2 (blue)`, `#E69F00 (orange)`, `#009E73 (bluish green)`, `#D55E00 (vermilion)`, `#CC79A7 (reddish purple)`, `#56B4E9 (sky blue)`, `#F0E442 (yellow)`; black reserved for text/edges.
- When a categorical `hue` exists, also vary: marker shape (scatter/points), line style and marker (line), hatch + colour (bars/boxes). Legends show the same combination. This keeps series separable in greyscale or colour-vision deficiency.
- More than ~7 coloured groups: first consider faceting/small multiples or selecting meaningful groups; if still plotted, renderer repeats colours but keeps marker/line/hatch differences and records the limitation. Maxima: histogram hue 12, scatter categorical hue 12–16, line/box/bar hue ≤12/8/8 by legend readability.
- Never use colour as the only encoding for a significant distinction; never use red/green as the only contrast.
- Continuous values use a monotonic perceptually uniform colormap (`viridis`) with colorbar label/range; correlations use symmetric blue–neutral–vermilion with 0 at midpoint and fixed limits.
- Diverging palette must be centred at a data-meaningful zero; do not centre at sample mean unless stated.

## 5. Axes, scaling, baselines

- Bar length requires `bottom=0` linear baseline. In this skill a bar chart with `logy=True` raises an error rather than silently violating it. Use dot/scatter for orders-of-magnitude comparisons.
- Box/violin/scatter/line use positions/intervals, not bar length, so axis auto-range is acceptable if no mark is truncated; they are explicitly `zero_baseline=false` with a note.
- Log scale only on strictly positive data and only when multiplicative/orders-of-magnitude interpretation is intended. Zero/negative values error in this skill rather than adding pseudocounts silently.
- Use shared scales/colorbars for small multiples; annotate any deliberate difference.
- Do not use dual y-axes; plot in separate aligned panels or normalise with explicit z-scores and state it.
- Numeric discrete codes (`class` 1/2/3, Age levels) are treated as ordered/discrete grouping for boxplots or categorical tick labels for bars; only use them as continuous x if domain meaning supports ordered magnitude (e.g. dose, time, age).

## 6. Overplotting and category limits

- Box plots overlay raw points; for >800 points per group the renderer draws a deterministic subsample for visual clarity and reports `n_plotted` separately from group n in evidence (`max_points` configurable). Statistics always use full data.
- Scatter alpha reduces with n (>300 alpha≤0.58, >1000 ≤0.42). No data removed; if overplotting still hides density, add marginal summaries or hexbin externally and record.
- Bars >40, hist hue >12, heatmap >24 variables: renderer raises or truncates only deterministic auto selection with record; agent should filter/facet purposefully, not silently drop inconvenient rows.

## 7. Intent hints in `auto`

`pubviz.py auto` recognises English/Chinese keywords for distribution, comparison, relationship, trend, ranking, composition, multivariable and classification; explicit chart nouns (histogram, box plot, violin, bar chart with error bars, scatter, regression, heatmap, ECDF, line, horizontal bar) take precedence. Pie mentions are deliberately substituted by zero-based bars with a recorded reason. This is a **baseline suggestion**, not a substitute for reading the task; always review `work/chart_selection.json|md` and edit `spec.json`.
