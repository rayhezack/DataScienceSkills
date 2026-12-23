import csv
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check
import drill_check
import evidence as ev
import from_recovery
import lint_text
import report
import trend
import verify

HERE = Path(__file__).resolve().parent
BODY = "<p>人均订单量 {{V1|orders|rel}}，付费率 {{V1|rate|abs}}</p>"


class TestReport(unittest.TestCase):
    def setUp(self):
        self.d = report.load_spec(HERE / "example.json")
        self.values = ev.load_results(HERE / "cup.csv", self.d["metrics"])
        self.t = json.loads((HERE / "trend.json").read_text())

    def custom(self, before, after):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "cup.csv"
            path.write_text((HERE / "cup.csv").read_text().replace(before, after))
            return ev.load_results(path, self.d["metrics"])

    def test_cuped(self):
        s = ev.sheet(self.d, self.values, "A")
        self.assertEqual(s["values"][1][-2:], [0.04537, "显著"])
        self.assertEqual(s["values"][2][-1], "不显著")
        self.assertEqual(s["styles"][0]["cell_merges"], [dict(range="A2:A3")])
        self.assertIn(
            dict(range="E2:F2", **ev.STYLE["positive"]), s["styles"][0]["cell_styles"]
        )
        self.assertEqual(len(s["values"][0]), 8)

    def test_critical(self):
        for p, show, sig in [
            (0.049999, "<0.0500", "显著"),
            (0.05, 0.05, "不显著"),
            (0.050001, ">0.0500", "不显著"),
            (0.000001, "<0.0001", "显著"),
        ]:
            data = self.custom("0.04537", str(p))
            self.assertEqual(ev.sheet(self.d, data, "A")["values"][1][-2:], [show, sig])

    def test_missing(self):
        with self.assertRaises(ValueError):
            self.custom("0.04537", "")
        data = self.custom("0.04537,0.149,", ",0.149,缺历史列")
        self.assertEqual(data["V1", "orders"][-1], "无法检验")
        with self.assertRaises(ValueError):
            report.fill(self.d, data, BODY)

    def test_invalid(self):
        for a, b in [
            ("pre_orders", "pre_bad"),
            ("0.04537", "-1"),
            ("0.03963", "-1"),
            ("0.12,", "0.11,"),
            (",p,", ",old,"),
        ]:
            with self.assertRaises(ValueError):
                self.custom(a, b)

    def test_relative(self):
        data = self.custom("0.1,0.12,0.02,0.2", "0,0.02,0.02,")
        with self.assertRaises(ValueError):
            report.fill(self.d, data, BODY)

    def test_delta_colors(self):
        for delta, p, color in [(-.1904, .0407, "251,191,188"), (.12, .04999, "183,237,177")]:
            data = {("V1","m"): [1+delta,1,delta,delta,p,""]}
            result = ev.cite("{{V1|m|rel}} {{V1|m|abs}} {{V1|m|test}}",data,{"m":{"type":"rate"}})
            self.assertEqual(result.count(color), 2)
            self.assertIn(f">{delta:+.2%}</span>", result)
        flat = ev.cite("{{V1|m|rel}}", {("V1", "m"): [.95, 1, -.05, -.05, .05, ""]}, {"m": {"type": "rate"}})
        self.assertEqual(flat, '<span background-color="rgba(222,224,227,0.8)">-5.00%</span>')

    def test_fill(self):
        out = report.fill(self.d, self.values, BODY)
        text = "".join(ET.fromstring("<doc>" + out + "</doc>").itertext())
        self.assertIn("+20.00%", text)
        self.assertIn("-1.000pp", text)
        self.assertNotIn("{{", out)
        with self.assertRaises(ValueError):
            report.fill(self.d, self.values, "<p>BH修正显著性</p>")
        with self.assertRaises(ET.ParseError):
            report.fill(self.d, self.values, "<p>未闭合")

    def test_window(self):
        with self.assertRaises(ValueError):
            report.check_spec(dict(self.d, pre_end=self.d["start"]))
        m = self.d["metrics"]["orders"]
        m.update(days=7, last_entry=self.d["start"])
        with self.assertRaises(ValueError):
            report.check_spec(self.d)
        m.update(days=6)
        report.check_spec(self.d)
        m.update(covariate="pre_a/b")
        with self.assertRaises(ValueError):
            report.check_spec(self.d)

    def test_unpaid(self):
        self.d["first_subscription"] = dict(
            overall="orders",
            unpaid="rate",
            eligibility="before_entry",
            history_start="2024-01-01",
        )
        with self.assertRaises(ValueError):
            report.check_spec(self.d)
        self.d["metrics"]["rate"]["denominator"] = "进组前未付费人数"
        report.check_spec(self.d)
        self.d["first_subscription"]["eligibility"] = "after"
        with self.assertRaises(ValueError):
            report.check_spec(self.d)

    def test_chart(self):
        text = trend.render(self.t)
        self.assertIn("累计 CUPED 估计", text)
        self.assertIn("累计 经典 估计", trend.render(dict(self.t, estimator="经典")))
        self.assertEqual(verify.html(text), 6)
        self.assertIn('<div class="panels">', text)
        one = dict(self.t["metrics"][0]); one["series"] = dict(list(one["series"].items())[:1])
        for n, css in [(1, "panels"), (2, "panels side"), (3, "panels side three")]:
            self.assertIn(f'<div class="{css}">', trend.render(dict(self.t, metrics=[one] * n)))
        with self.assertRaises(ValueError):
            verify.html(text.replace('class="bar"', 'class="broken"', 1))
        with self.assertRaises(ValueError):
            verify.html(text.replace("h8.00", "", 1))
        dates = self.t["dates"]
        self.t["metrics"][0]["series"] = {"V1": dict.fromkeys(dates, [0, 0, 0])}
        self.assertEqual(verify.html(trend.render(self.t)), 3)
        self.t["dates"].pop(1)
        with self.assertRaises(ValueError):
            trend.render(self.t)

    def test_trend_read(self):
        from trend_read import read
        line = lambda values, half: {f"d{i:02}": [v, v - half, v + half] for i, v in enumerate(values)}
        lean = read(line([-1.7, -1.3] + [-0.7, -0.65, -0.62] * 4, 0.8))
        self.assertIn("倾向于下降", lean["verdict"])
        self.assertEqual((lean["same"], lean["days"], lean["since"]), (14, 12, "d02"))
        self.assertIn("幅度还没稳定", read(line([1 / (i + 1) for i in range(12)], 2))["verdict"])
        self.assertIn("看不出方向", read(line([0.1, -0.1] * 6, 1))["verdict"])
        self.assertIn("显著提升", read(line([1.0] * 9, 0.5))["verdict"])
        self.assertIn("样本够用", read(line([0.1] * 9, 0.3), target=0.5)["verdict"])
        self.assertIn("倾向于提升", read(line([0.1] * 9, 0.3), target=0.35)["verdict"])

    def test_tables(self):
        page = ('<h1>Insights // 核心发现</h1><table><tr><td><ol><li><b>命题</b></li></ol></td></tr></table><h2>章</h2>'
                '<ol><li seq="1"><b>一：</b>x<ol><li><b>子项</b></li></ol></li></ol><sheet id="a"></sheet>'
                '<ol><li seq="2"><b>二：</b>x</li></ol>{}<h1>Suggestions // 建议</h1>')
        verify.tables(page.format("<table><tr></tr></table>"))
        verify.tables((Path(verify.__file__).parents[1] / "assets/report.xml").read_text())
        with self.assertRaisesRegex(ValueError, "二："):
            verify.tables(page.format('<html5-block id="b"></html5-block>'))

    def test_marks(self):
        rows = [dict(绝对差="-0.05", 相对差="-0.12", p="0.0001", 备注=""),
                dict(绝对差="0.0009", 相对差="0.03", p="0.6", 备注=""),
                dict(绝对差="-0.03", 相对差="-0.08", p="0.02", 备注="线索")]
        c = lambda n, colour: f'<span background-color="{colour}">{n}</span>'
        page = "<h1>护栏指标速览</h1><ol><li>创作率 {}，D7 {}，区间上界 +9.0%；新用户 {}；某段 -7.0%</li></ol><h1>附件</h1>"
        good = [c("-12.00%", verify.RED), c("+3.00%", verify.GRAY), c("-8.00%", verify.GRAY)]
        self.assertEqual(verify.marks(page.format(*good), rows), ["-7.0%（未标）"])
        other = page.replace("某段 -7.0%", "某段 " + c("-12.0%", verify.GRAY))
        self.assertEqual(verify.marks(other.format(*good), rows), ["-12.0%（灰）"])
        for i, bad in [(0, "-12.00%"), (0, c("-12.00%", verify.GREEN)), (0, c("-12.00%", verify.GRAY)),
                       (1, "+3.00%"), (1, c("+3.00%", verify.GREEN)), (2, "-8.00%"), (2, c("-8.00%", verify.RED))]:
            with self.assertRaises(ValueError):
                verify.marks(page.format(*good[:i], bad, *good[i + 1:]), rows)

    def test_outer(self):
        text = (Path(verify.__file__).parents[1] / "assets/report.xml").read_text()
        verify.outer(text)
        for old, new in [
            ("Background // 背景", "背景"),
            ("<h2>Expectation", "<p>散段落</p><h2>Expectation"),
            ("？</b>", "</b>"),
            ("//护栏指标", "护栏"),
            ("<b>分流时机：</b>", "<b>样本：</b>"),
        ]:
            with self.assertRaises(ValueError):
                verify.outer(text.replace(old, new))

    def test_lint(self):
        bad = "1. **V1 首订率下降约 12%。** 首订率 -12.00%（P=0.01），基本持平。\n[趋势图：A]\n[趋势图：A]"
        self.assertEqual(len(lint_text.lint(bad)), 5)
        good = "1. **V1 显著损失首订：**V1 首订率 -12.00%，V2 不显著，累计差在零上下来回。\n[趋势图：A]\n> 💡 P=0.01"
        self.assertEqual(lint_text.lint(good), [])
        self.assertEqual(lint_text.lint("<h2>x</h2><ol><li><b>判断</b><b>：</b>V1 -1%</li></ol>"), [])

    def test_lint_marks_and_length(self):
        inline = "1. **V1 有损失：**首订率下降了 12.00%。[表][趋势图：A]"
        self.assertEqual(len(lint_text.lint(inline)), 1)
        self.assertEqual(len(lint_text.lint("| 决策 | 首订率下降 12.00% |")), 1)
        self.assertEqual(lint_text.lint("1. **SRM 不通过：**P=0.01。"), [])
        self.assertTrue(any("字" in x[0] for x in lint_text.lint("1. **判断：**" + "很长" * 140)))

    def test_check(self):
        red = '<span background-color="rgb(251,191,188)">-11.05%</span>'
        self.assertEqual(check.repeats(red * 2), [])
        self.assertEqual(len(check.repeats(red * 3)), 1)
        self.assertEqual(check.repeats(red * 2 + "<h1>附件</h1>" + red), [])
        text = check.plain('<h2>章</h2><ol><li seq="2"><b>判断：</b>数</li></ol><sheet type="blank"/>')
        self.assertEqual(text, "章\n2. 判断：数\n[表]\n")
        problems, _ = check.check("<p>空稿</p>", [])
        self.assertGreaterEqual(len(problems), 3)

    def test_check_outline(self):
        body = (HERE.parent / "assets" / "report.xml").read_text()
        self.assertEqual(check.outline(body)[:3], ["table", "h1", "blockquote"])

    def test_lint_filler(self):
        self.assertTrue(lint_text.lint("1. **判断：**结果。接下来看留存。"))

    def test_drill_check(self):
        for got, want in zip(drill_check.adjust([0.01, 0.04, 0.03, 0.5]), [0.04, 0.16 / 3, 0.16 / 3, 0.5]):
            self.assertAlmostEqual(got, want)
        rows = [{"实验组": "V1", "指标": k, "p": p} for k, p in (("a", "0.001"), ("b", "0.04"), ("c", "0.6"), ("d", ""))]
        self.assertEqual([x[4] for x in drill_check.check(rows, ["a", "b", "c", "d"])], ["可作依据", "线索", "不显著"])
        with self.assertRaises(ValueError):
            drill_check.check(rows, ["z"])

    def test_lint_jargon(self):
        text = "1. **收入看不清：**按点估计只够抵掉成本。\n> 💡 2.8 × 标准误"
        self.assertEqual([x[1] for x in lint_text.lint(text)], ["点估计", "标准误"])
        self.assertEqual([x[1] for x in lint_text.lint("<h2>x</h2><blockquote>按点估计</blockquote>")], ["点估计"])

    def test_lint_repeat(self):
        same = "累计增量后期偏正但区间仍然跨零，仅作方向性观察"
        text = "\n".join(f"{i}. **指标{i}不显著：**+{i}.5%，{same}。" for i in range(1, 4))
        self.assertTrue(any("套用多次" in x[0] for x in lint_text.lint(text)))

    def test_from_recovery(self):
        base = dict(treatment="V1", value_control="0.1", diff="0.03", p="0.2", ci_low="-0.01", ci_high="0.07")
        rows = from_recovery.cup_rows([
            dict(base, metric="orders", cuped_diff="0.02", cuped_p="0.04", cuped_ci_low="0.001", cuped_ci_high="0.039"),
            dict(base, metric="rate", cuped_p=""),
            dict(base, metric="empty", p="nan"),
        ])
        self.assertEqual((rows[0]["协变量"], rows[0]["绝对差"]), ("pre_orders", 0.02))
        self.assertEqual((rows[1]["协变量"], rows[1]["绝对差"]), ("经典检验", 0.03))
        self.assertTrue(rows[2]["p"] == "" and rows[2]["备注"])
        self.d["metrics"]["rate"]["covariate"] = "经典检验"
        report.check_spec(self.d)
        with TemporaryDirectory() as d:
            path = Path(d) / "cup.csv"
            with path.open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, from_recovery.COLUMNS)
                w.writeheader()
                w.writerows(rows[:2])
            out = ev.sheet(self.d, ev.load_results(path, self.d["metrics"]), "s")
        self.assertEqual(out["values"][0][6], "P值（CUPED／经典）")

    def test_ci(self):
        self.t["metrics"][0]["series"]["V1 − V0"][self.t["dates"][0]] = [1, 2, 3]
        with self.assertRaises(ValueError):
            trend.render(self.t)


if __name__ == "__main__":
    unittest.main()
