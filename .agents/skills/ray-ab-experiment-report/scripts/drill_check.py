"""BH-check one batch of drill-down tests. Usage: drill_check.py cup.csv metric1,metric2,...

Pass every drill-down test run for the same question, including the ones not written up.
"""

import csv
import sys


def adjust(pvalues):
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i], reverse=True)
    out, low = [0.0] * len(pvalues), 1.0
    for back, i in enumerate(order):
        low = min(low, pvalues[i] * len(pvalues) / (len(pvalues) - back))
        out[i] = low
    return out


def check(rows, metrics):
    missing = set(metrics) - {r["指标"] for r in rows}
    if missing:
        raise ValueError(f"cup.csv 没有这些指标：{sorted(missing)}")
    batch = [r for r in rows if r["指标"] in metrics and r["p"]]
    q = adjust([float(r["p"]) for r in batch])
    label = lambda p, x: "可作依据" if x < 0.05 else "线索" if p < 0.05 else "不显著"
    return [(r["实验组"], r["指标"], float(r["p"]), x, label(float(r["p"]), x)) for r, x in zip(batch, q)]


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        result = check(list(csv.DictReader(f)), sys.argv[2].split(","))
    print(f"本批 {len(result)} 项")
    for arm, metric, p, q, verdict in result:
        print(f"{arm}｜{metric}｜P={p:.4f}｜BH={q:.4f}｜{verdict}")
