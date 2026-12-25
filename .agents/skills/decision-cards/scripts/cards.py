#!/usr/bin/env python3
"""拍板卡：内容写在 YAML，网页由这里生成，点选结果存成 JSON。

  cards.py new    <目录> <批次> [--kind full|group|plain] [--detail]   建一份带“待填”的卡片文件；这批已经有了就再加一张
  cards.py check  <卡片.yaml>       只检查，不生成
  cards.py build  <卡片.yaml>       检查通过才生成 <批次>.html
  cards.py serve  <目录> [--overview <总览目录>] [--port 8793]
  cards.py wait   <卡片.yaml>       等到这批每张都有回应，打印结果（放后台跑）
  cards.py result <卡片.yaml> [--text]   打印选择；没选完或卡片改过时退出码是 1。--text 另附选中卡片上“改成”的原文，照着落地
"""
import argparse, glob, hashlib, html, json, re, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import markdown
    import yaml
except ImportError as x:
    sys.exit(f"缺 {x.name}，先装：{sys.executable} -m pip install pyyaml markdown")

SKILL = Path(__file__).resolve().parents[1]
OVERVIEW = SKILL.parent / "version-overview/scripts/overview.py"
TODO = "待填"
ASK = "我有问题，先不定"   # 每张详版卡都有的退路，选了不算批准
MARKS = {"对": "ok", "错": "no", "漏了": "no", "对不上": "no"}
GLANCE = {"scale": "影响多大", "sure": "把握多大", "undo": "选错能改吗", "due": "什么时候要定"}
BRIEF = {"short": "一句话建议", "glance": "概况四格", "history": "来龙去脉", "against": "反过来想", "known": "已经查清的", "unknown": "还没弄清的", "after": "定了以后"}
BATCH = re.compile(r"[0-9A-Za-z_]{1,40}")
MID = r"M-[A-Z]+-\d+"
PICS = {   # 配图：每种要哪些字段，各字段里又要什么；列表写成 [..]
    "dots": {"rows": [("name", "hit", "say")]}, "three": {"items": [("big", "name", "say")]},
    "swap": {"left": ("tag", "big", "say"), "right": ("tag", "big", "say")}, "steps": {"from": ("n", "say"), "to": ("n", "say"), "items": [("name", "v")]}}
CARD_KEYS = {"id", "kind", "q", "question", "wrong", "pic", "model", "ref", "compare", "diff", "sqldiff", "advise", "change", "impact", "wait", "proof", "options", "members", "ask",
             "why_plain", "facts", "short", "glance", "history", "trend", "against", "known", "unknown", "after"}
OPTION_KEYS = {"t", "then", "best", "answer", "good", "cost"}
TOP_KEYS = {"title", "batch", "when", "options", "impact", "wait", "before", "cards"}
e = lambda x: html.escape(str(x), quote=True)


class Bad(Exception):
    """卡片写得不合格，信息直接给人看。"""


# ---------- 读内容 ----------

class Deck:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.dir = self.path.parent
        self.data = json.loads(json.dumps(yaml.safe_load(self.path.read_text(encoding="utf-8")), default=str))   # 没加引号的日期也当文字
        conf = self.dir / "项目.yaml"
        self.conf = (yaml.safe_load(conf.read_text(encoding="utf-8")) or {}) if conf.exists() else {}
        self.batch = str(self.data.get("batch") or "")
        self.cards = self.data.get("cards") or []
        if not isinstance(self.cards, list):
            raise TypeError("cards 要写成列表")
        self._metrics = None

    @property
    def decided(self):
        return self.dir / f"判定_{self.batch}.json"

    @property
    def metrics(self):
        """指标卡，编号 → 卡。只有卡片里用到编号时才读。"""
        if self._metrics is None:
            self._metrics = {}
            for f in glob.glob(str(self.dir / self.conf["metrics"])) if self.conf.get("metrics") else []:
                d = yaml.safe_load(Path(f).read_text(encoding="utf-8"))
                for m in d if isinstance(d, list) else (d or {}).get("metrics") or []:
                    self._metrics[m["id"]] = m
        return self._metrics

    def open(self, rel):
        """读材料。封存的题（盲测、留出题）一律不读。"""
        for word in self.conf.get("sealed") or ["盲测", "blind", "private"]:
            if word in str(rel):
                raise Bad(f"{rel} 是封存内容（{word}），不能做成卡片")
        p = self.dir / str(rel)
        if not p.exists():
            raise Bad(f"找不到 {rel}")
        return p.read_text(encoding="utf-8")

    def named(self, text):
        """编号换成指标名：评审人看到的，就是以后落地的文字。"""
        return re.sub(rf" ?({MID}) ?", lambda m: f"“{self.metrics[m[1]]['name']}”" if m[1] in self.metrics else m[0], str(text))


def kind(c):
    return c.get("kind") or ("group" if "members" in c else "full" if "model" in c else "plain")


def sig(c):
    return hashlib.sha1(json.dumps(c, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:8]


def basis(deck, c):
    """卡片之外、但决定时看到的东西：共用的选项和说明、题目、答案、SQL、指标定义。变了就不能再算批准。"""
    seen = {k: deck.data.get(k) for k in ("options", "impact", "wait", "when", "before") if not c.get(k)}
    if kind(c) == "full":
        seen["evidence"] = evidence(deck, c)
    if kind(c) == "group":
        seen["metrics"] = [{k: deck.metrics.get(m["id"], {}).get(k) for k in ("name", "definition", "expr", "table")} for m in c["members"]]
    return hashlib.sha1(json.dumps(seen, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:8]


def options(deck, c):
    return c.get("options") or deck.data.get("options") or []


def evidence(deck, c):
    """题目、模型原文、参考答案、两边 SQL：有记录就从记录原样取，没有记录才用卡片里写的。"""
    m, r = c["model"], c["ref"]
    if "round" in m:
        d = json.loads(deck.open(deck.conf["records"].format(**m)))
        ran = [s for s in d["sql_calls"] if s["status"] == "succeeded"]
        q, a, msql = d["question"], d["answer_text"], ran[-1]["sql"] if ran else m.get("sql") or "这次没有执行成功的 SQL"
    else:
        q, a, msql = c["question"], m["answer"], m["sql"]
    if "card" in r:
        i = r["card"]
        body = next((b for b in re.split(r"(?m)^(?=### )", deck.open(r.get("file") or deck.conf["ref_card"])) if re.match(f"### {re.escape(i)}(?!\\d)", b)), None)
        if not body:
            raise Bad(f"参考答案里没有 {i}")
        note = re.search(r"(?m)^\| 你的批注 \|(.*)\|\s*$", body)
        note = note[1].strip().replace("**", "") if note else ""
        ans = re.search(r"(?m)^\| 标准答案 \|(.*)\|\s*$", body)
        if not ans:
            raise Bad(f"题卡 {i} 的表里没有“标准答案”这一行")
        ans = ans[1].replace("<br>", "\n\n")
        rsql, src = deck.open(deck.conf["ref_sql"].format(id=i)), f"题卡 {i}" + (f"，评审：{note}" if note else "")
    else:
        ans, rsql, src = r["text"], deck.open(r["sql"]) if str(r["sql"]).endswith(".sql") else r["sql"], r.get("source") or "卡片里写的，见依据"
    a = re.sub(r"```sql\n.*?```", "", a, flags=re.S)
    return dict(q=q, answer=a.strip(), msql=msql.strip(), ref=ans.strip(), rsql=rsql.strip(), src=src)


# ---------- 检查 ----------

SHAPE = {   # 字段该是什么样；先查形状，再查内容
    "options": ("[{t: 选项, then: 选了以后会怎样}]", lambda v: isinstance(v, list) and all(isinstance(x, dict) for x in v)),
    "change": ("[{where, before, after}]", lambda v: isinstance(v, list) and all(isinstance(x, dict) for x in v)),
    "members": ("[{id, big, basis, mix}]", lambda v: isinstance(v, list) and all(isinstance(x, dict) for x in v)),
    "ask": ("[[同事这样问, 应该用哪个]]", lambda v: isinstance(v, list) and all(isinstance(x, list) and len(x) == 2 for x in v)),
    "model": ("{round, id, who} 或 {who, answer, sql}", lambda v: isinstance(v, dict) and ({"round", "id"} <= v.keys() or {"answer", "sql"} <= v.keys())),
    "ref": ("{card} 或 {text, sql}", lambda v: isinstance(v, dict) and ("card" in v or {"text", "sql"} <= v.keys())),
    "compare": ("{heads, rows}，每行格数和表头一样", lambda v: grid(v)),
    "facts": ("{heads, rows}，每行格数和表头一样", lambda v: grid(v)),
    "glance": ("{scale, sure, undo, due}，各 {big, say}", lambda v: isinstance(v, dict) and all(isinstance(v.get(k), dict) and v[k].get("big") and v[k].get("say") for k in GLANCE)),
    "history": ("[[日期, 谁, 定了什么]]", lambda v: triples(v)),
    "after": ("[[什么时候, 谁, 做什么]]", lambda v: triples(v)),
    **{k: ("一个列表", lambda v: isinstance(v, list)) for k in ("against", "known", "unknown")},
    "trend": ("{title, x, min, max, series: [{name, values}], note}，最多三条线，每条的点数和 x 一样多", lambda v: isinstance(v, dict) and all(k in v for k in ("title", "x", "min", "max", "series", "note"))
              and v["max"] > v["min"] and len(v["x"]) > 1 and 1 <= len(v["series"]) <= 3
              and all(s.get("name") and len(s["values"]) == len(v["x"]) and all(isinstance(n, (int, float)) for n in s["values"]) for s in v["series"])),
}


WORDS = ("id", "kind", "q", "wrong", "impact", "wait", "advise", "diff", "sqldiff", "short", "proof", "why_plain")


def grid(v):
    return isinstance(v, dict) and all(isinstance(v.get(k), list) and v[k] for k in ("heads", "rows")) and all(isinstance(r, list) and len(r) == len(v["heads"]) for r in v["rows"])


def triples(v):
    return isinstance(v, list) and all(isinstance(x, list) and len(x) == 3 for x in v)


def picture_problems(p):
    if not isinstance(p, dict) or p.get("kind") not in PICS:
        return [f"pic.kind 只能是 {'、'.join(PICS)}"]
    out = []
    for key, want in PICS[p["kind"]].items():
        many = isinstance(want, list)
        want, got = (want[0], p.get(key)) if many else (want, [p.get(key)])
        if not isinstance(got, list) or not got or any(not isinstance(x, dict) or any(x.get(w) in (None, "") for w in want) for x in got):
            out.append(f"pic.{key} {'每一项' if many else ''}要写 {'、'.join(want)}")
        elif any(not isinstance(x[w], (int, float)) for x in got for w in want if w in ("hit", "v")):
            out.append(f"pic.{key} 里的 {'、'.join(w for w in want if w in ('hit', 'v'))} 要写数字")
    return out


def swallowed(x, at=""):
    """{say: 15,000 单} 会被 YAML 从逗号切开，后半截变成一个没有值的字段。找出这种地方。"""
    if isinstance(x, dict):
        for k, v in x.items():
            if v is None:
                yield f"{at or '卡片'} 里的“{k}”没有值。大括号里的话带逗号、冒号时要加引号"
            yield from swallowed(v, f"{at}.{k}" if at else str(k))
    elif isinstance(x, list):
        for v in x:
            yield from swallowed(v, at)


def strangers(x, known, what):
    return [f"{what}没有“{k}”这个字段，是不是写错了" for k in x if k not in known]


def misshapen(c):
    out = [*strangers(c, CARD_KEYS, "卡片"), *swallowed(c)] if "id" in c or "q" in c else []
    if c.get("pic"):
        out += picture_problems(c["pic"])
    if isinstance(c.get("glance"), dict):
        out += [f"glance.{k}（{name}）要写 big 和 say" for k, name in GLANCE.items() if not isinstance(c["glance"].get(k), dict) or not all(c["glance"][k].get(x) for x in ("big", "say"))]
    for o in c["options"] if isinstance(c.get("options"), list) else []:
        out += strangers(o, OPTION_KEYS, "选项") if isinstance(o, dict) else []
    if out:
        return out
    for key, (want, ok) in SHAPE.items():
        if c.get(key):
            try:
                good = ok(c[key])
            except (TypeError, KeyError, AttributeError):
                good = False
            if not good:
                out.append(f"{key} 要写成 {want}")
    return out

NEED = {
    "full": ("model", "ref", "compare", "diff", "sqldiff", "change"),
    "group": ("members", "ask"),
    "plain": ("facts", "change"),
}


def card_problems(deck, c):
    """一张卡的问题。字段类型写错时可能抛异常，由 problems 统一接住。"""
    d, out = deck.data, misshapen(c)
    for key in WORDS:
        if isinstance(c.get(key), (dict, list)):
            out.append(f"{key} 要写成一句话")
    if out:
        return out
    say = out.append
    k = kind(c)
    if k not in NEED:
        say(f"kind 只能是 {'、'.join(NEED)}")
        return out
    for key in ("id", "q", "wrong", *NEED[k]):
        if not c.get(key):
            say(f"缺 {key}")
    for key in ("impact", "wait"):
        if not (c.get(key) or d.get(key)):
            say(f"缺 {key}")
    if k != "group" and not c.get("advise"):
        say("缺 advise")
    if k == "group" and not d.get("when"):
        say("缺 when（数是哪天跑的、哪天的数据）")
    if c.get("q") and "？" not in c["q"] and "?" not in c["q"]:
        say("q 要写成一个问题")
    ops = options(deck, c)
    if not 2 <= len(ops) <= 4:
        say("选项要 2 到 4 个")
    if sum(bool(o.get("best")) for o in ops) != 1:
        say("要有且只有一个建议选项（best: true）")
    if any(not o.get("t") or not o.get("then") for o in ops):
        say("每个选项都要写 then：选了以后会怎样")
    if len({o.get("t") for o in ops}) != len(ops):
        say("选项名重复")
    for x in c.get("change") or []:
        if not all(x.get(i) for i in ("where", "before", "after")):
            say("change 每条都要写 where、before、after")
    if c.get("compare") and {r[-1] for r in c["compare"]["rows"]} - set(MARKS):
        say(f"compare 最后一列只能写 {'、'.join(MARKS)}")
    if c.get("glance"):   # 写了概况就是详版，决策要用的信息一样都不能少
        for key, name in BRIEF.items():
            if not c.get(key):
                say(f"缺 {key}（{name}）")
        if any(not o.get(x) for o in ops for x in ("answer", "good", "cost")):
            say("每个选项都要写 answer、good、cost")
    for m in c.get("members") or []:
        if m.get("id") not in deck.metrics:
            say(f"指标卡里没有 {m.get('id')}")
        if not m.get("big") or not (m.get("after") or (m.get("basis") and m.get("mix"))):
            say(f"{m.get('id')} 要写 big，和 after 或 basis + mix")
    if k == "full" and c.get("model") and c.get("ref"):
        try:
            ev = evidence(deck, c)
            for key, name in (("q", "题目"), ("answer", "模型回答"), ("msql", "模型 SQL"), ("ref", "参考答案"), ("rsql", "参考 SQL")):
                if not ev[key]:
                    say(f"{name}是空的")
        except Bad as x:
            say(f"取材料失败：{x}")
        except KeyError as x:
            say(f"取材料失败：缺 {x}，看 项目.yaml 和 references/fields.md")
        except (IndexError, TypeError, AttributeError, ValueError) as x:
            say(f"取材料失败：材料的格式不对（{x}）")
    if deck.metrics:
        for i in set(re.findall(MID, json.dumps(c, ensure_ascii=False))) - set(deck.metrics):
            say(f"指标卡里没有 {i}")
    if not out:   # 最后真做一遍，检查通过就一定能生成
        try:
            steps(deck, c), c.get("glance") and (glance(c), detailed(deck, c, steps(deck, c)))
        except (KeyError, IndexError, TypeError, AttributeError, ValueError) as x:
            say(f"有字段写得不对，生成不了：{type(x).__name__} {x}")
    return out


def problems(deck):
    out, d = [], deck.data
    lines = [str(n) for n, x in enumerate(deck.path.read_text(encoding="utf-8").split("\n"), 1) if TODO in x]
    if lines:
        return [f"还有 {len(lines)} 行写着“{TODO}”，先写完：第 {'、'.join(lines)} 行"]
    out += strangers(d, TOP_KEYS, "最外层")
    if deck.conf.get("metrics") and not deck.metrics:
        out.append(f"项目.yaml 的 metrics 没找到指标卡：{deck.conf['metrics']}")
    if not BATCH.fullmatch(deck.batch):
        out.append("batch 只能用英文字母、数字、下划线")
    if deck.path.stem != f"卡片_{deck.batch}":
        out.append(f"文件名要叫 卡片_{deck.batch}.yaml，结果才对得上")
    if not d.get("title"):
        out.append("缺 title")
    for key in ("title", "when", "impact", "wait", "before"):
        if isinstance(d.get(key), (dict, list)):
            return out + [f"最外层的 {key} 要写成一句话"]
    ids = [str(c.get("id")) for c in deck.cards if isinstance(c, dict)]
    if not ids:
        out.append("没有卡片")
    if len(ids) != len(set(ids)):
        out.append("卡片 id 有重复")
    if d.get("options") and misshapen({"options": d["options"]}):
        return out + ["最外层的 options 要写成 [{t: 选项, then: 选了以后会怎样}]"]
    for n, c in enumerate(deck.cards, 1):
        try:
            got = card_problems(deck, c) if isinstance(c, dict) else ["写得不完整"]
        except (KeyError, IndexError, TypeError, AttributeError, ValueError) as x:
            got = [f"有字段写得不对：{type(x).__name__} {x}。对着 examples/ 和 references/fields.md 检查"]
        name = c.get("id") if isinstance(c, dict) and isinstance(c.get("id"), str) else f"第 {n} 张"
        out += [f"{name}：{x}" for x in got]
    return out


# ---------- 生成网页 ----------

def md(x):
    """模型回答和参考答案的 Markdown。里面的 HTML 当普通文字显示，只认 <br>。"""
    m = markdown.Markdown(extensions=["tables", "nl2br"])
    m.preprocessors.deregister("html_block"); m.inlinePatterns.deregister("html")
    x = re.sub(r"<(/?)h\d>", r"<\1p>", m.convert(x)).replace("&lt;br&gt;", "<br>")
    return x.replace("<table>", '<div class="tw"><table>').replace("</table>", "</table></div>")


def table(t, mark=False):
    def cell(k, v, n):
        if not mark or k != n - 1:
            return f"<td>{e(v)}</td>"
        return f'<td class="{MARKS[v]}">{"✓" if v == "对" else "✕"} {e(v)}</td>'
    rows = "".join("<tr>" + "".join(cell(k, v, len(r)) for k, v in enumerate(r)) + "</tr>" for r in t["rows"])
    return '<div class="tw"><table><thead><tr>' + "".join(f"<th>{e(h)}</th>" for h in t["heads"]) + f"</tr></thead><tbody>{rows}</tbody></table></div>"


def picture(p):
    if not p:
        return ""
    if p["kind"] == "dots":   # 每 100 个里有几个
        body = '<div class="two">' + "".join(
            f'<div class="dr"><b>{e(r["name"])}</b><div class="dots" role="img" aria-label="{e(r["say"])}">'
            + "".join(f'<i class="{"on" if n < r["hit"] else ""}"></i>' for n in range(100))
            + f'</div><span>{e(r["say"])}</span></div>' for r in p["rows"]) + "</div>"
    elif p["kind"] == "three":   # 几个数并排
        body = '<div class="three">' + "".join(f'<div><span>{e(i["name"])}</span><b>{e(i["big"])}</b><p>{e(i["say"])}</p></div>' for i in p["items"]) + "</div>"
    elif p["kind"] == "swap":   # 拿错的和该拿的
        body = '<div class="two">' + "".join(
            f'<div class="sw {c}"><span>{m} {e(p[s]["tag"])}</span><b>{e(p[s]["big"])}</b><p>{e(p[s]["say"])}</p></div>'
            for s, c, m in (("left", "no", "✕"), ("right", "yes", "✓"))) + "</div>"
    else:   # steps：总变化拆成几步
        top, unit = max(abs(i["v"]) for i in p["items"]) or 1, e(p.get("unit", "人"))
        end = lambda s: f'<div><b>{e(p[s]["n"])}</b><span>{e(p[s]["say"])}</span></div>'
        body = f'<div class="ends">{end("from")}<em>→</em>{end("to")}</div><div class="st">' + "".join(
            f'<div><span>{n}. {e(i["name"])}</span><i><u class="{"up" if i["v"] > 0 else "dn"}" style="width:{max(2, abs(i["v"]) / top * 100):.0f}%"></u></i>'
            f'<b>{"多" if i["v"] > 0 else "少"} {abs(i["v"])} {unit}</b></div>' for n, i in enumerate(p["items"], 1)) + "</div>"
    return f'<div class="pic">{body}</div>' + (f'<p class="pn">{e(p["note"])}</p>' if p.get("note") else "")


def changes(c):
    return "".join(
        f'<div class="ch"><p class="lb">改哪里：{e(x["where"])}</p><div><b>现在</b><p>{e(x["before"])}</p></div>'
        f'<div class="af"><b>改成</b><p>{e(str(x["after"]).strip())}</p></div></div>' for x in c["change"])


def after_text(m):
    return m.get("after") or f"按什么算：{m['basis']}\n容易和谁认错：{m['mix']}"


def fold(title, body, src=""):
    return f"<details><summary>{title}</summary>" + (f'<p class="src">{e(src)}</p>' if src else "") + f"{body}</details>"


# 详版卡多出来的几块：先看概况，再看来历、走势、选项对比、反面理由和后续

def glance(c):
    tiles = "".join(f'<div><span>{name}</span><b>{e(c["glance"][k]["big"])}</b><p>{e(c["glance"][k]["say"])}</p></div>' for k, name in GLANCE.items())
    return (f'<div class="sum"><p class="lb">我的建议</p><p class="big">{e(c["short"])}</p><button type="button" class="jump">已经想好了，直接去选</button></div>'
            f'<div class="gl">{tiles}</div>')


def history(c):
    return '<p class="lb">怎么走到这一步的</p><ol class="hs">' + "".join(f"<li><b>{e(d)}</b><span>{e(who)}</span><p>{e(what)}</p></li>" for d, who, what in c["history"]) + "</ol>"


def trend(c):
    t = c.get("trend")
    if not t:
        return ""
    unit, digits = t.get("unit", ""), max(len(str(v).partition(".")[2]) for s in t["series"] for v in s["values"])   # 小数位统一，91.9 写成 91.90
    t = {**t, "unit": unit, "digits": digits}
    data = {"heads": ["日期", *(s["name"] for s in t["series"])], "rows": [[x, *(f'{s["values"][i]:.{digits}f}{unit}' for s in t["series"])] for i, x in enumerate(t["x"])]}
    keys = "".join(f'<span><i style="background:var(--s{n})"></i>{e(s["name"])}</span>' for n, s in enumerate(t["series"], 1))
    return (f'<p class="lb">{e(t["title"])}</p><div class="key">{keys}</div><div class="line" tabindex="0" role="img" aria-label="{e(t["title"])}。{e(t["note"])}" data-t="{e(json.dumps(t, ensure_ascii=False))}"></div>'
            f'<p class="pn">{e(t["note"])}</p>' + fold("看每天的数", table(data), t.get("source", "")))


def compare_options(deck, c):
    cells = lambda o: "".join(f"<dt>{k}</dt><dd>{e(o[f])}</dd>" for k, f in (("同事会看到", "answer"), ("好处", "good"), ("代价", "cost")))
    return '<div class="cmp">' + "".join(f'<div{" class=pick" if o.get("best") else ""}><p class="lb">{e(o["t"])}{"<mark>我建议这个</mark>" if o.get("best") else ""}</p><dl>{cells(o)}</dl></div>' for o in options(deck, c)) + "</div>"


def doubts(c):
    lst = lambda xs: "<ul>" + "".join(f"<li>{e(x)}</li>" for x in xs) + "</ul>"
    return (f'<div class="ag"><p class="lb">反过来想：什么情况下我的建议是错的</p>{lst(c["against"])}</div>'
            f'<div class="two kn"><div><p class="lb">已经查清的</p>{lst(c["known"])}</div><div><p class="lb">还没弄清的</p>{lst(c["unknown"])}</div></div>')


def afterwards(c):
    return '<ol class="hs">' + "".join(f"<li><b>{e(when)}</b><span>{e(who)}</span><p>{e(what)}</p></li>" for when, who, what in c["after"]) + "</ol>"


def detailed(deck, c, plain):
    """把基础步骤和详版的几块拼起来：[现在怎么了, …, 建议] → 加上来历、走势、选项对比、疑点、后续。"""
    (t0, now), *mid, (t1, advise) = plain
    mid = [(t, b) for t, b in mid]
    if c.get("trend"):
        t, b = mid[-1]
        mid[-1] = ("数据和 SQL" if t == "SQL" else t, trend(c) + ('<p class="lb">SQL</p>' if t == "SQL" else "") + b)
    return [(t0, now + history(c)), *mid, ("几个选项放一起比", compare_options(deck, c)), (t1, advise + doubts(c)), ("定了以后怎么办", afterwards(c))]


def steps(deck, c):
    """每种卡的步骤：[(小标题, 内容)]，最后一步“你来选一个”统一加。"""
    d, impact = deck.data, f'<p><b>改了会影响什么：</b>{e(c.get("impact") or deck.data["impact"])}</p>'
    if kind(c) == "group":
        rows = ""
        for m in c["members"]:
            card = deck.metrics[m["id"]]
            rows += (f'<div class="ch"><p class="lb">{e(card["name"])}（{m["id"]}）<b class="num">{e(m["big"])}</b></p>'
                     f'<div><b>现在</b><p>{e(m.get("before") or d.get("before") or "提醒没有单独写出来，要自己从定义里看")}</p></div>'
                     f'<div class="af"><b>加上</b><p>{e(deck.named(after_text(m)))}</p></div>'
                     f'<details><summary>现在的完整定义和算法</summary><p>{e(card.get("definition", ""))}</p><pre>{e(card.get("expr") or "")}\n-- 表 {e(card.get("table", ""))}</pre></details></div>')
        ask = table({"heads": ["同事这样问", "应该用哪个"], "rows": [[a, deck.named(v)] for a, v in c["ask"]]})
        return [("为什么会认错", f'<p>{e(c["wrong"])}</p>{picture(c.get("pic"))}<p class="src">数是 {e(d["when"])}</p>'), ("我建议加的话", rows), ("拿问题试一试", ask + impact)]
    now = ("现在怎么了", f'<p>{e(c["wrong"])}</p>{picture(c.get("pic"))}')
    advise = f'<p>{e(c["advise"])}</p>{changes(c)}{impact}'
    if kind(c) == "plain":
        return [now, ("已经知道的事实", table(c["facts"]) + (f'<p class="src">这张卡没有题目和 SQL：{e(c["why_plain"])}</p>' if c.get("why_plain") else "")), ("我建议怎么做", advise)]
    x = evidence(deck, c)
    return [now,
            ("题目和答案", f'<p class="lb">题目原文</p><blockquote>{e(x["q"])}</blockquote><p class="lb">模型答的和正确答案，逐项对</p>{table(c["compare"], True)}'
             f'<p><b>差在哪：</b>{e(c["diff"])}</p>' + fold("模型当时的完整回答", f'<div class="md">{md(x["answer"])}</div>', c["model"].get("who", ""))
             + fold("完整的参考答案", f'<div class="md">{md(x["ref"])}</div>', f'来源：{x["src"]}')),
            ("SQL", f'<p>{e(c["sqldiff"])}</p>' + fold("模型的 SQL", f'<pre>{e(x["msql"])}</pre>', "这次实际执行的原文，取自评测记录" if "round" in c["model"] else "取自卡片")
             + fold("参考 SQL", f'<pre>{e(x["rsql"])}</pre>', f'来源：{x["src"]}')),
            ("我建议怎么改", advise)]


def render(deck):
    out = ""
    for c in deck.cards:
        full = bool(c.get("glance"))
        parts = [*(detailed(deck, c, steps(deck, c)) if full else steps(deck, c)), ("你来选一个", "")]
        body = "\n".join(f"<h3><i>{n}</i>{t}</h3>{b}" for n, (t, b) in enumerate(parts, 1))
        ops = "".join(f'<button type="button" class="op" data-v="{e(o["t"])}" aria-pressed="false"><strong>{e(o["t"])}{"<mark>我建议这个</mark>" if o.get("best") else ""}</strong>'
                      f'<span>选了以后：{e(o["then"])}</span></button>' for o in options(deck, c))
        if full:
            ops += f'<button type="button" class="op ask" data-v="{ASK}" aria-pressed="false"><strong>{ASK}</strong><span>把想问的写在下面，我答完再请你选</span></button>'
        proof = fold("想看依据再点开", f'<p>{e(c["proof"])}</p>') if c.get("proof") else ""
        out += (f'<section class="card" id="{e(c["id"])}" data-sig="{sig(c)}" data-src="{basis(deck, c)}" data-q="{e(c["q"])}" hidden><h2 tabindex="-1">{e(c["q"])}</h2>\n{glance(c) if full else ""}{body}<div class="ops">{ops}</div>\n'
                f'<label class="nt">想补充就写在这里（可以不写）<textarea rows="2"></textarea></label>\n<p class="wt"><b>先不选会怎样：</b>{e(c.get("wait") or deck.data["wait"])}</p>{proof}</section>')
    css, js = ((SKILL / "assets" / f).read_text(encoding="utf-8") for f in ("cards.css", "cards.js"))
    t = e(deck.data["title"])
    return (f'<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{t}</title><style>{css}</style></head>'
            f'<body data-batch="{e(deck.batch)}"><main><div class="top"><h1>{t}</h1><div class="dot"></div><a href="/">回总览页</a></div>{out}</main>'
            '<div class="bar"><div><button id="prev" type="button">上一张</button><span id="msg" role="status"></span><button id="next" type="button">下一张</button><button id="send" type="button">' + f'交给 {e(deck.conf.get("agent") or "Claude")}' + '</button></div></div>'
            f"<script>{js}</script></body></html>")


# ---------- 结果 ----------

def result(deck):
    """（打印用的行, 是否全部有效）。卡片改过的旧选择不算数。"""
    got = {c["id"]: c for c in json.loads(deck.decided.read_text(encoding="utf-8"))["cards"]} if deck.decided.exists() else {}
    out, ok, page = [], True, deck.dir / f"{deck.batch}.html"
    old = "" if page.exists() and page.stat().st_mtime >= deck.path.stat().st_mtime else "（先重新 build，网页才是新的）"
    for n, c in enumerate(deck.cards, 1):
        g = got.get(c["id"]) or {}
        valid = {o["t"] for o in options(deck, c)}
        moved = "src" in g and g.get("sig") == sig(c) and g["src"] != basis(deck, c)
        state = "还没选" if not g.get("choice") else f"卡片改过，要重选{old}" if g.get("sig") != sig(c) else "题目、答案、SQL 或指标定义变过，重新 build 再请他看" if moved else "有问题，先回答再请他选" if g["choice"] == ASK else "选项对不上" if g["choice"] not in valid else ""
        ok &= not state
        out.append(f"{n}. {c['id']} {c['q']} → {g.get('choice') or '—'}" + (f"【{state}】" if state else "") + (f"（补充：{g['note']}）" if g.get("note") else ""))
    return out, ok


def approved_text(deck):
    """选中后要落地的原文，和卡片上显示的一字不差。“改成”只对建议项写的，选了别的要重写。"""
    got, out = {c["id"]: c["choice"] for c in json.loads(deck.decided.read_text(encoding="utf-8"))["cards"]}, []
    for c in deck.cards:
        out += [f"\n## {c['id']}"]
        if got[c["id"]] != next(o["t"] for o in options(deck, c) if o.get("best")):
            out += [f"选的是“{got[c['id']]}”，不是建议项：照这个选项重写原文，给他看过再落地"]
            continue
        out += [f"{x['where']}\n{str(x['after']).strip()}" for x in c.get("change") or []]
        out += [f"{deck.metrics[m['id']]['name']}（{m['id']}）\n{deck.named(after_text(m))}" for m in c.get("members") or []]
    return out


def answered(deck):
    """这一版的每张卡都有回应了，提问也算。"""
    got = {c["id"]: c for c in json.loads(deck.decided.read_text(encoding="utf-8"))["cards"]} if deck.decided.exists() else {}
    return all(got.get(c["id"], {}).get("choice") and got[c["id"]].get("sig") == sig(c) for c in deck.cards)


# ---------- 本机服务 ----------

def order(name):
    return [int(x) for x in re.findall(r"\d+", name)]


def saved_page(cards_dir, batch, overview=None):
    """卡片页，带上已经交过的选择：换个浏览器打开也看得到。没有总览就不显示回总览的链接。"""
    page, got = cards_dir / f"{batch}.html", cards_dir / f"判定_{batch}.json"
    if not page.exists():
        return None
    body = page.read_text(encoding="utf-8")
    if not overview:
        body = body.replace('<a href="/">回总览页</a>', "", 1)
    if got.exists():
        body = body.replace("<body ", f'<body data-saved="{e(got.read_text(encoding="utf-8"))}" ', 1)
    return body.encode()


def serve(cards_dir, overview, port):
    cards_dir, lock = Path(cards_dir).resolve(), threading.Lock()
    overview = Path(overview).resolve() if overview else None
    if not cards_dir.is_dir():
        sys.exit(f"没有这个目录：{cards_dir}")
    if overview and not OVERVIEW.exists():
        sys.exit("--overview 要同时装 version-overview skill；只看卡片就去掉这个参数")

    def newest_batch():
        """最新一批没选完的；都选完了就给最新一批。"""
        decks = [Deck(p) for p in sorted(cards_dir.glob("卡片_*.yaml"), reverse=True)]
        return next((d.batch for d in decks if not result(d)[1]), decks[0].batch if decks else None)

    def cards_page(batch, back=None):
        """还没 build 过的批次先补一页；写得不合格就说清楚，不给空页。"""
        src, page = cards_dir / f"卡片_{batch}.yaml", cards_dir / f"{batch}.html"
        if batch and src.exists() and not page.exists():
            r = subprocess.run([sys.executable, __file__, "build", str(src)], capture_output=True, text=True, encoding="utf-8")
            if r.returncode:
                return f"<p>这批卡片还没写好：{e(r.stderr.strip())}</p>".encode()
        return saved_page(cards_dir, batch, back)

    def overview_page(version):
        """总览超过 50 秒就先重做；旧版本只在改过以后重做。做不出来就给旧页，并在页面上写明。"""
        names = sorted((p.stem for p in (overview / "版本").glob("V*.yaml")), key=order)
        version = version or (names[-1] if names else None)
        if version not in names:
            return None
        page, err = overview / f"{version}.html", ""
        with lock:
            at = page.stat().st_mtime if page.exists() else 0
            if at < (overview / "版本" / f"{version}.yaml").stat().st_mtime or version == names[-1] and time.time() - at > 50:
                r = subprocess.run([sys.executable, str(OVERVIEW), "build", str(overview), version], capture_output=True, text=True, encoding="utf-8")
                err = (r.stderr.strip() or r.stdout.strip()).splitlines()[-1] if r.returncode else ""
        if not page.exists():
            return f"<p>总览没生成：{e(err)}</p>".encode()
        body = page.read_text(encoding="utf-8")
        if err:
            body = body.replace("<main", f'<p style="background:#c2483c;color:#fff;padding:10px 16px;margin:0 0 16px">这页没刷新成功，下面是 {time.strftime("%H:%M", time.localtime(page.stat().st_mtime))} 的内容：{e(err)}</p><main', 1)
        return body.encode()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, body, kind="text/plain"):
            self.send_response(code)
            for k, v in (("Content-Type", kind + "; charset=utf-8"), ("Cache-Control", "no-store"), ("Content-Length", str(len(body)))):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def local(self):   # 只认本机地址，别的网站把域名指过来也读不到、写不进
            return re.fullmatch(r"(localhost|127\.0\.0\.1|\[::1\])(:\d+)?", self.headers.get("Host") or "")

        def do_GET(self):   # 只给总览和拍板卡，别的文件一律不给
            if not self.local():
                return self.reply(403, b"no")
            path, body = self.path.split("?")[0], None
            if m := re.fullmatch(r"/pai/([0-9A-Za-z_]{0,40})", path):
                body = cards_page(m[1] or newest_batch(), overview)
            elif overview and (m := re.fullmatch(r"/(V[0-9.]+)?", path)):
                body = overview_page(m[1])
            elif path == "/" and newest_batch():
                body = cards_page(newest_batch())
            self.reply(200, body, "text/html") if body else self.reply(404, "没有这一页".encode())

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if not self.local() or self.path != "/decide" or not 0 < n <= 200_000 or (self.headers.get("Origin") or "").split("//")[-1] != self.headers.get("Host"):
                return self.reply(403, b"no")
            try:
                d = json.loads(self.rfile.read(n))
                assert BATCH.fullmatch(d["batch"]) and (cards_dir / f"卡片_{d['batch']}.yaml").exists() and isinstance(d["cards"], list)
            except Exception:
                return self.reply(400, b"bad")
            f = cards_dir / f"判定_{d['batch']}.json"
            if f.exists():   # 重交不覆盖上一次
                (cards_dir / "旧判定").mkdir(exist_ok=True)
                f.rename(cards_dir / "旧判定" / f"判定_{d['batch']}_{time.strftime('%m%d%H%M%S')}.json")
            f.write_text(json.dumps({**d, "at": time.strftime("%F %T")}, ensure_ascii=False, indent=1), encoding="utf-8")
            self.reply(200, b"ok")

        def log_message(self, *a):
            pass

    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as x:
        sys.exit(f"端口 {port} 用不了（{x.strerror}）。可能已经开着，先打开 http://localhost:{port}/pai/ 看看；或换 --port")
    print(f"http://localhost:{port}/pai/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")   # Windows 默认编码打不出中文
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("check", "build", "wait", "result"):
        p = sub.add_parser(c); p.add_argument("file")
        if c == "result":
            p.add_argument("--text", action="store_true")
    n = sub.add_parser("new"); n.add_argument("dir"); n.add_argument("batch"); n.add_argument("--kind", choices=tuple(NEED), default="full"); n.add_argument("--detail", action="store_true")
    s = sub.add_parser("serve"); s.add_argument("dir"); s.add_argument("--overview"); s.add_argument("--port", type=int, default=8793)
    a = ap.parse_args()
    if a.cmd == "serve":
        return serve(a.dir, a.overview, a.port)
    if a.cmd == "new":
        if not BATCH.fullmatch(a.batch):
            sys.exit(f"批次“{a.batch}”不行：只能用英文字母、数字、下划线，例如 20260315 或 refund_1")
        d = Path(a.dir); d.mkdir(parents=True, exist_ok=True)
        f = d / f"卡片_{a.batch}.yaml"
        part = lambda name: (SKILL / "assets/模板" / f"{name}.yaml").read_text(encoding="utf-8")
        card = part(a.kind) + part("详版" if a.detail else "简版")
        if f.exists():   # 同一批再加一张
            old = f.read_text(encoding="utf-8").rstrip("\n") + "\n"
            had = len(Deck(f).cards)
            text = old + card.replace("id: q1", f"id: q{had + 1}", 1)
            try:
                same = len(yaml.safe_load(text)["cards"]) == had + 1
            except (yaml.YAMLError, TypeError):
                same = False
            if not same:
                sys.exit(f"{f.name} 已经有了，而且 cards 不在文件最后，加不进去：把 cards 挪到最后再试")
        else:
            text = part("文件头").replace("{batch}", a.batch) + card
        f.write_text(text, encoding="utf-8")
        if not (d / "项目.yaml").exists():
            (d / "项目.yaml").write_text((SKILL / "assets/项目.yaml").read_text(encoding="utf-8"), encoding="utf-8")
        return print(f"写好了 {f}。照 skill 里 examples/ 填好的写，把“{TODO}”写完，再跑 build")
    try:
        deck = Deck(a.file)
    except FileNotFoundError:
        sys.exit(f"没有这个文件：{a.file}")
    except (yaml.YAMLError, AttributeError, TypeError) as x:
        sys.exit(f"YAML 写得不对：{x}\n常见原因：值里有冒号、# 或引号却没加引号，或缩进不齐")
    if a.cmd in ("check", "build"):
        bad = problems(deck)
        if bad:
            sys.exit("没通过，先改这些：\n" + "\n".join(f"- {x}" for x in bad))
        if a.cmd == "build":
            (deck.dir / f"{deck.batch}.html").write_text(render(deck), encoding="utf-8")
        return print(f"ok {len(deck.cards)} 张" + (f"，打开 /pai/{deck.batch}" if a.cmd == "build" else ""))
    while a.cmd == "wait" and not answered(Deck(a.file)):
        time.sleep(5)
    out, ok = result(Deck(a.file))
    print("\n".join(out + (approved_text(deck) if getattr(a, "text", False) and ok else [])))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
