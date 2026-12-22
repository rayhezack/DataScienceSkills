# Metric Config

Use a metric config JSON when default metric detection is not enough.

## Format

```json
[
  {
    "name": "is_click",
    "type": "proportion",
    "label": "邀新按钮点击率(is_click)"
  },
  {
    "name": "invite_ucnt",
    "type": "mean",
    "label": "人均归因新用户数(invite_ucnt)"
  },
  {
    "name": "gmv_usd/is_pay",
    "type": "ratio",
    "label": "客单价(支付GMV/支付UV)"
  }
]
```

Allowed metric types are the bundled `experiment_analysis.py` types:

- `proportion`: binary 0/1 metric, tested by proportion z-test.
- `mean`: user-level numeric metric, tested by Welch t-test.
- `ratio`: pass metric name as `numerator/denominator`, tested by delta method.

## Practical Notes

- Keep the experiment unit grain stable, usually one row per `user_id`.
- When a ratio's numerator and denominator originate at different raw grains, aggregate both to one row per randomized unit before analysis. For example, attach each user's payment amount and payment indicator to that user's row for `gmv_usd/is_pay`; non-paying users contribute zero to both. The bundled delta method uses the within-user covariance between these contributions.
- For sparse metrics where the control group is all zero, expect the bundled algorithm to return NaN or infinite relative lift. Interpret absolute difference and raw counts instead.
- Use capped and uncapped invite metrics together when fraud or extreme inviter behavior may exist.

## CUPED defaults

The runner discovers pre_<name> for means and proportions and pre_x/pre_y for x/y. Override with a pre-treatment column or a pair, e.g. {"name":"retained","type":"proportion","cuped":"pre_active"} or {"name":"gmv/orders","type":"ratio","cuped":"pre_gmv/pre_orders"}. Use null to mark adjustment unavailable. Historical fields must start with pre_. Missing columns or constant history are reported explicitly. Resolve nulls and validate dates before running. The runner cannot infer historical time boundaries from column names. Compare each metric on its correct eligible cohort.
