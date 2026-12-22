"""Convert ab_recovery.py output into cup.csv and trend.json. Offline: reads CSV only.

CUPED rows keep the control mean as is and report treatment as control + adjusted difference.
"""

import argparse
import csv
import json
import sys
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

CLASSIC = "经典检验"
COLUMNS = "实验组,指标,协变量,对照值,实验值,绝对差,相对差,CI下界,CI上界,p,BH_p,备注".split(",")


def num(row, key):
    value = row.get(key)
    return None if value in (None, "", "nan", "NaN") else float(value)


def cup_rows(rows):
    out = []
    for r in rows:
        cuped = num(r, "cuped_p") is not None
        pre = "cuped_" if cuped else ""
        base, diff, p = num(r, "value_control"), num(r, pre + "diff"), num(r, pre + "p")
        row = dict.fromkeys(COLUMNS, "")
        row.update({"实验组": r["treatment"], "指标": r["metric"], "协变量": "pre_" + r["metric"] if cuped else CLASSIC})
        if None in (base, diff, p):
            row["备注"] = "工具未返回检验结果，核对分母是否为零或样本是否过少"
        else:
            low, high = num(r, pre + "ci_low"), num(r, pre + "ci_high")
            row.update({"对照值": base, "实验值": base + diff, "绝对差": diff, "相对差": diff / base if base else "",
                        "CI下界": low, "CI上界": high, "p": p, "备注": "" if cuped else CLASSIC})
        out.append(row)
    return out


def trend(args):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(args.tool))
    import ab_recovery as ab
    import pandas as pd

    df = ab.prepare_detail(pd.read_csv(args.detail))
    end = pd.Timestamp(args.end)
    opts = SimpleNamespace(start_date=pd.Timestamp(args.start), end_date=end, pre_days=args.pre_days,
                           metric_end_date=pd.Timestamp(args.metric_end or args.end), no_cuped=False, trend_skip_days=1)
    metrics = ab.select_metrics(ab.load_metrics(args.tool.parent / "metrics.yaml"), args.trend_metrics)
    specs = [(m["name"], ab.RETENTION_BASE[k.group(1)], int(k.group(2)))
             for m in metrics if (k := ab.RETENTION_RE.match(m["name"]))]
    arms = [g for g in sorted(df["group_label"].unique()) if g != args.control]
    points = {arm: ab.trend_points(df, opts, ab.Window(args.window), metrics, args.control, arm, specs) for arm in arms}
    out = []
    for m in metrics:
        series, kinds, unit = {}, set(), "pp" if ab.is_pct(m) else m["label"]
        for arm, frame in points.items():
            part = frame[frame["metric"] == m["name"]] if len(frame) else frame
            kinds |= set(part["cuped"]) if len(part) else set()
            scale = 100 if unit == "pp" else 1
            series[f"{arm} − {args.control}"] = {
                p.date.strftime("%Y-%m-%d"): [p.diff * scale, p.lo * scale, p.hi * scale]
                for p in part.itertuples(index=False)}
        common = sorted(set.intersection(*map(set, series.values())))
        if not common:
            raise SystemExit(f"{m['label']} 没有可画的日期")
        if len(kinds) > 1:
            raise SystemExit(f"{m['label']} 各日混用 CUPED 与经典估计，请分开处理")
        out.append((common, kinds.pop(), {"label": m["label"], "unit": unit,
                    "series": {k: {d: v[d] for d in common} for k, v in series.items()}}))
    if len({(tuple(c), k) for c, k, _ in out}) > 1:
        raise SystemExit("各指标的日期或估计方法不同（常见于留存、比率指标），请分次导出")
    dates, cuped, _ = out[0]
    first, last = (ab.pd.Timestamp(d) for d in (dates[0], dates[-1]))
    if len(dates) != (last - first) // timedelta(days=1) + 1:
        raise SystemExit("趋势日期不连续，核对明细")
    spec = {"dates": dates, "scope": args.scope, "metrics": [x for _, _, x in out]}
    if not cuped:
        spec["estimator"] = "经典"
    return spec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("results", type=Path, help="ab_recovery 输出的 *_results.csv")
    ap.add_argument("--cup", type=Path, required=True)
    ap.add_argument("--detail", type=Path, help="--save-detail 存下的明细，画趋势时需要")
    ap.add_argument("--trend", type=Path)
    ap.add_argument("--trend-metrics")
    ap.add_argument("--control")
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--metric-end")
    ap.add_argument("--window", default="full")
    ap.add_argument("--pre-days", type=int, default=14)
    ap.add_argument("--scope", default="全部进组单位")
    ap.add_argument("--tool", type=Path, help="ab_recovery.py 所在目录，画趋势时需要")
    args = ap.parse_args()
    with args.results.open(encoding="utf-8-sig") as f:
        rows = cup_rows(csv.DictReader(f))
    with args.cup.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    if args.trend:
        for name in ("tool", "detail", "trend_metrics", "control", "start", "end"):
            if not getattr(args, name):
                ap.error(f"画趋势缺 --{name.replace('_', '-')}")
        args.trend.write_text(json.dumps(trend(args), ensure_ascii=False))
    print(f"{len(rows)} 行，其中经典检验 {sum(r['协变量'] == CLASSIC for r in rows)} 行")


if __name__ == "__main__":
    main()
