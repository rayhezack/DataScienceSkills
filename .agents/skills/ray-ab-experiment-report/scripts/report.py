"""Local checks, sheets, trends and number binding. Prose is written by the author."""

import argparse
import json
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET
from evidence import require, load_results, cite, sheet
from trend import render


def check_spec(d):
    for k in (
        "experiment",
        "unit",
        "scope",
        "control",
        "arms",
        "strategies",
        "primary",
        "metrics",
        "overlap",
        "sources",
    ):
        require(d.get(k), f"缺 {k}")
    require(
        set(d["strategies"]) == {d["control"], *d["arms"]}, "每个实验组都需说明策略"
    )
    require(d["primary"] in d["metrics"], "缺主指标定义")
    start, end, pre_start, pre_end = map(
        date.fromisoformat, [d[k] for k in ["start", "end", "pre_start", "pre_end"]]
    )
    require(pre_start <= pre_end < start <= end, "前置期污染或窗口错误")
    for key, m in d["metrics"].items():
        for field in (
            "label",
            "type",
            "population",
            "numerator",
            "denominator",
            "platform",
            "origin",
            "covariate",
        ):
            require(m.get(field), f"{key} 缺 {field}")
        require(
            m["covariate"] == "经典检验"
            or all(f.startswith("pre_") for f in m["covariate"].split("/")),
            f"{key} 协变量需为事前指标",
        )
        if "days" in m:
            require(
                m["days"] > 0
                and start <= date.fromisoformat(m["last_entry"])
                and (end - date.fromisoformat(m["last_entry"])).days >= m["days"],
                f"{key} 观察未成熟",
            )
    if "first_subscription" in d:
        f = d["first_subscription"]
        require(
            f["overall"] != f["unpaid"]
            and {f["overall"], f["unpaid"]} <= set(d["metrics"]),
            "需同时定义全量与未付费口径",
        )
        require(
            f.get("eligibility") == "before_entry"
            and f.get("history_start")
            and d["metrics"][f["unpaid"]]["origin"] == "first_exposure_time",
            "首订资格和观察起点需按进组时刻",
        )
        require(date.fromisoformat(f["history_start"]) < start, "首订缺进组前历史")
        require(
            d["metrics"][f["unpaid"]]["denominator"]
            != d["metrics"][f["overall"]]["denominator"],
            "未付费与全量分母需分开",
        )
    return d


def load_spec(path):
    return check_spec(json.loads(Path(path).read_text()))


def fill(d, values, body):
    """Bind numbers and significance colours into prose the author already wrote."""
    result = cite(body, values, d["metrics"])
    ET.fromstring("<doc>" + result + "</doc>")
    require("BH修正显著性" not in result, "业务稿出现 BH 判定")
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("operation", choices=["check", "sheet", "trend", "cite"])
    ap.add_argument("input", type=Path)
    ap.add_argument("--cup", type=Path)
    ap.add_argument("--name")
    ap.add_argument("--body", type=Path)
    ap.add_argument("--output", type=Path)
    args = ap.parse_args()
    if args.operation == "trend":
        text = render(json.loads(args.input.read_text()))
    else:
        d = load_spec(args.input)
        if args.operation == "check":
            print("口径配置通过，另核对 SQL 和数据实际覆盖")
            return
        require(args.cup, "缺 --cup")
        results = load_results(args.cup, d["metrics"])
        for g in d["arms"]:
            for k in d["metrics"]:
                require((g, k) in results, f"缺少 {g} {k}")
        if args.operation == "sheet":
            require(args.name, "缺 --name")
            text = json.dumps(
                sheet(d, results, args.name), ensure_ascii=False, indent=2
            )
        else:
            require(args.body, "缺 --body")
            text = fill(d, results, args.body.read_text())
    require(args.output, "缺 --output")
    args.output.write_text(text)


if __name__ == "__main__":
    main()
