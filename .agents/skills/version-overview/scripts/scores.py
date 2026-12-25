"""成绩和进度：全部从评测记录、判定文件读，不接受手填。记录的目录结构见 references/fields.md。"""
import datetime, html, json

import yaml   # 缺库的提示在 overview.py

class Bad(Exception):
    """记录写得不合格，信息直接给人看。"""


esc = lambda x: html.escape(str(x), quote=True)
load = lambda p: json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def read_yaml(p):
    """读一个 YAML，出错时说清是哪个文件。"""
    try:
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as x:
        raise Bad(f"{p.name} 的 YAML 写得不对：{' '.join(str(x).split())}。常见原因：冒号后面少空格，值里有逗号、冒号、# 却没加引号，或缩进不齐")
    if d is not None and not isinstance(d, dict):
        raise Bad(f"{p.name} 整份要写成“字段: 内容”")
    return d or {}


def cases_of(p):
    """题集里的 [{id, question}]；文件还没有就是空的。"""
    rows = read_yaml(p).get("cases") if p.exists() else []
    if not isinstance(rows, list) or any(not isinstance(c, dict) or not isinstance(c.get("id"), str) or not c.get("question") for c in rows):
        raise Bad(f"{p.name} 要写成 cases: [{{id: 类别-序号, question: 题目}}]")
    return rows


WORD = {"done": "已完成", "now": "进行中", "todo": "还没开始"}


def choices(cards_dir, batch):
    """拍板卡这批每张的 [(问题, 选择)]，没选是 None。"""
    cards = yaml.safe_load((cards_dir / f"卡片_{batch}.yaml").read_text(encoding="utf-8"))["cards"]
    got = {c["id"]: c.get("choice") for c in (load(cards_dir / f"判定_{batch}.json") or {"cards": []})["cards"]}
    return [(c["q"], got.get(c["id"]) or None) for c in cards]


class Board:
    def __init__(self, d, conf):
        self.steps, self.cards_dir, self.ev = d["steps"], conf["cards_dir"], d.get("eval")
        if not self.ev:
            return
        ev = self.ev
        self.runs, self.doc = conf["root"] / ev["runs"], conf["docs_dir"] / ev["doc"]
        review = self.doc / "复核.yaml"
        self.review = read_yaml(review) if review.exists() else {}
        if any(not isinstance(r, dict) or set(r) - {"改判通过", "没过"} or any(x and not isinstance(x, dict) for x in r.values()) for r in self.review.values()):
            raise Bad("复核.yaml 每一轮要写成 {改判通过: {题号: 理由}, 没过: {题号: 错因}}")
        cases = cases_of
        self.cases = cases(self.doc / ev["learn_set"])
        self.blind_cases = cases(conf["docs_dir"] / ev["blind_dir"] / "题集.yaml")   # 盲测只用题号对成绩，题目不上页面
        self.line, self.judges, self._seen = ev.get("line", 0.9), ev.get("judges", 3), {}
        self.names = {x["round"]: x["name"] for x in ev["learn"]}
        self.learn = [(x["name"], x["round"], r) for x in ev["learn"] for r in [self.read(x["round"], self.cases)] if r]
        self.blind = [(x["name"], x["round"], r) for x in ev["blind"] for r in [self.read(x["round"], self.blind_cases)] if r]
        pa = ev.get("para")
        self.para_cases = cases(self.doc / pa["set"]) if pa else []
        self.para = self.read(pa["round"], self.para_cases) if pa else None
        self.notes = self.look_twice()
        self.last = [x for x in self.learn if self.ref(x[1]) == self.ref(self.learn[-1][1])][-2:] if self.learn else []   # 最新版本跑过的，最多两遍

    def look_twice(self):
        """不算错、但多半是写错了的地方，build 时提醒。"""
        ev, out = self.ev, []
        rounds = [*((x["round"], self.cases) for x in ev["learn"]), *((x["round"], self.blind_cases) for x in ev["blind"]), *([(ev["para"]["round"], self.para_cases)] if ev.get("para") else [])]
        if not self.runs.exists():
            out.append(f"找不到记录目录 {self.runs}")
        elif lost := [str(r) for r, _ in rounds if not self.record(r)]:
            out.append(f"{'、'.join(lost)} 还没有记录；名字写错也会这样，现有：{'、'.join(sorted({f.stem if f.is_file() else f.name for f in self.runs.iterdir() if not f.name.startswith('.') and (f.is_dir() or f.suffix == '.yaml')})) or '没有'}")
        if ev["blind"] and not self.blind_cases:
            out.append(f"盲测题集是空的或找不到，要放在 {ev['blind_dir']}/题集.yaml")
        for r, cs in rounds:
            ids, rec = {c["id"] for c in cs}, self.record(r)
            odd = {*(rec["votes"] if rec else ()), *(rec["runs"] if rec else ()), *(i for x in (self.review.get(r) or {}).values() for i in x or ())} - ids
            if odd and ids:
                out.append(f"{r} 的记录或复核里有 {len(odd)} 个题号不在题集里，不计分：{'、'.join(sorted(map(str, odd))[:5])}")
        if extra := [str(r) for r in self.review if r not in {x for x, _ in rounds}]:
            out.append(f"复核.yaml 里的 {'、'.join(extra)} 不在 eval 里，没用上")
        return out

    # ---- 读记录 ----

    def record(self, rnd):
        """一遍的原始记录：{ref, runs: {题号: (秒数, 命令数)}, votes: {题号: [(过没过, 原因)]}, at}；没跑过返回 None。
        两种写法：一个文件 runs/<轮次>.yaml，或一个目录 runs/<轮次>/（每题每票一个 json，边跑边写）。"""
        if rnd in self._seen:
            return self._seen[rnd]
        one, home, out = self.runs / f"{rnd}.yaml", self.runs / str(rnd), None
        if one.exists():
            d = read_yaml(one)
            rows = d.get("results")
            if not isinstance(rows, dict) or any(not isinstance(r, dict) or not isinstance(r.get("votes") or [], list) or any(not isinstance(v, bool) for v in r.get("votes") or [])
                                                 or any(not isinstance(r.get(k) or 0, (int, float)) for k in ("sec", "cmds")) for r in rows.values()):
                raise Bad(f"{one.name} 的 results 要写成 {{题号: {{votes: [true, false], why, sec, cmds}}}}")
            out = dict(ref=d.get("ref"), runs={i: (r.get("sec"), r.get("cmds")) for i, r in rows.items()},
                       votes={i: [(bool(v), r.get("why") or "") for v in r.get("votes") or []] for i, r in rows.items()}, at=one.stat().st_mtime)
        elif home.exists():
            runs = {f.name[:-len("__r0.json")]: (f, load(f)) for f in (home / "runs").glob("*__r0.json")}
            votes, files = {}, [f for f, _ in runs.values()]
            for f in [*sorted((home / "grades").glob("*__r0.json")), *sorted((home / "grades3").glob("*__j*.json"))]:
                g = load(f)
                votes.setdefault(f.name.rsplit("__", 1)[0], []).append((bool(g["pass"]), g.get("reason") or g.get("error_type") or "")); files.append(f)
            out = dict(ref=(load(home / "meta.json") or {}).get("ref"), runs={i: (d.get("elapsed_sec"), len(d["tool_calls"]) if "tool_calls" in d else None) for i, (_, d) in runs.items()},
                       votes=votes, at=max((f.stat().st_mtime for f in files), default=home.stat().st_mtime))
        self._seen[rnd] = out
        return out

    def ref(self, rnd):
        return (self.record(rnd) or {}).get("ref")

    def read(self, rnd, cases):
        """一遍的逐题结果；没判完返回 None，不显示半截成绩。"""
        rec, review, out = self.record(rnd), self.review.get(rnd) or {}, {}
        for i in (c["id"] for c in cases) if rec else ():
            votes = rec["votes"].get(i) or []
            if len(votes) < min(2, self.judges):
                return None
            most = sum(v for v, _ in votes) * 2 > len(votes)
            why = (review.get("没过") or {}).get(i) or next((r for v, r in votes if not v), "")
            out[i] = dict(machine=most, ok=most or i in (review.get("改判通过") or {}), why=why)
        return out or None

    def progress(self, rnd, cases):
        """（说明, 完成比例, 状态, 中位秒数, 平均命令数）。"""
        rec, ids = self.record(rnd), {c["id"] for c in cases}
        total = len(ids)
        if not rec or not total:
            return "还没开始", 0, "todo", None, None
        secs = sorted(s for i, (s, _) in rec["runs"].items() if s is not None and i in ids); cmds = [c for i, (_, c) in rec["runs"].items() if c is not None and i in ids]
        sec, cmd = secs[len(secs) // 2] if secs else None, sum(cmds) / len(cmds) if cmds else None
        done, votes, want = len(ids & set(rec["runs"])), sum(min(len(v), self.judges) for i, v in rec["votes"].items() if i in ids), total * self.judges
        if votes >= want:
            return "判完了", 1, "done", sec, cmd
        text = f"答完 {done} / {total}" if done < total else f"答完了，判分 {votes} / {want} 票"
        idle = int((datetime.datetime.now().timestamp() - rec["at"]) / 60)
        if idle >= 15:
            text += f"，已 {idle} 分钟没有新结果"
        return text, (done + votes) / (total + want), "now", sec, cmd

    # ---- 页面 ----

    def live(self):
        """步骤条：round 读评测记录，cards 读判定文件，其余看 state。"""
        out = ""
        for s in self.steps:
            if "round" in s:
                text, width, state, *_ = self.progress(s["round"], self.blind_cases if s.get("blind") else self.cases)
            elif "cards" in s:
                got = [bool(c) for _, c in choices(self.cards_dir, s["cards"])]
                text, width, state = f"选了 {sum(got)} / {len(got)} 张", sum(got) / len(got), "done" if all(got) else "now"
            else:
                text, state = s["text"], s["state"]
                width = {"done": 1, "now": .5, "todo": 0}[state]
            out += f'<div class="{state}"><b>{esc(s["name"])}</b><i><u style="width:{width:.0%}"></u></i><em>{WORD[state]}</em><span>{esc(text)}</span></div>'
        return f'<div class="ev-live">{out}</div>'

    def hero(self, results, note):
        ok, n = sum(v["ok"] for v in results.values()), len(results)
        return f'<div class="ev-hero"><b>{ok}<small> / {n}（{ok / n:.0%}）</small></b><span>{esc(note(sum(v["machine"] for v in results.values())))}</span></div>'

    def waiting(self, name, text):
        return f'<div class="ev-hero"><b>{"还没测" if text[:1] != "答" else "没判完"}</b><span>{esc(f"{name}，{text}" if name else text)}</span></div>'

    def versus(self):
        n, rows, cmds = len(self.cases), "", any(self.progress(r, self.cases)[4] is not None for r in self.ev["compare"])
        for rnd in self.ev["compare"]:
            text, _, state, sec, cmd = self.progress(rnd, self.cases)
            x = next((r for _, d, r in self.learn if d == rnd), None) if state == "done" else None
            cells = f"<td colspan='{3 + cmds}'>{esc(text)}</td>"
            if x:
                cells = "".join(f"<td>{k} / {n}（{k / n:.0%}）</td>" for k in (sum(v[f] for v in x.values()) for f in ("machine", "ok"))) + f"<td>{'—' if sec is None else f'{sec:.0f} 秒'}</td>" + (f"<td>{'—' if cmd is None else f'{cmd:.1f} 条'}</td>" if cmds else "")
            rows += f"<tr><td class='pv-k'>{esc(self.names[rnd])}<br><small>{esc(self.ref(rnd) or '')}</small></td>{cells}</tr>"
        return ("<h3 class='sp'>同样的学习题，几版对比</h3><div class='pv-wrap'><table><thead><tr><th>版本</th><th>机器判</th><th>复核后</th><th>每题耗时（中位）</th>" + ("<th>每题执行命令（平均）</th>" if cmds else "") + "</tr></thead>"
                f"<tbody>{rows}</tbody></table></div><p class='pv-note'>判完才显示成绩。复核栏在人工复核前和机器判一样。每版只跑一遍，差一两道不算变好或变差。</p>")

    def detail(self):
        log = f"错因、改法和改判理由见 {esc(self.doc.name)}/迭代记录.md。" if (self.doc / "迭代记录.md").exists() else ""
        n, bar = len(self.cases), f"{self.line:.0%}"
        trend = "".join(f'<div><span>{esc(name)}</span><i><u style="width:{k / n:.1%}"></u><s style="left:{bar}"></s></i><b>{k} / {n}（{k / n:.0%}）</b></div>' for name, _, x in self.learn for k in [sum(v["ok"] for v in x.values())])
        good = lambda i: all(x[i]["ok"] for *_, x in self.last)
        grid = ""
        for group in dict.fromkeys(c["id"].split("-")[0] for c in self.cases):
            xs = [c for c in self.cases if c["id"].split("-")[0] == group]
            grid += f'<div class="ev-dom"><div class="ev-h"><b>{esc(group)}</b><span>{sum(good(c["id"]) for c in xs)} / {len(xs)}</span></div><div class="ev-grid">' + "".join(
                f'<span tabindex="0" class="{"ok" if good(c["id"]) else "bad"}" data-t="{esc(c["id"] + "：" + c["question"])}" aria-label="{esc(c["id"])}">{"✓" if good(c["id"]) else "✕"} {esc(c["id"].split("-", 1)[-1])}</span>' for c in xs) + "</div></div>"
        miss = [(name, c, x[c["id"]]) for name, _, x in self.last for c in self.cases if not x[c["id"]]["ok"]]
        miss += [("换说法", c, self.para[c["id"]]) for c in self.para_cases if self.para and not self.para[c["id"]]["ok"]]
        fails = ('<div class="pv-wrap"><table><thead><tr><th>哪一遍</th><th>题目</th><th>错在哪</th></tr></thead><tbody>' + "".join(
            f'<tr><td class="pv-k">{esc(a)}<br><small>{esc(c["id"])}</small></td><td>{esc(c["question"])}</td><td>{esc(v["why"])}</td></tr>' for a, c, v in miss) + "</tbody></table></div>") if miss else '<p class="pv-note">没有。</p>'
        return ("<details class='ev-all'><summary>历次成绩、逐题状态、没过的题</summary>"
                f"<h3 class='sp'>学习题历次成绩</h3><div class='ev-trend'>{trend}</div><p class='pv-note'>竖线是 {bar} 的发布线。都是复核后的成绩。这些题反复用来找问题，成绩偏高。{esc(self.ev.get('learn_note', ''))}</p>"
                f"<h3 class='sp'>逐题状态</h3><div class='ev-key'><span><i class='ok'>✓</i>最近 {len(self.last)} 遍都过</span><span><i class='bad'>✕</i>至少一遍没过</span><span>点一下或悬停看题目</span></div>{grid}"
                f"<h3 class='sp'>没过的题</h3>{fails}<p class='pv-note'>每题答 1 次，机器判 {self.judges} 次{'取多数' if self.judges > 1 else ''}{'，再人工看原文复核' if self.review else ''}。{log}</p></details>")

    def html(self):
        if not self.ev:
            return '<p class="pv-note">这一版没有评测。</p>'
        blind = "".join(self.hero(x, lambda m: f"{name}，机器判 {m}，版本 {self.ref(d) or '没记'}") for name, d, x in self.blind)
        blind += "".join(self.waiting(x["name"], self.progress(x["round"], self.blind_cases)[0]) for x in self.ev["blind"] if x["round"] not in {d for _, d, _ in self.blind})
        blind = blind or self.waiting(None, f"{len(self.blind_cases)} 道" if self.blind_cases else "题还没出")
        learn = "".join(self.hero(x, lambda m: f"学习题，{name}，机器判 {m}，版本 {self.ref(d) or '没记'}") for name, d, x in self.last) or f'<div class="ev-hero"><b>还没测</b><span>{len(self.cases)} 道</span></div>'
        if self.para:
            learn += self.hero(self.para, lambda m: f"学习题换说法，首跑，版本 {self.ref(self.ev['para']['round'])}；不算盲测")
        return (f"<h3>没见过的题（盲测）：这个才算真实水平，发布线 {self.line:.0%}</h3><div class='ev-top v46'>{blind}</div><h3>反复用来找问题的题（学习题）：成绩会偏高，只看有没有变坏</h3><div class='ev-top v46'>{learn}</div>"
                + self.versus() + (self.detail() if self.learn else ""))
