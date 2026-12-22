#!/usr/bin/env python3
import argparse
import datetime as dt
import importlib.util
import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

SKILL_DIR = Path(__file__).resolve().parent.parent
ALGO_DIR = SKILL_DIR / "scripts" / "algorithms"
DEFAULT_METRICS = [
    {"name": "is_click", "type": "proportion", "label": "邀新按钮点击率(is_click)"},
    {"name": "is_submit", "type": "proportion", "label": "用户创作率(is_submit)"},
    {"name": "is_invite", "type": "proportion", "label": "用户邀请转化率(is_invite)"},
    {"name": "invite_ucnt", "type": "mean", "label": "人均归因新用户数(invite_ucnt)"},
    {
        "name": "invite_ucnt_99capping",
        "type": "mean",
        "label": "人均归因新用户数99.9% Capping(invite_ucnt_capping)",
    },
    {"name": "gmv_usd", "type": "mean", "label": "人均GMV(gmv_usd)"},
    {"name": "invitee_gmv_ucnt", "type": "mean", "label": "人均带来付费新用户数(invitee_gmv_ucnt)"},
    {"name": "invitee_gmv_usd", "type": "mean", "label": "人均带来新用户GMV(invitee_gmv_usd)"},
    {"name": "increased_credits", "type": "mean", "label": "人均新增积分(increased_credits)"},
    {"name": "consumed_credits", "type": "mean", "label": "人均消耗积分(consumed_credits)"},
]

def load_module(module_name, path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


experiment_module = load_module("bundled_experiment_analysis", ALGO_DIR / "experiment_analysis.py")
srm_module = load_module("bundled_srm_test", ALGO_DIR / "SRMTest.py")
ExperimentAnalysis = experiment_module.ExperimentAnalysis
chi2_test_multigroup = srm_module.chi2_test_multigroup


def parse_list(value):
    return [item.strip() for item in value.split(",") if item.strip()]


def parse_ratios(value, expected_len):
    if value is None:
        return [1.0 / expected_len] * expected_len
    ratios = [float(item) for item in parse_list(value)]
    if len(ratios) != expected_len:
        raise ValueError("--expected-ratios must have the same length as --groups.")
    total = sum(ratios)
    if not math.isclose(total, 1.0, rel_tol=1e-6, abs_tol=1e-6):
        raise ValueError("--expected-ratios must sum to 1.")
    return ratios


def load_metric_config(metric_config_path, columns):
    if metric_config_path:
        metrics = json.loads(Path(metric_config_path).read_text(encoding="utf-8"))
    else:
        metrics = [metric for metric in DEFAULT_METRICS if metric["name"] in columns or "/" in metric["name"]]
    if not metrics:
        raise ValueError("No metrics selected. Provide --metric-config or include default metric columns.")
    for metric in metrics:
        if metric["type"] not in {"mean", "proportion", "ratio"}:
            raise ValueError(f"Unsupported metric type: {metric}")
        if metric["type"] != "ratio" and metric["name"] not in columns:
            raise ValueError(f"Metric column not found: {metric['name']}")
        if metric["type"] == "ratio":
            x_var, y_var = metric["name"].split("/")
            missing = [col for col in (x_var, y_var) if col not in columns]
            if missing:
                raise ValueError(f"Ratio metric columns not found: {missing}")
        metric.setdefault("label", metric["name"])
    return metrics


def fdr_bh_valid_only(p_values, alpha):
    p_values = pd.Series(p_values).astype(float)
    adjusted = pd.Series(np.nan, index=p_values.index, dtype=float)
    valid = p_values.notna() & np.isfinite(p_values)
    if valid.sum() == 0:
        return adjusted
    p = p_values[valid].to_numpy()
    order = np.argsort(p)
    ranked = p[order]
    m = len(ranked)
    raw_adj = ranked * m / np.arange(1, m + 1)
    monotone = np.minimum.accumulate(raw_adj[::-1])[::-1]
    monotone = np.clip(monotone, 0, 1)
    restored = np.empty_like(monotone)
    restored[order] = monotone
    adjusted.loc[valid] = restored
    return adjusted


def fmt_pct(value):
    if pd.isna(value):
        return "N/A"
    return f"{value:.2%}"


def fmt_num(value):
    if pd.isna(value):
        return "N/A"
    return f"{value:.6f}"


def fmt_rel(value):
    if pd.isna(value):
        return "N/A"
    if np.isposinf(value):
        return "inf"
    if np.isneginf(value):
        return "-inf"
    return f"{value:.2f}%"


def fmt_p(value):
    if pd.isna(value):
        return "N/A"
    if value < 1e-6:
        return "<0.000001"
    return f"{value:.6f}"


def markdown_table(df):
    if df.empty:
        return "_No rows._"
    headers = list(df.columns)
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for _, row in df.iterrows():
        lines.append("| " + " | ".join(str(row[col]).replace("|", "\\|") for col in headers) + " |")
    return "\n".join(lines)


def validate_experiment_units(df, groups):
    required = {"group_name", "user_id"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"Dataset missing required columns: {missing}")
    units = df[df["group_name"].isin(groups)]
    if units["user_id"].isna().any() or units["user_id"].astype(str).str.strip().eq("").any():
        raise ValueError("Each experiment unit must have a non-empty user_id.")
    if units["user_id"].duplicated().any():
        raise ValueError("Expected one row per experiment unit; duplicate user_id values found.")


def plot_cumulative_trend(
    df, metrics, trend_names, groups, control, treatments, chart_path, experiment_name,
    separate_metric_charts=False,
):
    import warnings

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.font_manager import FontProperties

    if not trend_names:
        raise ValueError("--trend-metrics must contain at least one metric name.")
    metric_lookup = {metric["name"]: metric for metric in metrics}
    missing = [name for name in trend_names if name not in metric_lookup]
    if missing:
        raise ValueError(f"Trend metric(s) missing from metric config: {missing}")
    if len(trend_names) != len(set(trend_names)):
        raise ValueError("--trend-metrics must not contain duplicates.")
    validate_experiment_units(df, groups)
    date_col = next((name for name in ("entry_date", "exposure_date") if name in df.columns), None)
    if date_col is None:
        raise ValueError("Cumulative trend requires entry_date or exposure_date.")

    data = df[df["group_name"].isin(groups)].copy()
    data[date_col] = pd.to_datetime(data[date_col], errors="coerce").dt.normalize()
    if data[date_col].isna().any():
        raise ValueError(f"Cumulative trend has missing or invalid {date_col} values.")
    dates = sorted(data[date_col].unique())
    if not dates:
        raise ValueError("Cumulative trend has no experiment units.")
    for name in trend_names:
        columns = name.split("/") if metric_lookup[name]["type"] == "ratio" else [name]
        for column in columns:
            data[column] = pd.to_numeric(data[column], errors="coerce").fillna(0)

    font_path = Path("/System/Library/AssetsV2/com_apple_MobileAsset_Font8/86ba2c91f017a3749571a82f2c6d890ac7ffb2fb.asset/AssetData/PingFang.ttc")
    font = FontProperties(fname=str(font_path)) if font_path.exists() else FontProperties()
    colors = ["#2563EB", "#D97706", "#059669", "#9333EA"]
    if separate_metric_charts and len(trend_names) > 1:
        chart_paths = {treatment: [] for treatment in treatments}
        for metric_index, name in enumerate(trend_names, start=1):
            safe_metric = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or f"metric_{metric_index}"
            metric_chart_path = chart_path.with_name(
                f"{chart_path.stem}_{metric_index}_{safe_metric}{chart_path.suffix}"
            )
            metric_paths = plot_cumulative_trend(
                df, metrics, [name], groups, control, treatments,
                metric_chart_path, experiment_name, separate_metric_charts=False,
            )
            for treatment in treatments:
                chart_paths[treatment].extend(metric_paths[treatment])
        return chart_paths
    ncols = 2 if len(trend_names) > 1 else 1
    nrows = math.ceil(len(trend_names) / ncols)
    analyzer = ExperimentAnalysis()
    chart_paths = {}
    for index, treatment in enumerate(treatments):
        pair = data[data["group_name"].isin([control, treatment])]
        fig, axes = plt.subplots(nrows, ncols, figsize=(7.5 * ncols, 4.6 * nrows + 0.8), squeeze=False)
        for ax, name in zip(axes.flat, trend_names):
            metric = metric_lookup[name]
            scale = 100 if metric["type"] == "proportion" else 1
            unit = "（百分点）" if scale == 100 else ""
            points = []
            for date in dates:
                cumulative = pair[pair[date_col] <= date]
                control_rows = cumulative[cumulative["group_name"] == control]
                treatment_rows = cumulative[cumulative["group_name"] == treatment]
                if len(control_rows) < 2 or len(treatment_rows) < 2:
                    continue
                if metric["type"] == "ratio":
                    denominator = name.split("/")[1]
                    if control_rows[denominator].sum() == 0 or treatment_rows[denominator].sum() == 0:
                        continue
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    with np.errstate(all="ignore"):
                        try:
                            result = analyzer.run_statistical_tests(
                                cumulative, [name], [metric["type"]], "group_name", [treatment], control
                            ).iloc[0]
                        except ZeroDivisionError:
                            continue
                ci = result["Confidence_Interval"]
                values = np.asarray([result["Absolute_Diff"], ci[0], ci[1]], dtype=float)
                if np.isfinite(values).all():
                    points.append((date, *values * scale))
            if points:
                x, y, lower, upper = zip(*points)
                y = np.asarray(y)
                lower = np.asarray(lower)
                upper = np.asarray(upper)
                ax.errorbar(
                    x, y, yerr=[np.maximum(y - lower, 0), np.maximum(upper - y, 0)],
                    fmt="o-", color=colors[index % len(colors)], markerfacecolor="white",
                    markeredgewidth=1.7, linewidth=2, markersize=5.5,
                    elinewidth=1.4, capsize=5, capthick=1.4,
                    label=f"{treatment} - {control}",
                )
                ax.legend(loc="best", frameon=False, fontsize=9)
            ax.axhline(0, color="#6B7280", linestyle="--", linewidth=1)
            ax.grid(axis="y", color="#D1D5DB", alpha=0.7)
            ax.set_axisbelow(True)
            ax.set_title(f"{metric['label']}绝对差异{unit}", loc="left", fontproperties=font, fontsize=11)
            tick_step = max(1, math.ceil(len(dates) / 12))
            tick_dates = dates[::tick_step]
            if tick_dates[-1] != dates[-1]:
                tick_dates.append(dates[-1])
            ax.set_xticks(tick_dates)
            ax.set_xticklabels([pd.Timestamp(date).strftime("%m/%d") for date in tick_dates], fontsize=9)
        for ax in list(axes.flat)[len(trend_names):]:
            ax.set_visible(False)
        fig.suptitle(f"{experiment_name}：{treatment} 相对 {control} 累计差异与 95% 置信区间", fontproperties=font, fontsize=15)
        fig.tight_layout(rect=(0, 0, 1, 0.96))
        safe_group = re.sub(r"[^A-Za-z0-9_-]+", "_", treatment).strip("_") or "group"
        output = chart_path.with_name(f"{chart_path.stem}_{index + 1}_{safe_group}{chart_path.suffix}")
        fig.savefig(output, dpi=180, facecolor="white")
        plt.close(fig)
        chart_paths[treatment] = [output]
    return chart_paths



def cuped_table(df, metrics, control, treatments):
    """Estimate a common within-arm slope on experiment-unit contributions."""
    from scipy.stats import norm
    rows = []
    arms = [control, *treatments]
    masks = [(df.group_name == arm).to_numpy() for arm in arms]
    if min(map(np.sum, masks)) < 2:
        raise ValueError("At least two units per comparison arm required")
    for metric in metrics:
        name = metric["name"]
        fields = name.split("/")
        cov = metric.get("cuped", "/".join("pre_" + f for f in fields))
        pre = cov.split("/") if cov else []
        reason = ""
        if not pre or not set(pre).issubset(df.columns):
            reason = "缺历史列"
        elif len(pre) > 2 or any(not f.startswith("pre_") or f in fields for f in pre):
            raise ValueError("CUPED requires distinct pre_ columns")
        else:
            hist = df[pre].apply(pd.to_numeric, errors="raise").to_numpy(float)
            if not np.isfinite(hist).all():
                raise ValueError("Resolve missing historical values explicitly before exporting the CSV")
            x = hist[:, 0]
            if len(pre) == 2:
                z = hist[:, 1]
                if z.mean() == 0:
                    reason = "历史分母为零"
                else:
                    x = (x - x.sum() / z.sum() * z) / z.mean()
        means, scores = [], []
        for mask in masks:
            y = df.loc[mask, fields[0]].to_numpy(float)
            if len(fields) == 2:
                z = df.loc[mask, fields[1]].to_numpy(float)
                if z.mean() == 0:
                    reason = "实验组或对照组分母为零"
                    break
                means.append(y.sum() / z.sum())
                scores.append((y - means[-1] * z) / z.mean())
            else:
                means.append(y.mean())
                scores.append(y - means[-1])
        if not reason:
            centers = [x[i].mean() for i in masks]
            xc = [x[i] - m for i, m in zip(masks, centers)]
            den = sum(np.sum(t*t) for t in xc)
            if den <= 0:
                reason = "历史无组内变异"
        if reason:
            for g in treatments:
                rows.append([g, metric["label"], cov, *([np.nan]*9), reason])
            continue
        theta = sum(np.sum(t*y) for t,y in zip(xc,scores)) / den
        adjusted = means - theta * (np.asarray(centers) - x.mean())
        v = np.array([np.var(y,ddof=1)/len(y) for y in scores])
        va = np.array([np.var(y-theta*t,ddof=1)/len(y) for y,t in zip(scores,xc)])
        for j,g in enumerate(treatments,1):
            delta = adjusted[j] - adjusted[0]
            se = np.sqrt(va[j]+va[0])
            p = 2*norm.sf(abs(delta/se)) if se > 0 else np.nan
            gain = 1-se**2/(v[j]+v[0]) if v[j]+v[0] > 0 else np.nan
            rows.append([g,metric["label"],cov,adjusted[0],adjusted[j],delta,
                         delta/adjusted[0] if adjusted[0] else np.nan,
                         delta-1.96*se,delta+1.96*se,theta,gain,p,
                         "" if np.isfinite(p) else "残差方差为零"])
    out = pd.DataFrame(rows,columns="实验组 指标 协变量 对照值 实验值 绝对差 相对差 CI下界 CI上界 θ 方差降低 p 备注".split())
    out["BH_p"] = fdr_bh_valid_only(out.p,0.05)
    out["BH结论"] = np.where(out.BH_p.isna(),"无法调节或检验",np.where(out.BH_p<.05,"显著","不显著"))
    return out.sort_values("实验组",key=lambda x:x.map(dict(zip(treatments,range(len(treatments))))),kind="stable")


def analyze_dataset(df, report_path, experiment_name, groups, control, treatments, expected_ratios, metric_config_path, trend_chart_paths=None):
    validate_experiment_units(df, groups)
    df = df[df["group_name"].isin(groups)].copy()
    metrics = load_metric_config(metric_config_path, df.columns)
    metric_names = [metric["name"] for metric in metrics]
    metric_types = [metric["type"] for metric in metrics]
    metric_labels = {metric["name"]: metric.get("label", metric["name"]) for metric in metrics}
    metric_order = {metric["name"]: idx for idx, metric in enumerate(metrics)}
    treatment_order = {group: idx for idx, group in enumerate(treatments)}

    for metric in metrics:
        if metric["type"] == "ratio":
            x_var, y_var = metric["name"].split("/")
            df[x_var] = pd.to_numeric(df[x_var], errors="coerce").fillna(0)
            df[y_var] = pd.to_numeric(df[y_var], errors="coerce").fillna(0)
        else:
            df[metric["name"]] = pd.to_numeric(df[metric["name"]], errors="coerce").fillna(0)

    group_counts = df.groupby("group_name")["user_id"].nunique().reindex(groups)
    srm_input = group_counts.reset_index().rename(columns={"user_id": "user_cnt"})
    srm_detail, srm_stats = chi2_test_multigroup(
        data=srm_input,
        group_col="group_name",
        count_col="user_cnt",
        expected_ratios=expected_ratios,
    )
    srm_detail = srm_detail.reset_index().rename(
        columns={
            "observed": "observed_users",
            "expected": "expected_users",
            "relative_diff": "relative_diff_vs_expected",
        }
    )
    srm_detail["observed_ratio"] = srm_detail["observed_users"] / srm_detail["observed_users"].sum()
    srm_detail["expected_ratio"] = expected_ratios
    srm_detail["chi2_stat"] = srm_stats["chi2_stat"]
    srm_detail["p_value"] = srm_stats["p_value"]
    srm_detail["significance"] = srm_stats["significance"]
    srm_detail = srm_detail[
        [
            "group_name",
            "observed_users",
            "expected_users",
            "observed_ratio",
            "expected_ratio",
            "relative_diff_vs_expected",
            "chi2_stat",
            "p_value",
            "significance",
        ]
    ]

    analyzer = ExperimentAnalysis()
    raw = analyzer.run_statistical_tests(
        data=df,
        metrics=metric_names,
        metric_types=metric_types,
        groupname="group_name",
        treated_labels=treatments,
        control_label=control,
        is_two_sided=True,
        alternative="two-sided",
        bh_correction=False,
    )
    # Keep full precision for BH even when the legacy batch interface rounds.
    raw["P_Value"] = [getattr(analyzer, "test_" + kind)(
        df, "group_name", arm, control, *name.split("/"))[5]
        for arm in treatments for name, kind in zip(metric_names, metric_types)]
    raw["Treatment_Sort"] = raw["Treatment_Group"].map(treatment_order)
    raw["Metric_Sort"] = raw["Metric"].map(metric_order)
    raw = raw.sort_values(["Treatment_Sort", "Metric_Sort"]).reset_index(drop=True)
    raw.insert(0, "Control_Group", control)
    raw["Metric_Label"] = raw["Metric"].map(metric_labels)
    raw["Metric_Type"] = raw["Metric"].map({metric["name"]: metric["type"] for metric in metrics})
    raw["Relative_Diff_Pct"] = raw["Relative_Diff"] * 100
    raw["Control_N"] = int(group_counts.loc[control])
    raw["Treatment_N"] = raw["Treatment_Group"].map(group_counts.to_dict()).astype(int)
    raw["CI_Lower"] = raw["Confidence_Interval"].apply(lambda x: float(x[0]) if isinstance(x, list) and len(x) > 1 else np.nan)
    raw["CI_Upper"] = raw["Confidence_Interval"].apply(lambda x: float(x[1]) if isinstance(x, list) and len(x) > 1 else np.nan)
    raw["P_Value_BH"] = fdr_bh_valid_only(raw["P_Value"], analyzer.alpha)
    raw["Significance_BH"] = np.where(
        raw["P_Value_BH"].isna(),
        "无法检验",
        np.where(raw["P_Value_BH"] < analyzer.alpha, "显著", "不显著"),
    )
    raw["Test_Note"] = ""
    raw.loc[raw["P_Value"].isna(), "Test_Note"] = "算法返回NaN：通常由于对照组均值为0或两组方差为0，无法用当前t/z检验稳定评估。"
    raw.loc[np.isinf(raw["Relative_Diff_Pct"]), "Test_Note"] = raw.loc[
        np.isinf(raw["Relative_Diff_Pct"]), "Test_Note"
    ].where(
        raw.loc[np.isinf(raw["Relative_Diff_Pct"]), "Test_Note"].ne(""),
        "对照组指标值为0，相对差异无穷大；应看绝对差和p-value。",
    )

    report_rows = []
    for _, row in raw.iterrows():
        is_prop = row["Metric_Type"] == "proportion"
        report_rows.append(
            {
                "实验组": row["Treatment_Group"],
                "对照组": row["Control_Group"],
                "指标": row["Metric_Label"],
                "指标类型": row["Metric_Type"],
                "实验组N": int(row["Treatment_N"]),
                "对照组N": int(row["Control_N"]),
                "实验组指标值": fmt_pct(row["Treatment_Value"]) if is_prop else fmt_num(row["Treatment_Value"]),
                "对照组指标值": fmt_pct(row["Control_Value"]) if is_prop else fmt_num(row["Control_Value"]),
                "绝对差异": fmt_pct(row["Absolute_Diff"]) if is_prop else fmt_num(row["Absolute_Diff"]),
                "相对差异": fmt_rel(row["Relative_Diff_Pct"]),
                "p-value": fmt_p(row["P_Value"]),
                "BH p-value": fmt_p(row["P_Value_BH"]),
                "BH显著性": row["Significance_BH"],
                "备注": row["Test_Note"],
            }
        )
    report = pd.DataFrame(report_rows)

    significant = report[report["BH显著性"] == "显著"]
    unable = report[report["BH显著性"] == "无法检验"]
    sections = [
            f"# {experiment_name} AB Analysis",
            "",
            "## Core Conclusion",
            f"- SRM: {srm_stats['significance']} (p={srm_stats['p_value']:.6f}).",
            f"- Significant BH-adjusted results: {len(significant)} / {len(report)}.",
            f"- Unable-to-test rows: {len(unable)}; inspect sparse or zero-control metrics.",
            "",
            "## SRM",
            markdown_table(srm_detail),
            "",
            "## Hypothesis Tests",
            markdown_table(report),
    ]
    cuped = cuped_table(df, metrics, control, treatments)
    cuped["CUPED显著性"] = np.where(
        cuped.p.isna(), "无法调节或检验", np.where(cuped.p < .05, "显著", "不显著")
    )
    display = cuped.copy()
    for col in ["相对差","方差降低"]:
        display[col] = display[col].map(lambda v: f"{v:+.2%}" if np.isfinite(v) else "—")
    for col in ["对照值","实验值","绝对差","CI下界","CI上界","θ","p","BH_p"]:
        display[col] = display[col].map(lambda v: f"{v:.7g}" if np.isfinite(v) else "—")
    sections[4:6] = [
        f"- CUPED 原始 P 值显著 {(cuped.p < .05).sum()} 项，无法调节或检验 {cuped.p.isna().sum()} 项。",
        f"- 经典检验补充（BH 校正后）显著 {len(significant)} 项，无法检验 {len(unable)} 项。",
    ]
    sections[sections.index("## Hypothesis Tests")] = "## 经典检验"
    index = sections.index("## 经典检验")
    sections[index:index] = ["## CUPED 主结果", "",
        "主判断使用未舍入的双侧 CUPED 原始 P 值 < 0.05。BH 与经典检验仅供复核。比例按 0–1 展示，区间为单项绝对差的 95% 区间。缺少可用协变量时不作 CUPED 判断。", "",
        markdown_table(display), ""]
    if trend_chart_paths:
        sections.extend([
            "", "## Cumulative Trend", "",
            "Treatment minus control; capped vertical error bars are pointwise 95% confidence intervals.",
        ])
        for treatment, chart_paths in trend_chart_paths.items():
            sections.extend(["", f"### {treatment} vs {control}"])
            for chart_path in chart_paths:
                sections.extend(["", f"![{treatment} cumulative trend: {chart_path.stem}]({chart_path.name})"])
    markdown = "\n".join(sections)
    report_path.write_text(markdown + "\n", encoding="utf-8")

    return {
        "report_path": report_path,
        "srm_detail": srm_detail,
        "srm_stats": srm_stats,
        "report": report,
        "cuped": cuped,
    }


CLASSIC = "经典检验"


def numeric_frame(df, metrics, groups):
    validate_experiment_units(df, groups)
    df = df[df["group_name"].isin(groups)].copy()
    for column in {c for m in metrics for c in m["name"].split("/")}:
        df[column] = pd.to_numeric(df[column], errors="coerce").fillna(0)
    return df


def report_rows(df, metrics, control, treatments):
    """Unrounded CUPED rows keyed by metric name; classical rows where CUPED is unavailable."""
    df = numeric_frame(df, metrics, [control, *treatments])
    out = cuped_table(df, [{**m, "label": m["name"]} for m in metrics], control, treatments)
    kinds = {m["name"]: m["type"] for m in metrics}
    analyzer = ExperimentAnalysis()
    for i, row in out[out["p"].isna()].iterrows():
        name = row["指标"]
        test, base, diff, _, _, p, _, ci = getattr(analyzer, "test_" + kinds[name])(
            df, "group_name", row["实验组"], control, *name.split("/"))
        out.loc[i, "协变量"] = CLASSIC
        if p is not None and np.isfinite(p):
            out.loc[i, ["对照值", "实验值", "绝对差", "相对差", "CI下界", "CI上界", "p"]] = [
                base, test, diff, diff / base if base else np.nan, ci[0], ci[1], p]
            out.loc[i, "备注"] = f"{CLASSIC}：{row['备注']}"
    return out.drop(columns=["BH_p", "BH结论"]).assign(BH_p=fdr_bh_valid_only(out["p"], 0.05))


def cumulative_cuped(df, metrics, control, treatments):
    """Cumulative treatment-control CUPED differences by first exposure date."""
    df = numeric_frame(df, metrics, [control, *treatments])
    column = next((c for c in ("entry_date", "exposure_date") if c in df.columns), None)
    if column is None:
        raise ValueError("Cumulative trend requires entry_date or exposure_date.")
    day = pd.to_datetime(df[column].astype(str), errors="raise").dt.normalize()
    frames = {}
    for date in pd.date_range(day.min(), day.max()):
        part = df[day <= date]
        if part["group_name"].value_counts().reindex([control, *treatments]).fillna(0).min() < 2:
            continue
        table = cuped_table(part, [{**m, "label": m["name"]} for m in metrics], control, treatments)
        if table["p"].isna().any():
            frames.clear()  # keep one unbroken run of dates that ends on the last day
            continue
        frames[date.strftime("%Y-%m-%d")] = table.set_index(["实验组", "指标"])
    if not frames:
        raise ValueError("CUPED is unavailable on the last date; check the pre_ columns of the trend metrics.")
    items = []
    for m in metrics:
        scale = 100 if m["type"] == "proportion" else 1
        items.append({"label": m.get("label", m["name"]), "unit": "pp" if scale == 100 else m.get("unit", m.get("label", m["name"])),
                      "series": {f"{g} − {control}": {
                          d: [float(t.loc[(g, m["name"]), c]) * scale for c in ("绝对差", "CI下界", "CI上界")]
                          for d, t in frames.items()} for g in treatments}})
    return {"dates": list(frames), "scope": "全部进组单位", "metrics": items}


def main():
    parser = argparse.ArgumentParser(description="Analyze an experiment-unit-level CSV. Runs offline and never queries a warehouse.")
    parser.add_argument("--input-csv", required=True, help="Experiment-unit-level CSV exported with your own data access.")
    parser.add_argument("--output-dir", default=".", help="Directory for the single Markdown report.")
    parser.add_argument("--experiment-name", default="ab_analysis", help="Output file prefix.")
    parser.add_argument("--groups", default="V0,V1,V2", help="Comma-separated group names for SRM.")
    parser.add_argument("--control", default="V0", help="Control group label.")
    parser.add_argument("--treatments", default="V1,V2", help="Comma-separated treatment labels, output sorted in this order.")
    parser.add_argument("--expected-ratios", help="Comma-separated SRM expected ratios. Defaults to equal split.")
    parser.add_argument("--metric-config", help="Metric config JSON. Defaults to known metrics present in the CSV.")
    parser.add_argument(
        "--trend-metric-config",
        help="Optional metric config JSON used only for cumulative trend charts; hypothesis tests still use --metric-config.",
    )
    parser.add_argument("--trend-metrics", help="Comma-separated metric names for a cumulative trend chart with 95%% CI error bars.")
    parser.add_argument("--trend-one-chart-per-metric", action="store_true", help="Write a separate cumulative trend PNG for each selected metric.")
    parser.add_argument("--cup-csv", help="Write unrounded results for ray-ab-experiment-report (cup.csv).")
    parser.add_argument("--trend-json", help="Write cumulative CUPED differences of --trend-metrics for ray-ab-experiment-report (trend.json).")
    args = parser.parse_args()
    if args.trend_json and not args.trend_metrics:
        parser.error("--trend-json requires --trend-metrics")

    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    groups = parse_list(args.groups)
    treatments = parse_list(args.treatments)
    expected_ratios = parse_ratios(args.expected_ratios, len(groups))

    data = pd.read_csv(Path(args.input_csv).expanduser().resolve())

    trend_chart_paths = None
    if args.trend_metrics:
        trend_chart_paths = plot_cumulative_trend(
            df=data,
            metrics=load_metric_config(args.trend_metric_config or args.metric_config, data.columns),
            trend_names=parse_list(args.trend_metrics),
            groups=groups,
            control=args.control,
            treatments=treatments,
            chart_path=output_dir / f"{args.experiment_name}_trend.png",
            experiment_name=args.experiment_name,
            separate_metric_charts=args.trend_one_chart_per_metric,
        )

    result = analyze_dataset(
        df=data,
        report_path=output_dir / f"{args.experiment_name}_report.md",
        experiment_name=args.experiment_name,
        groups=groups,
        control=args.control,
        treatments=treatments,
        expected_ratios=expected_ratios,
        metric_config_path=args.metric_config,
        trend_chart_paths=trend_chart_paths,
    )

    print(f"Report written: {result['report_path']}")
    if trend_chart_paths:
        for group_chart_paths in trend_chart_paths.values():
            for trend_chart_path in group_chart_paths:
                print(f"Trend chart written: {trend_chart_path}")
    if args.cup_csv:
        rows = report_rows(data, load_metric_config(args.metric_config, data.columns), args.control, treatments)
        rows.to_csv(Path(args.cup_csv).expanduser(), index=False)
        print(f"Report input written: {args.cup_csv}")
    if args.trend_json:
        lookup = {m["name"]: m for m in load_metric_config(args.trend_metric_config or args.metric_config, data.columns)}
        spec = cumulative_cuped(data, [lookup[n] for n in parse_list(args.trend_metrics)], args.control, treatments)
        Path(args.trend_json).expanduser().write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        print(f"Trend input written: {args.trend_json}")


if __name__ == "__main__":
    main()
