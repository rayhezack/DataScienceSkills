"""Read cumulative trends when a metric is not significant and the sample may be too small.

Usage: trend_read.py trend.json [--target 指标=幅度 ...]
幅度用 trend.json 的单位（pp 或金额），取有业务意义的最小变化。只给判断线索，措辞由作者定。
"""

import argparse
import json
from pathlib import Path

DAYS = 7  # shortest run that counts as stable
BAND = 1 / 3  # allowed spread of that run, relative to the last value


def read(points, target=None):
    """points: {date: [diff, low, high]} in date order."""
    dates, rows = list(points), list(points.values())
    end, low, high = rows[-1]
    sign = 1 if end > 0 else -1
    same = 0
    for value, *_ in reversed(rows):
        if value * sign <= 0:
            break
        same += 1
    run = 1
    for n in range(1, same + 1):
        tail = [r[0] for r in rows[-n:]]
        if max(tail) - min(tail) > abs(end) * BAND:
            break
        run = n
    tail = [r[0] for r in rows[-run:]]
    smallest = 2.8 * (high - low) / 3.92
    word = "提升" if sign > 0 else "下降"
    if low > 0 or high < 0:
        verdict = f"显著{word}，趋势只用来说明结论稳不稳"
    elif target and low > -target and high < target:
        verdict = "样本够用：即使有影响，也小于有业务意义的幅度"
    elif run >= DAYS:
        verdict = f"倾向于{word}：样本不足以确认，但方向和幅度已稳定"
    elif same >= DAYS:
        verdict = f"方向偏{'正' if sign > 0 else '负'}，幅度还没稳定"
    else:
        verdict = "看不出方向"
    return dict(end=end, low=low, high=high, same=same, since=dates[-run], days=run,
                span=(min(tail), max(tail)), width=(rows[0][2] - rows[0][1], high - low),
                smallest=smallest, verdict=verdict)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("trend", type=Path)
    ap.add_argument("--target", action="append", default=[])
    args = ap.parse_args()
    targets = {k: abs(float(v)) for k, v in (x.rsplit("=", 1) for x in args.target)}
    metrics = json.loads(args.trend.read_text())["metrics"]
    unknown = set(targets) - {m["label"] for m in metrics}
    if unknown:
        ap.error(f"没有这些指标：{'、'.join(sorted(unknown))}")
    for m in metrics:
        for arm, points in m["series"].items():
            r = read(points, targets.get(m["label"]))
            print(f"{m['label']}｜{arm}｜{r['end']:+.2f} [{r['low']:+.2f}, {r['high']:+.2f}] {m['unit']}\n"
                  f"  能确认的最小变化约 ±{r['smallest']:.2f}；最近 {r['same']} 天方向不变；"
                  f"{r['since']} 起 {r['days']} 天在 {r['span'][0]:+.2f} 至 {r['span'][1]:+.2f}；"
                  f"区间宽度 {r['width'][0]:.1f} → {r['width'][1]:.1f}\n  → {r['verdict']}")


if __name__ == "__main__":
    main()
