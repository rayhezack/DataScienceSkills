---
name: maxcompute-ab-analysis
description: "Analyze A/B experiment data from an experiment-unit-level CSV: SRM, classical and CUPED hypothesis tests, optional cumulative trends, and one concise Markdown report. Runs offline and never queries a warehouse; the user supplies the data with their own access. Use when the user asks for SRM, hypothesis tests, treatment-control comparisons, or V0/V1/V2 results."
---

# AB Analysis

For Ray’s AB recovery or Feishu report, follow [ray-ab-experiment-report](../ray-ab-experiment-report/SKILL.md) for presentation, including native HTML instead of the optional local PNGs. Write it with `--cup-csv`; its 指标 column holds the metric name, which must match the report keys. Do not copy the classical BH label into the report.

## Default dual analysis with CUPED

By default report both classical and CUPED results, leading with two-sided unrounded CUPED p < 0.05 decisions (BH for diagnostics only). Use the same eligible units and outcomes in both. If adjustment is unavailable, state why and label any classical comparison as diagnostic. Report raw and separately BH-adjusted p values, pointwise intervals, theta and variance reduction. Label optional trend charts as unadjusted unless calculated with CUPED.

For new SQL add pre-treatment history via LEFT JOIN, one row per UID. Default to an equally long fixed window before the earliest rollout, excluding earlier pilots and outcome lookahead. Document dates, coverage, missingness, and eligibility. Never use post-treatment data as covariates. Encode verified no activity as zero, not unknown data. Supply pre_<field> for each outcome contribution or configure cuped per metric. Use the bundled runner, which estimates a pooled within-arm slope and residual variances, with ratio linearization. Avoid selecting covariates based on p values. Report unavailable or unstable adjustment honestly. For first subscription keep overall effects and separately check previously unpaid eligibility and payment timestamps, using only pre-entry status. Never condition on eventual purchase.

## Core Rule

Use this workflow:

```text
用户级CSV（使用者自己取数导出） -> 内存分析 -> SRM检验 -> 假设检验 -> 可选累计趋势图 -> 单份Markdown报告
```

Use the bundled algorithms as the source of statistical calculations:

```text
scripts/algorithms/experiment_analysis.py
scripts/algorithms/SRMTest.py
```

Do not import algorithm files from another local skill or desktop path during normal use.

## Quick Start

Run from this skill's directory and use absolute paths for project files. Install missing libraries with `python3 -m pip install -r scripts/requirements.txt`, in a virtual environment if the system Python refuses.

```bash
python3 scripts/run_ab_analysis.py \
  --input-csv /path/to/user_level_input.csv \
  --output-dir ./exports \
  --experiment-name invite_ab
```

To feed ray-ab-experiment-report, add `--cup-csv cup.csv`, and for cumulative CUPED trends `--trend-metrics is_pay,gmv_usd --trend-json trend.json`. Rows are keyed by metric `name`. Metrics without usable history fall back to the classical test and are marked `经典检验`.

To include a cumulative trend chart, add metric names confirmed by the user:

```bash
python3 scripts/run_ab_analysis.py \
  --input-csv /path/to/user_level_input.csv \
  --output-dir ./exports \
  --experiment-name invite_ab \
  --metric-config /path/to/metrics.json \
  --trend-metric-config /path/to/trend_metrics.json \
  --trend-metrics is_pay,gmv_usd,creation_task_cnt,is_create \
  --trend-one-chart-per-metric
```

## Required Dataset Shape

Return one row per experiment unit, normally one row per user:

- `group_name`: experiment group label
- `user_id`: experiment unit id
- `entry_date` or `exposure_date`: first exposure date, required when producing a cumulative trend chart
- metric columns: binary proportion metrics, numeric mean metrics, or numerator/denominator pairs
- The runner rejects missing or duplicate `user_id` values within the selected groups, since repeated experiment units invalidate variance estimates.

Default metrics are auto-selected when present:

- proportion: `is_click`, `is_submit`, `is_invite`
- mean: `invite_ucnt`, `invite_ucnt_99capping`, `gmv_usd`, `invitee_gmv_ucnt`, `invitee_gmv_usd`, `increased_credits`, `consumed_credits`

For custom metrics, pass a JSON config. Read `references/metric_config.md` before creating it.

## Cumulative Trend Chart

The cumulative trend chart is an optional part of the AB analysis. Before running the analysis:

- If the user's prompt explicitly lists the trend metrics, use exactly those metrics.
- If the prompt does not specify the trend metrics, ask the user which metrics should be included before running the analysis. Do not infer a default list.
- Use cumulative experiment units by first exposure date. For each date, include units with `entry_date <= date`.
- Plot treatment minus control absolute differences with 95% confidence intervals. Use the bundled test's group-level sample variance divided by group size for means (Welch interval), binomial variance `p(1-p)/n` for binary proportions, and the delta method for ratios.
- Build every ratio on the same randomized experiment unit, even when its raw numerator and denominator come from different event grains. For each unit, provide its numerator contribution `x_i` and denominator contribution `y_i` (zero where absent). The delta variance for a group ratio `R = sum(x_i)/sum(y_i)` is `sample_variance(x_i - R*y_i) / (n * mean(y_i)^2)`; add independent group variances for the treatment-control difference. This retains numerator-denominator covariance. Never treat event rows as independent experiment units or add independent numerator and denominator standard errors.
- Draw a line through point estimates and a vertical, capped error bar from the lower to upper 95% confidence bound at each observed date. Use hollow markers and a dashed zero line. Do not use a shaded confidence area or filled bars. Express binary-metric differences in percentage points.
- Plot dates with observed first exposures only. If a group has fewer than two cumulative units or a ratio denominator is zero, omit that point rather than inventing a confidence interval.
- For ratio metrics such as `gmv_usd/is_pay`, calculate the cumulative ratio as total numerator divided by total denominator, then compare treatment and control with the bundled ratio test.
- Pass the confirmed names with `--trend-metrics`; each must be present in the trend metric config. Use `--trend-metric-config` when the trend chart is a strict subset of the full hypothesis-test metric config. The hypothesis-test table always uses `--metric-config` and must remain independent of chart metric selection. Produce a separate figure and PNG for each treatment-versus-control comparison, with only the confirmed metrics in that figure. Never place different treatment groups on the same canvas or axes. Embed every group-specific chart in the Markdown report. The plotted intervals are pointwise and are not BH-adjusted.
- Add `--trend-one-chart-per-metric` to export each selected metric as its own PNG while querying and analyzing the dataset once.

## Data Access

This skill contains no connection, account or credential, and must not look for one belonging to someone else. When data still has to be extracted, write one read-only SQL statement that returns the dataset shape above, show it to the user, and run it only through the query tool the user has already set up for their own account. If there is none, hand over the SQL and ask the user to run it and provide the CSV. Never request, read or store secrets.

## Safety Defaults

- Require partition or date filters for large source tables unless the user explicitly justifies a full scan.
- Save only `{experiment-name}_report.md`; keep query results and intermediate statistic tables in memory for the duration of the run.
- When trend charts are requested, one chart image per treatment and the report embedding them are allowed output artifacts; do not save extra copies of user-level data.
- Do not save resolved SQL, extracted user data, SRM tables, hypothesis-test tables, group summaries, manifests, or other intermediate files.
- Sort hypothesis output by treatment group, then metric order.
- Apply BH correction only to valid finite p-values; retain NaN results and mark them `无法检验`.

## Delivery Contract

- Provide the final Markdown report and a brief conclusion in chat. Do not paste full source data or intermediate tables into the response.
- If a user explicitly needs raw data or an audit table, provide it separately. Do not expand the A/B runner's default outputs.

## Reporting Standard

Report conclusion first:

- SRM: whether sample-ratio mismatch exists.
- Main metrics: use raw CUPED p < 0.05 by default. Keep BH results in the technical notes.
- Guardrails: non-significant, degraded, sparse, or zero-control metrics.
- Caveats: denominator shifts, exposure trigger definition, outlier capping, zero-control metrics, sparse payment metrics, and SQL assumptions.

## Common Flags

- `--groups V0,V1,V2`: groups used for SRM.
- `--control V0 --treatments V1,V2`: treatment comparisons.
- `--expected-ratios 0.333333,0.333333,0.333333`: expected SRM ratios.
- `--metric-config /path/to/metrics.json`: custom metric definitions.
- `--trend-metric-config /path/to/trend_metrics.json`: optional trend-only metric definitions; does not change hypothesis-test coverage.
- `--trend-metrics is_pay,gmv_usd`: optional cumulative chart metric names, in display order.
- `--trend-one-chart-per-metric`: export one PNG for each selected trend metric.
