import json, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from pathlib import Path
from unittest import mock
import yaml
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import cards

EX = Path(__file__).resolve().parents[1] / "examples"

PLAIN = dict(id="a", kind="plain", q="先发还是先等？", wrong="没定。", why_plain="这是取舍", facts=dict(heads=["事实", "数"], rows=[["过了", "3"]]),
             advise="先等", change=[dict(where="x", before="b", after="c")], impact="无", wait="等", options=[dict(t="等", then="慢", best=True), dict(t="发", then="快")])
FULL = {**{k: v for k, v in PLAIN.items() if k not in ("why_plain", "facts")}, "id": "f", "kind": "full", "question": "多少？", "model": dict(who="m", answer="答 1<b>", sql="SELECT 1"),
        "ref": dict(text="是 2", sql="SELECT 2"), "compare": dict(heads=["项", "模", "对", "?"], rows=[["数", "1", "2", "错"]]), "diff": "d", "sqldiff": "s"}


class Cards(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup); self.d = Path(self.t.name)

    def deck(self, *cs, batch="b1", **top):
        f = self.d / f"卡片_{batch}.yaml"
        f.write_text(yaml.safe_dump(dict(title="t", batch=batch, cards=list(cs), **top), allow_unicode=True), encoding="utf-8")
        return cards.Deck(f)

    def test_good_cards_build(self):
        d = self.deck(PLAIN, FULL)
        self.assertEqual([], cards.problems(d))
        page = cards.render(d)
        for want in ("先发还是先等？", "SELECT 2", "我建议这个", "先不选会怎样"):
            self.assertIn(want, page)
        self.assertIn("答 1&lt;b&gt;", page)   # 模型回答里的 HTML 不能弄乱页面

    def test_detailed_card_needs_every_block_and_shows_them(self):
        g = dict(big="大", say="说明")
        c = {**FULL, "short": "选等", "glance": dict(scale=g, sure=g, undo=g, due=g), "history": [["12-01", "甲", "定过"]], "against": ["反面"], "known": ["知"], "unknown": ["没查"],
             "after": [["当天", "乙", "验证"]], "options": [dict(t="等", then="慢", best=True, answer="答甲", good="好", cost="贵"), dict(t="发", then="快", answer="答乙", good="好", cost="贵")],
             "trend": dict(title="走", unit="%", min=0, max=2, x=["a", "b"], series=[dict(name="线", values=[1.25, 1.5])], note="看")}
        d = self.deck(c); self.assertEqual([], cards.problems(d)); page = cards.render(d)
        for want in ("影响多大", "定过", "1.50%", "答乙", "反面", "没查", "验证", cards.ASK):
            self.assertIn(want, page)
        for key in cards.BRIEF:
            if key != "glance": self.assertIn(key, "".join(cards.problems(self.deck({k: v for k, v in c.items() if k != key}))))
        self.assertIn("answer", "".join(cards.problems(self.deck({**c, "options": FULL["options"]}))))
        self.assertNotIn('class="op ask"', cards.render(self.deck(FULL)))   # 简版不变

    def test_a_question_is_a_response_but_not_an_approval(self):
        d = self.deck(PLAIN)
        d.decided.write_text(json.dumps(dict(cards=[dict(id="a", sig=cards.sig(PLAIN), choice=cards.ASK, note="为什么？")])), encoding="utf-8")
        out, ok = cards.result(d)
        self.assertTrue(cards.answered(d)); self.assertFalse(ok); self.assertIn("为什么？", out[0])

    def test_each_missing_piece_is_named(self):
        for key in ("question", "ref", "compare", "sqldiff", "change", "advise", "wait", "impact"):
            c = {k: v for k, v in FULL.items() if k != key}
            self.assertTrue(cards.problems(self.deck(c)), key)

    def test_options_need_one_recommendation_and_consequences(self):
        self.assertIn("一个建议", "".join(cards.problems(self.deck({**PLAIN, "options": [dict(t="x", then="y"), dict(t="z", then="y")]}))))
        self.assertIn("then", "".join(cards.problems(self.deck({**PLAIN, "options": [dict(t="x", best=True), dict(t="z", then="y")]}))))

    def test_every_template_is_valid_yaml_and_never_passes_unfilled(self):
        for n, (k, extra) in enumerate((k, x) for k in cards.NEED for x in ([], ["--detail"])):
            with mock.patch.object(sys, "argv", ["cards.py", "new", str(self.d), f"n{n}", "--kind", k, *extra]), mock.patch("builtins.print"):
                cards.main()
            d = cards.Deck(self.d / f"卡片_n{n}.yaml")
            self.assertEqual(1, len(cards.problems(d))); self.assertIn("待填", cards.problems(d)[0]); self.assertEqual(k, cards.kind(d.cards[0])); self.assertEqual(bool(extra), "glance" in d.cards[0])
            need = {"id", "q", "wrong", "options", "impact", "wait", *cards.NEED[k], *(cards.BRIEF if extra else ())}
            self.assertEqual(set(), need - set(d.cards[0]), k)

    def test_new_twice_adds_a_second_card(self):
        for extra in ([], ["--kind", "plain", "--detail"]):
            with mock.patch.object(sys, "argv", ["cards.py", "new", str(self.d), "two", *extra]), mock.patch("builtins.print"):
                cards.main()
        self.assertEqual([("q1", "full"), ("q2", "plain")], [(c["id"], c["kind"]) for c in cards.Deck(self.d / "卡片_two.yaml").cards])

    def test_silent_mistakes_are_caught(self):
        text = (EX / "卡片_demo.yaml").read_text(encoding="utf-8")
        for a, b, want in (('say: "12,000 单里，10,920 单准时"', "say: 12,000 单里，10,920 单准时", "加引号"), ("  glance:", "  glanse:", "glanse"), ("  trend:", "  trends:", "trends"),
                           ("best: true, then: 先答", "bset: true, then: 先答", "bset"), ("tag: 机器人答的, big: 99.00%", "tag: 机器人答的", "pic.left"), ("due: {big: 3 月 20 日周报之前, ", "due: {", "glance.due")):
            self.assertIn(a, text); d = cards.Deck(EX / "卡片_demo.yaml")
            with mock.patch.object(cards.Deck, "__init__", lambda s, p: None):
                x = cards.Deck(""); x.__dict__.update(d.__dict__)
            x.data = json.loads(json.dumps(yaml.safe_load(text.replace(a, b)), default=str)); x.cards = x.data["cards"]
            self.assertIn(want, "".join(cards.problems(x)))
        (self.d / "项目.yaml").write_text("metrics: 没有/*.yaml\n", encoding="utf-8")
        self.assertIn("没找到指标卡", "".join(cards.problems(self.deck(PLAIN))))

    def test_approval_does_not_survive_changed_evidence(self):
        d = self.deck(FULL, when="今天"); src = cards.basis(d, d.cards[0])
        def after(deck, **more):
            deck.decided.write_text(json.dumps(dict(cards=[dict(id="f", sig=cards.sig(deck.cards[0]), choice="等", **more)])), encoding="utf-8"); return cards.result(deck)
        self.assertTrue(after(d, src=src)[1]); self.assertTrue(after(d)[1])   # 没记依据的旧判定照旧有效
        out, ok = after(self.deck(FULL, when="明天"), src=src)
        self.assertFalse(ok); self.assertIn("变过", out[0])

    def test_examples_build(self):
        d = cards.Deck(EX / "卡片_demo.yaml")
        self.assertEqual([], cards.problems(d)); page = cards.render(d)
        self.assertEqual(3, page.count('<section class="card"')); self.assertEqual(1, page.count('class="op ask"'))
        self.assertIn("用“等餐时长”", page); self.assertIn("COUNT(DISTINCT rider_id) AS riders", page)

    def test_any_missing_or_mistyped_field_gets_a_message_not_a_crash(self):
        def spots(x, at=()):
            for k in x if isinstance(x, dict) else range(len(x)) if isinstance(x, list) else ():
                yield (*at, k); yield from spots(x[k], (*at, k))
        d = cards.Deck(EX / "卡片_demo.yaml"); clean = json.dumps(d.data); n = 0
        for at in list(spots(d.data)):
            for bad in (None, "", 7, [], {}, ["x"], {"x": 1}):
                d.data = json.loads(clean); x = d.data
                for k in at[:-1]: x = x[k]
                x[at[-1]] = bad; d.cards = d.data["cards"] if isinstance(d.data["cards"], list) else []; d.batch = str(d.data.get("batch") or "")
                if not cards.problems(d): cards.render(d)   # 检查说没事，就必须真能生成
                n += 1
        self.assertGreater(n, 1000)

    def test_approved_text_is_what_the_card_showed(self):
        d = self.deck(PLAIN)
        for pick, want in (("等", "c"), ("发", "不是建议项")):
            d.decided.write_text(json.dumps(dict(cards=[dict(id="a", sig=cards.sig(PLAIN), choice=pick)])), encoding="utf-8")
            self.assertIn(want, "\n".join(cards.approved_text(d)))

    def test_sealed_material_is_refused(self):
        (self.d / "项目.yaml").write_text("records: 盲测_1/{round}/{id}.json\n", encoding="utf-8")
        got = cards.problems(self.deck({**FULL, "model": dict(round="r", id="1", who="m")}))
        self.assertIn("封存", "".join(got))

    def test_group_shows_names_and_rejects_unknown_ids(self):
        (self.d / "项目.yaml").write_text("metrics: m.yaml\n", encoding="utf-8")
        (self.d / "m.yaml").write_text(yaml.safe_dump(dict(metrics=[dict(id="M-A-001", name="甲", definition="x"), dict(id="M-A-002", name="乙", definition="y")])), encoding="utf-8")
        c = {**{k: PLAIN[k] for k in ("id", "q", "wrong", "impact", "wait", "options")}, "members": [dict(id="M-A-001", big="1", basis="按人", mix="用 M-A-002。")], "ask": [["问", "M-A-001"]]}
        d = self.deck(c, when="今天")
        self.assertEqual([], cards.problems(d)); self.assertIn("用“乙”。", cards.render(d))
        c["members"][0]["mix"] = "用 M-A-009"
        self.assertIn("M-A-009", "".join(cards.problems(self.deck(c, when="今天"))))

    def test_changed_card_must_be_chosen_again(self):
        d = self.deck(PLAIN)
        d.decided.write_text(json.dumps(dict(cards=[dict(id="a", sig=cards.sig(PLAIN), choice="等")])), encoding="utf-8")
        self.assertTrue(cards.result(d)[1])
        self.assertFalse(cards.result(self.deck({**PLAIN, "advise": "改了"}))[1])

    def test_server_saves_choices_keeps_old_ones_and_hides_files(self):
        d = self.deck(PLAIN); (self.d / "b1.html").write_text("<body x>页", encoding="utf-8")
        with mock.patch.object(cards, "ThreadingHTTPServer", side_effect=lambda a, h: made.append(cards.HTTPD(a, h)) or made[-1]) as _:
            made = []; cards.HTTPD = __import__("http.server", fromlist=["x"]).ThreadingHTTPServer
            threading.Thread(target=cards.serve, args=(self.d, None, 0), daemon=True).start()
            while not made: time.sleep(.01)
        self.addCleanup(made[0].server_close); self.addCleanup(made[0].shutdown)
        u = f"http://127.0.0.1:{made[0].server_port}"
        def send(choice, origin=u, **more):
            body = json.dumps(dict(batch="b1", cards=[dict(id="a", sig=cards.sig(PLAIN), choice=choice)])).encode()
            return urllib.request.urlopen(urllib.request.Request(u + "/decide", body, {"Origin": origin, **more})).status
        self.assertEqual("<body x>页", urllib.request.urlopen(u + "/pai/").read().decode())
        self.assertEqual(200, send("等")); self.assertEqual(200, send("发"))
        self.assertIn("data-saved", urllib.request.urlopen(u + "/pai/b1").read().decode())
        self.assertEqual("发", json.loads(d.decided.read_text())["cards"][0]["choice"]); self.assertEqual(1, len(list((self.d / "旧判定").iterdir())))
        (self.d / "卡片_b2.yaml").write_text(yaml.safe_dump(dict(title="t", batch="b2", when="今天", cards=[PLAIN]), allow_unicode=True), encoding="utf-8")   # 没 build 过也打得开
        self.assertIn('class="card"', urllib.request.urlopen(u + "/pai/b2").read().decode()); self.assertTrue((self.d / "b2.html").exists())
        for bad in (lambda: send("等", "http://evil"), lambda: send("等", "http://evil", Host="evil"), lambda: urllib.request.urlopen(urllib.request.Request(u + "/pai/", headers={"Host": "evil"})), lambda: urllib.request.urlopen(u + "/b1.yaml")):
            with self.assertRaises(urllib.error.HTTPError): bad()


if __name__ == "__main__":
    unittest.main()
