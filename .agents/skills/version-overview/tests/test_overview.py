import copy, json, shutil, socket, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request
from pathlib import Path
import yaml
RUN = Path(__file__).resolve().parents[1] / "scripts/overview.py"
sys.path.insert(0, str(RUN.parent))
import overview, scores


def fill(home, v, **change):
    f = home / "版本" / f"{v}.yaml"
    d = yaml.safe_load(f.read_text(encoding="utf-8").replace("待填", "写好了")); d["checked"] = "2026-12-25"; d.update(change)
    f.write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False), encoding="utf-8")


class Overview(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.root = Path(t.name); self.home = self.root / "d/建设总览"

    def run_(self, *a):
        r = subprocess.run([sys.executable, str(RUN), a[0], str(self.home), *a[1:]], capture_output=True, text=True); return r.returncode, r.stdout + r.stderr

    def test_first_version_then_next_one(self):
        self.assertEqual(0, self.run_("new", "V1.0.0")[0])
        code, out = self.run_("build"); self.assertEqual(0, code, out); self.assertIn("待填", out)
        fill(self.home, "V1.0.0", goal="老目标。"); code, out = self.run_("build"); self.assertEqual(0, code, out)
        self.assertEqual(0, self.run_("new", "V1.1.0")[0]); self.assertEqual(1, self.run_("new", "V1.1.0")[0])
        d = yaml.safe_load((self.home / "版本/V1.1.0.yaml").read_text(encoding="utf-8"))
        self.assertEqual("老目标。", d["goal"]); self.assertEqual("待填", d["now"]); self.assertEqual("待填", d["checked"])
        self.assertTrue((self.root / "d/建设经验/版本记录/V1.1.0.md").exists())

    def test_missing_pieces_stop_the_build(self):
        self.run_("new", "V1.0.0"); fill(self.home, "V1.0.0", risk=[], plan=[dict(st="todo", t="a", who="b", ok="c")])
        code, out = self.run_("build"); self.assertEqual(1, code); self.assertIn("缺 risk", out); self.assertIn("没有一步是 now", out)

    def test_scores_come_from_records_and_half_graded_rounds_stay_hidden(self):
        self.run_("new", "V1.0.0"); doc = self.root / "d/评测"; doc.mkdir(parents=True); (self.root / "d/盲测").mkdir()
        ids = ["甲-1", "甲-2"]
        cs = yaml.safe_dump(dict(cases=[dict(id=i, question="秘密题" + i) for i in ids]), allow_unicode=True)
        (doc / "题集.yaml").write_text(cs, encoding="utf-8"); (self.root / "d/盲测/题集.yaml").write_text(cs.replace("秘密题", "封存题"), encoding="utf-8")
        def rnd(name, votes):
            for sub in ("runs", "grades", "grades3"): (self.root / "runs" / name / sub).mkdir(parents=True)
            (self.root / "runs" / name / "meta.json").write_text('{"ref":"abc"}')
            for i, vs in votes.items():
                (self.root / "runs" / name / "runs" / f"{i}__r0.json").write_text('{"elapsed_sec":9,"tool_calls":[1]}')
                for k, v in enumerate(vs): (self.root / "runs" / name / ("grades3" if k else "grades") / (f"{i}__j{k}.json" if k else f"{i}__r0.json")).write_text(json.dumps({"pass": v, "reason": "r"}))
        rnd("l1", {"甲-1": [True, True, False], "甲-2": [False, False, True]}); rnd("b1", {"甲-1": [True]})
        fill(self.home, "V1.0.0", eval=dict(runs="runs", doc="评测", learn_set="题集.yaml", learn=[dict(name="一", round="l1")], compare=["l1"], blind_dir="盲测", blind=[dict(name="盲", round="b1")]),
             steps=[dict(name="s", round="b1", blind=True)])
        code, out = self.run_("build"); self.assertEqual(0, code, out); page = (self.home / "V1.0.0.html").read_text(encoding="utf-8")
        self.assertIn("1<small> / 2（50%）", page); self.assertIn("没判完", page); self.assertIn("答完 1 / 2", page); self.assertNotIn("封存题", page)

    def example(self):
        shutil.copytree(RUN.parents[1] / "examples", self.home, ignore=shutil.ignore_patterns("*.html")); return self.home / "版本/V1.1.yaml"

    def test_examples_build_with_the_scores_in_the_records(self):
        self.example()
        for v in ("V1.0", "V1.1"):
            code, out = self.run_("build", v); self.assertEqual(0, code, out); self.assertNotIn("待填", out)
        page = (self.home / "V1.1.html").read_text(encoding="utf-8")
        for want in ("9<small> / 10（90%）", "4<small> / 6（67%）", "分母用了注册骑手", "还有 1 张没选"): self.assertIn(want, page)
        self.assertNotIn("封存）", page); self.assertIn("没有评测", (self.home / "V1.0.html").read_text(encoding="utf-8"))

    def test_next_version_starts_from_the_last_round_only(self):
        self.example(); code, out = self.run_("new", "V1.2"); self.assertEqual(0, code, out)
        ev = yaml.safe_load((self.home / "版本/V1.2.yaml").read_text(encoding="utf-8"))["eval"]
        self.assertEqual(["v1.1"], [x["round"] for x in ev["learn"]]); self.assertEqual([], ev["blind"]); self.assertEqual(0, self.run_("build")[0])

    def test_silent_mistakes_are_caught(self):
        f = self.example(); text = f.read_text(encoding="utf-8")
        for a, b, want in (("risk:", "risks:", "risks"), ('"通过 18 道以上才发布"', "通过 18 道, 才发布", "加引号"), ("who: 林夏, ok: 每道题", "whos: 林夏, ok: 每道题", "whos"), ("st: warn, now: 学习题", "st: wran, now: 学习题", "st 只能是"),
                           ("compare: [v1.0, v1.1]", "compare: [v9]", "v9"), ("cards: open\nneed", "cards: nope\nneed", "nope"), ("learn_set: 学习题.yaml", "learn_set: x.yaml", "x.yaml"), ("goal: 同事", "goal: a: 同事", "YAML 写得不对")):
            self.assertIn(a, text); f.write_text(text.replace(a, b, 1), encoding="utf-8"); code, out = self.run_("check")
            self.assertEqual(1, code, b); self.assertIn(want, out)
        f.write_text(text, encoding="utf-8"); code, out = self.run_("check", "V9.9"); self.assertEqual(1, code); self.assertIn("V1.1", out)

    def test_records_written_wrong_are_refused_or_pointed_out(self):
        self.example(); d = self.home
        for f, a, b, want, stop in ((d / "评测/记录/v1.1.yaml", "votes: [false, false, true], why: 分母", 'votes: ["false", false, true], why: 分母', "v1.1.yaml", 1), (d / "评测/记录/v1.1.yaml", "results:", "result:", "v1.1.yaml", 1),
                                    (d / "评测/记录/v1.1.yaml", "  配送-1:", "  配送1:", "配送1", 0), (d / "评测/题集/复核.yaml", "商家-3", "商家-9", "商家-9", 0), (d / "评测/题集/复核.yaml", "v1.1:\n", "v1.9:\n", "v1.9", 0),
                                    (d / "版本/V1.1.yaml", "round: v1.1}\n- {name: 盲测", "round: r7}\n- {name: 盲测", "r7", 1), (d / "版本/V1.1.yaml", "round: v1.0}", "round: r8}", "v1.0 不在", 1), (d / "版本/V1.1.yaml", "runs: 评测/记录", "runs: 评测/nope", "nope", 0),
                                    (d / "版本/V1.1.yaml", "blind_dir: 盲测", "blind_dir: nope", "盲测题集", 0), (d / "版本/V1.1.yaml", "checked: 2026-03-14", "checked: 3月14日", "checked", 1),
                                    (d / "项目.yaml", "records_dir:", "record_dir:", "record_dir", 1), (d / "项目.yaml", "docs_dir: 评测", "docs_dir:", "docs_dir", 1), (d / "项目.yaml", "title: ", "title:", "项目.yaml", 1)):
            old = f.read_text(encoding="utf-8"); self.assertIn(a, old); f.write_text(old.replace(a, b, 1), encoding="utf-8")
            code, out = self.run_("check"); f.write_text(old, encoding="utf-8")
            self.assertEqual(stop, code, b + out); self.assertIn(want, out); self.assertNotIn("Traceback", out); self.assertNotIn("Error", out)
        (d / "评测/记录/v1.0.yaml").unlink(); code, out = self.run_("build"); self.assertEqual(0, code); self.assertIn("v1.0 还没有记录", out)

    def test_judging_once_carries_over_to_the_next_version(self):
        f = self.example(); r = self.home / "评测/记录/v1.1.yaml"; x = yaml.safe_load(r.read_text(encoding="utf-8"))
        for row in x["results"].values(): row["votes"] = row["votes"][:1]
        r.write_text(yaml.safe_dump(x, allow_unicode=True), encoding="utf-8"); f.write_text(f.read_text(encoding="utf-8").replace("  runs: 评测", "  judges: 1\n  runs: 评测"), encoding="utf-8")
        out = self.run_("new", "V1.2")[1]; self.assertIn("还有 1 张没选", out); self.run_("build")
        self.assertIn("9 / 10（90%）", (self.home / "V1.2.html").read_text(encoding="utf-8"))

    @unittest.skipUnless(overview.SERVER.exists() and sys.platform != "win32", "要有 decision-cards skill")
    def test_serve_opens_every_page_and_stops_with_its_own_process(self):
        self.example(); s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
        p = subprocess.Popen([sys.executable, str(RUN), "serve", str(self.home), "--port", str(port)], stdout=subprocess.DEVNULL); self.addCleanup(p.wait); self.addCleanup(p.kill)
        get = lambda path: urllib.request.urlopen(f"http://127.0.0.1:{port}{path}").read().decode()
        for _ in range(100):
            try: get("/"); break
            except urllib.error.URLError: time.sleep(.1)
        self.assertIn("V1.1</title>", get("/")); self.assertIn("V1.0</title>", get("/V1.0")); self.assertIn("这两周先给谁用", get("/pai/open")); self.assertIn("这两周先给谁用", get("/pai/"))
        p.terminate(); p.wait()
        with self.assertRaises(urllib.error.URLError): get("/")

    def test_any_missing_or_mistyped_field_gets_a_message_not_a_crash(self):
        crashed = []
        f = self.example(); d = yaml.safe_load(f.read_text(encoding="utf-8")); conf = overview.config(self.home); rec = conf["records_dir"] / "V1.1.md"
        def spots(x, at=()):
            for k in x if isinstance(x, dict) else range(len(x)) if isinstance(x, list) else ():
                yield (*at, k); yield from spots(x[k], (*at, k))
        for at in spots(d):
            for bad in (None, "字", [], {}, 7, "del"):
                e = copy.deepcopy(d); x = e
                for k in at[:-1]: x = x[k]
                if bad == "del": del x[at[-1]]
                else: x[at[-1]] = bad
                e = json.loads(json.dumps(e, default=str))
                try: overview.problems(e, rec, conf) or overview.page(self.home, "V1.1", e, conf, rec)
                except scores.Bad: pass
                except Exception as err: crashed.append(f"{at} = {bad!r}: {type(err).__name__} {err}")
        self.assertEqual("", "\n".join(crashed))


if __name__ == "__main__":
    unittest.main()
