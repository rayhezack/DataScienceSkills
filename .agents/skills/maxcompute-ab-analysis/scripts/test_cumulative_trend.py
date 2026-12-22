import importlib.util
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
import numpy as np
import pandas as pd
from scipy import stats


SCRIPT_DIR = Path(__file__).resolve().parent


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


runner = load_module("ab_runner_under_test", SCRIPT_DIR / "run_ab_analysis.py")
analyzer = runner.ExperimentAnalysis()


class VarianceTests(unittest.TestCase):
    def test_mean_uses_sample_variance_and_welch_interval(self):
        control = np.array([1.0, 2.0, 3.0, 7.0])
        treatment = np.array([2.0, 4.0, 5.0, 8.0])
        data = pd.DataFrame({"group": ["control"] * 4 + ["test"] * 4,
                             "value": np.r_[control, treatment]})
        result = analyzer.test_mean(data, "group", "test", "control", "value")
        vc = np.var(control, ddof=1) / len(control)
        vt = np.var(treatment, ddof=1) / len(treatment)
        df = (vc + vt) ** 2 / (vc ** 2 / 3 + vt ** 2 / 3)
        margin = stats.t.ppf(0.975, df) * math.sqrt(vc + vt)
        self.assertAlmostEqual(result[7][0], round(result[2] - margin, 6), places=6)
        self.assertAlmostEqual(result[7][1], round(result[2] + margin, 6), places=6)

    def test_proportion_uses_binomial_variance(self):
        data = pd.DataFrame({"group": ["control"] * 6 + ["test"] * 6,
                             "converted": [0, 0, 0, 1, 1, 1, 0, 0, 1, 1, 1, 1]})
        result = analyzer.test_proportion(data, "group", "test", "control", "converted")
        pc, pt = 3 / 6, 4 / 6
        se = math.sqrt(pc * (1 - pc) / 6 + pt * (1 - pt) / 6)
        margin = stats.norm.ppf(0.975) * se
        self.assertAlmostEqual(result[7][0], round(result[2] - margin, 6), places=6)
        self.assertAlmostEqual(result[7][1], round(result[2] + margin, 6), places=6)

    def test_ratio_delta_variance_preserves_unit_covariance(self):
        x = np.array([0.0, 10.0, 20.0, 0.0, 40.0])
        y = np.array([0.0, 1.0, 1.0, 0.0, 1.0])
        ratio = x.sum() / y.sum()
        expected = np.var(x - ratio * y, ddof=1) / (len(x) * y.mean() ** 2)
        independent = (np.var(x, ddof=1) / len(x) / y.mean() ** 2
                       + x.mean() ** 2 * np.var(y, ddof=1) / len(x) / y.mean() ** 4)
        self.assertAlmostEqual(analyzer._get_ratio_variance(x, y), expected)
        self.assertNotAlmostEqual(expected, independent)

        other_x = np.array([0.0, 12.0, 0.0, 24.0, 36.0])
        other_y = np.array([0.0, 1.0, 0.0, 1.0, 1.0])
        data = pd.DataFrame({"group": ["control"] * 5 + ["test"] * 5,
                             "amount": np.r_[x, other_x], "payer": np.r_[y, other_y]})
        result = analyzer.test_ratio(data, "group", "test", "control", "amount", "payer")
        other_variance = analyzer._get_ratio_variance(other_x, other_y)
        df = (expected + other_variance) ** 2 / (expected ** 2 / 4 + other_variance ** 2 / 4)
        margin = stats.t.ppf(0.975, df) * math.sqrt(expected + other_variance)
        self.assertAlmostEqual(result[7][0], round(result[2] - margin, 6), places=6)
        self.assertAlmostEqual(result[7][1], round(result[2] + margin, 6), places=6)


class TrendChartTests(unittest.TestCase):
    def test_duplicate_experiment_units_are_rejected(self):
        data = pd.DataFrame({"group_name": ["control", "test"], "user_id": ["same", "same"]})
        with self.assertRaisesRegex(ValueError, "duplicate user_id"):
            runner.validate_experiment_units(data, ["control", "test"])

    def test_report_export_matches_cuped_table_and_trend_end(self):
        rng = np.random.default_rng(7)
        n = 4000
        pre = rng.poisson(2, n)
        group = np.where(np.arange(n) % 2, "V1", "V0")
        data = pd.DataFrame({
            "group_name": group, "user_id": np.arange(n),
            "entry_date": pd.to_datetime("2026-01-01") + pd.to_timedelta(rng.integers(0, 10, n), unit="D"),
            "orders": pre + rng.poisson(1, n) + (group == "V1") * 0.2, "pre_orders": pre,
            "is_pay": rng.binomial(1, 0.2, n),
        })
        metrics = [{"name": "orders", "type": "mean", "label": "人均订单"},
                   {"name": "is_pay", "type": "proportion", "label": "付费率"}]
        rows = runner.report_rows(data, metrics, "V0", ["V1"]).set_index("指标")
        self.assertEqual(rows.loc["orders", "协变量"], "pre_orders")
        self.assertGreater(rows.loc["orders", "方差降低"], 0.3)
        paid = data.groupby("group_name")["is_pay"].mean()
        classic = rows.loc["is_pay"]
        self.assertEqual(classic["协变量"], runner.CLASSIC)
        self.assertAlmostEqual(classic["对照值"], paid["V0"])
        self.assertAlmostEqual(classic["绝对差"], paid["V1"] - paid["V0"])
        self.assertTrue(classic["CI下界"] < classic["绝对差"] < classic["CI上界"])
        trend = runner.cumulative_cuped(data, metrics[:1], "V0", ["V1"])
        self.assertEqual(len(trend["dates"]), 10)
        last = trend["metrics"][0]["series"]["V1 − V0"][trend["dates"][-1]]
        np.testing.assert_allclose(last, rows.loc["orders", ["绝对差", "CI下界", "CI上界"]].astype(float))
        with self.assertRaises(ValueError):
            runner.cumulative_cuped(data, metrics[1:], "V0", ["V1"])

    def test_each_treatment_gets_its_own_chart_with_capped_error_bars(self):
        data = pd.DataFrame([
            ("control", "c1", "2026-10-20", 0, 0.0, 0),
            ("test", "t1", "2026-10-20", 1, 9.0, 1),
            ("control", "c2", "2026-10-21", 1, 10.0, 1),
            ("control", "c3", "2026-10-21", 0, 20.0, 1),
            ("test", "t2", "2026-10-21", 0, 0.0, 0),
            ("test", "t3", "2026-10-21", 1, 15.0, 1),
            ("control", "c4", "2026-10-22", 1, 0.0, 0),
            ("test", "t4", "2026-10-22", 1, 25.0, 1),
            ("test_b", "b1", "2026-10-20", 0, 0.0, 0),
            ("test_b", "b2", "2026-10-21", 1, 8.0, 1),
            ("test_b", "b3", "2026-10-21", 0, 12.0, 1),
            ("test_b", "b4", "2026-10-22", 1, 20.0, 1),
        ], columns=["group_name", "user_id", "entry_date", "is_create", "gmv_usd", "is_pay"])
        metrics = [
            {"name": "is_create", "type": "proportion", "label": "创作率"},
            {"name": "gmv_usd", "type": "mean", "label": "人均GMV"},
            {"name": "gmv_usd/is_pay", "type": "ratio", "label": "付费客单价"},
        ]
        calls = []
        original_errorbar = Axes.errorbar

        def capture_errorbar(ax, *args, **kwargs):
            calls.append((ax.figure, args, kwargs))
            return original_errorbar(ax, *args, **kwargs)

        with tempfile.TemporaryDirectory() as directory:
            chart = Path(directory) / "trend.png"
            report = Path(directory) / "report.md"
            with patch.object(Axes, "errorbar", new=capture_errorbar), \
                 patch.object(Axes, "fill_between", side_effect=AssertionError("shaded CI is not allowed")):
                charts = runner.plot_cumulative_trend(data, metrics, [m["name"] for m in metrics],
                                                      ["control", "test", "test_b"], "control",
                                                      ["test", "test_b"], chart, "AA")
            self.assertEqual(set(charts), {"test", "test_b"})
            self.assertNotEqual(charts["test"], charts["test_b"])
            self.assertFalse(chart.exists())
            self.assertTrue(all(len(paths) == 1 and paths[0].is_file() for paths in charts.values()))
            self.assertEqual(len(calls), 6)
            figure_labels = {}
            for figure, args, kwargs in calls:
                figure_labels.setdefault(figure, set()).add(kwargs["label"])
                self.assertEqual(len(args[0]), 2)  # First day has fewer than two units per group.
                self.assertEqual(np.asarray(kwargs["yerr"]).shape, (2, 2))
                self.assertGreater(kwargs["capsize"], 0)
                self.assertEqual(kwargs["markerfacecolor"], "white")
            self.assertEqual(set(map(frozenset, figure_labels.values())),
                             {frozenset({"test - control"}), frozenset({"test_b - control"})})
            with patch.object(runner, "load_metric_config", return_value=metrics):
                runner.analyze_dataset(data, report, "AA", ["control", "test", "test_b"],
                                       "control", ["test", "test_b"], [1/3, 1/3, 1/3], None, charts)
            content = report.read_text(encoding="utf-8")
            for treatment, paths in charts.items():
                for path in paths:
                    self.assertIn(f"![{treatment} cumulative trend: {path.stem}]({path.name})", content)


if __name__ == "__main__":
    unittest.main()
