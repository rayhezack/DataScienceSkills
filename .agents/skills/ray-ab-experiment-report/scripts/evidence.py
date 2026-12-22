"""Build native Sheet values and +styles-put specs from unrounded CUPED results."""

from pathlib import Path
import csv
import json
import math
import re

ASSETS = Path(__file__).resolve().parents[1] / "assets"
STYLE = json.loads((ASSETS / "sheet.json").read_text())


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def number(x):
    return None if str(x).strip().lower() in ("", "nan", "none", "—") else float(x)


def load_results(path, metrics=None):
    results = {}
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            key = (row["实验组"], row["指标"])
            require(key not in results, f"重复分组指标 {key}，不同人群需不同指标键")
            require(
                "协变量" in row and "p" in row,
                "需要 CUPED 明细，不能用 BH 或经典结果替代",
            )
            if metrics and key[1] in metrics:
                require(
                    metrics[key[1]]["covariate"] == row["协变量"],
                    f"{key} 与设计协变量不符",
                )
            p = number(row["p"])
            if p is None:
                require(row.get("备注"), f"{key} 缺失检验原因")
                results[key] = [None] * 5 + ["无法检验"]
                continue
            require(0 <= p <= 1 and row["协变量"].strip(), f"{key} p 或协变量无效")
            x, y, delta, low, high = (
                float(row[k])
                for k in ["实验值", "对照值", "绝对差", "CI下界", "CI上界"]
            )
            require(
                all(math.isfinite(v) for v in (x, y, delta, low, high)),
                f"{key} 非有限值",
            )
            require(
                math.isclose(x - y, delta, abs_tol=1e-10) and low <= delta <= high,
                f"{key} 差值或区间不一致",
            )
            rel = delta / y if y else None
            if y and row.get("相对差"):
                require(
                    math.isclose(float(row["相对差"]), rel, abs_tol=1e-9),
                    f"{key} 相对差异常",
                )
            results[key] = [x, y, delta, rel, p, "显著" if p < 0.05 else "不显著"]
    return results


def sheet(spec, results, name):
    metrics, arms = spec["metrics"], spec["arms"]
    require(
        metrics
        and arms
        and len(set(arms)) == len(arms)
        and spec["control"] not in arms,
        "分组或指标为空/重复",
    )
    require(len(set(metrics)) == len(metrics), "指标重复")
    n = len(metrics) * len(arms) + 1
    styles = []

    def style(area, **props):
        styles.append(dict(range=area, **props))

    style("A1:H1", **STYLE["header"])
    style(f"A2:H{n}", **STYLE["body"])
    style(f"C2:G{n}", horizontal_alignment="right")
    style(f"F2:F{n}", number_format="0.00%")
    style(f"G2:G{n}", number_format="0.0000")
    columns = list(STYLE["columns"])
    if any(m.get("covariate") == "经典检验" for m in metrics.values()):
        columns[6] = "P值（CUPED／经典）"
    merges, values = [], [columns]
    for group in arms:
        first = len(values) + 1
        if len(metrics) > 1:
            merges.append(dict(range=f"A{first}:A{first + len(metrics) - 1}"))
        for metric, m in metrics.items():
            j = len(values) + 1
            r = list(results[group, metric])
            if r[4] is not None and 0 < abs(r[4] - 0.05) <= 0.00005:
                r[4] = "<0.0500" if r[4] < 0.05 else ">0.0500"
            elif r[4] is not None and r[4] < 0.00005:
                r[4] = "<0.0001"
            label = f"{group} vs {spec['control']}" if j == first else ""
            values.append([label, m["label"], *["—" if v is None else v for v in r]])
            style(f"C{j}:E{j}", number_format=STYLE["formats"][m["type"]])
            if r[-1] == "显著":
                style(f"E{j}:F{j}", **STYLE["positive" if r[2] > 0 else "negative"])
    layout = dict(
        name=name,
        cell_styles=styles,
        col_sizes=STYLE["widths"],
        freeze={"rows": 1},
        row_sizes=[dict(range="1:1", size=28), dict(range=f"2:{n}", size=26)],
    )
    if merges:
        layout["cell_merges"] = merges
    return {"values": values, "range": f"A1:H{n}", "styles": [layout]}


def cite(text, results, metrics):
    def highlighted(value, delta, p):
        if p >= 0.05 or not delta:
            color = "rgba(222,224,227,0.8)"
        else:
            color = "rgba(183,237,177,0.8)" if delta > 0 else "rgb(251,191,188)"
        return f'<span background-color="{color}">{value}</span>'

    def fmt(match):
        g, k, field = match.groups()
        x, y, d, r, p, sig = results[g, k]
        if field == "sig":
            return sig
        require(p is not None, f"{g} {k} 无法检验，不能输出估计")
        if field == "rel":
            require(r is not None, "对照为零，相对变化无定义")
            return highlighted(f"{r:+.2%}", r, p)
        v = {"abs": d, "test": x, "control": y}[field]
        kind = metrics[k]["type"]
        if kind == "rate":
            return highlighted(f"{v * 100:+.3f}pp", v, p) if field == "abs" else f"{v:.3%}"
        number = format(
            v, ("+" if field == "abs" else "") + (".4f" if kind == "orders" else ".2f")
        )

        return highlighted(number, v, p) if field == "abs" else number

    value = re.sub(
        r"\{\{([^{}|]+)\|([^{}|]+)\|(rel|abs|test|control|sig)\}\}", fmt, text
    )
    require("{{" not in value, "未解析的指标引用")
    return value
