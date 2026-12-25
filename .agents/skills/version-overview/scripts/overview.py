#!/usr/bin/env python3
"""建设总览：每个版本一页，板块固定。内容写在 版本/<版本>.yaml，成绩、进度、选卡情况从记录里读。

  overview.py new   <总览目录> V4.7.0     开新版本：沿用上一版的框架，必须重写的标“待填”，并建好版本记录
  overview.py check <总览目录> [V4.7.0]   只检查
  overview.py build <总览目录> [V4.7.0]   生成 <版本>.html；不写版本就是最新一版
  overview.py serve <总览目录> [--port 8793]   在本机打开，每分钟自动重做；要同时装 decision-cards skill
"""
import argparse, datetime, os, re, subprocess, sys
from pathlib import Path

try:
    import markdown
    import yaml
except ImportError as x:
    sys.exit(f"缺 {x.name}，先装：{sys.executable} -m pip install pyyaml markdown")

import scores
from scores import esc

SKILL = Path(__file__).resolve().parents[1]
TODO = "待填"
KEYS = ("now", "goal", "need_note", "map", "side", "plan", "steps", "use", "where", "risk", "checked")
ST = {"ok": "建好了", "warn": "在做", "bad": "没通过", "todo": "没开始"}
PS = {"done": "完成", "now": "进行中", "todo": "没开始"}
PLAN = {**PS, "next": "下一版做"}
RECORD = ("一、为什么要改", "二、改了什么，参考了谁", "三、效果", "四、用起来会有什么不同", "五、还差什么")   # 检查只认“一、”到“五、”
CONF = {"title": "建设总览", "cards_dir": "../要你拍板", "records_dir": "../建设经验/版本记录", "docs_dir": "..", "root": "../..", "map_note": "从上往下是主线，旁边几块管着全程。"}
SERVER = SKILL.parent / "decision-cards/scripts/cards.py"
TOP = {*KEYS, "cards", "eval"}
FIELDS = {"map": {"name", "st", "now", "boxes"}, "side": {"name", "st", "now"}, "plan": {"st", "t", "who", "ok"}, "steps": {"name", "round", "blind", "cards", "state", "text"}}
EVAL = {"runs", "doc", "learn_set", "learn", "compare", "para", "blind_dir", "blind", "line", "learn_note", "judges"}


def versions(home):
    return sorted((home / "版本").glob("V*.yaml"), key=lambda p: [int(x) for x in re.findall(r"\d+", p.stem)])


def config(home):
    f = home / "项目.yaml"
    mine = scores.read_yaml(f) if f.exists() else {}
    if odd := [k for k in mine if k not in CONF]:
        raise scores.Bad(f"项目.yaml 没有“{'、'.join(map(str, odd))}”这个字段，只认 {'、'.join(CONF)}")
    if odd := [k for k, x in mine.items() if not isinstance(x, str) or not x]:
        raise scores.Bad(f"项目.yaml 的 {'、'.join(odd)} 要写成一句话或一个路径")
    c = {**CONF, **mine}
    return {**c, **{k: (home / c[k]).resolve() for k in ("cards_dir", "records_dir", "docs_dir", "root")}}


# ---------- 开新版本 ----------

def new(home, v):
    out = home / "版本" / f"{v}.yaml"
    if not re.fullmatch(r"V\d+(\.\d+)+", v):
        sys.exit("版本号写成 V4.7.0 这样")
    if out.exists():
        sys.exit(f"{out.name} 已经有了")
    out.parent.mkdir(parents=True, exist_ok=True)
    old = versions(home)
    if old:
        src = old[-1]
        t = src.read_text(encoding="utf-8")
        fresh = {"now": TODO, "cards": "", "need_note": TODO, "checked": TODO, "plan": [dict(st="now", t=TODO, who=TODO, ok=TODO)],
                 "steps": [dict(name=TODO, state="now", text=TODO)], "use": [[TODO] * 3]}
        was = scores.read_yaml(src)
        ev = was.get("eval")
        if ev:   # 只留上一版最后一遍做底，旧成绩不算到新版头上
            last = next(x for x in reversed(ev["learn"]) if x["round"] == ev["compare"][-1])
            base = {**last, "name": f"上一版 {src.stem}"}
            fresh["eval"] = {**{k: ev[k] for k in ("runs", "doc", "learn_set", "judges", "line") if k in ev}, "learn": [base], "compare": [base["round"]], "blind_dir": TODO, "blind": []}
        for k, x in fresh.items():   # 整块换掉：从“键:”到下一个顶格的键或注释
            block = yaml.safe_dump({k: x}, allow_unicode=True, sort_keys=False, width=1000) + "\n"
            t, n = re.subn(rf"(?ms)^{k}:.*?(?=^[a-z_]+:|^#|\Z)", lambda m: block, t)
            if not n:
                t += "\n" + block
    else:
        t = (SKILL / "assets/模板.yaml").read_text(encoding="utf-8")
        if not (home / "项目.yaml").exists():
            (home / "项目.yaml").write_text((SKILL / "assets/项目.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    out.write_text(t, encoding="utf-8")
    rec = config(home)["records_dir"] / f"{v}.md"
    if not rec.exists():
        rec.parent.mkdir(parents=True, exist_ok=True)
        rec.write_text(f"# {v} 版本记录\n\n{TODO}：日期、状态、提交号。一句话说清这一版做了什么。\n\n" + "\n".join(f"## {x}\n\n{TODO}\n" for x in RECORD), encoding="utf-8")
    print(f"写好了 {out} 和 {rec}\n把“{TODO}”写完。" + ("goal、map、side、where、risk 沿用上一版，逐条核对后更新 checked。" if old else f"再把 {home / '项目.yaml'} 的标题和路径改对。"))
    if old and was.get("cards") and (left := sum(not c for _, c in scores.choices(config(home)["cards_dir"], was["cards"]))):
        print(f"注意：上一版的拍板卡 {was['cards']} 还有 {left} 张没选；还要定的话，把新版的 cards 也写成 {was['cards']}")


# ---------- 检查 ----------

def swallowed(x, at=""):
    """{now: 15,000 单} 会被 YAML 从逗号切开，后半截变成没有值的字段。"""
    if isinstance(x, dict):
        for k, v in x.items():
            if v is None and at:
                yield f"{at} 里的“{k}”没有值；大括号里的话带逗号、冒号时要加引号"
            yield from swallowed(v, f"{at}.{k}" if at else str(k))
    elif isinstance(x, list):
        for v in x:
            yield from swallowed(v, at)


def shape(d):
    """先查形状：字段名对不对、该是列表的是不是列表。"""
    if not isinstance(d, dict):
        return ["整份文件要写成“字段: 内容”"]
    out = [f"没有“{k}”这个字段，是不是写错了" for k in d if k not in TOP]
    out += [f"{k} 要写成一句话" for k in ("now", "goal", "need_note", "checked", "cards") if isinstance(d.get(k), (dict, list))]
    for k, known in FIELDS.items():
        rows = d.get(k)
        if rows and not (isinstance(rows, list) and all(isinstance(r, dict) for r in rows)):
            out.append(f"{k} 要写成列表，每条是 {{{', '.join(sorted(known))}}}")
        elif rows:
            out += [f"{k} 第 {n} 条没有“{x}”这个字段" for n, r in enumerate(rows, 1) for x in r if x not in known]
            out += [f"{k} 第 {n} 条的 {x} 要写成一句话" for n, r in enumerate(rows, 1) for x, y in r.items() if x != "boxes" and isinstance(y, (dict, list))]
    out += [f"{k} 要写成列表，每行 3 格" for k in ("use", "where", "risk") if d.get(k) and not (isinstance(d[k], list) and all(isinstance(r, list) and len(r) == 3 for r in d[k]))]
    out += [f"map 第 {n} 条的 boxes 要写成列表" for n, r in enumerate(d["map"], 1) if r.get("boxes") and not isinstance(r["boxes"], list)] if isinstance(d.get("map"), list) and not out else []
    return out + list(swallowed(d))


def eval_problems(d, conf):
    ev = d["eval"]
    if not isinstance(ev, dict):
        return ["eval 要写成“字段: 内容”"]
    out = [f"eval 没有“{k}”这个字段，是不是写错了" for k in ev if k not in EVAL]
    out += [f"eval 缺 {k}" for k in ("runs", "doc", "learn_set", "learn", "compare", "blind_dir") if not ev.get(k)]
    for k in ("learn", "blind"):
        if not isinstance(ev.get(k), list) or any(not isinstance(x, dict) or not x.get("name") or not x.get("round") for x in ev[k]):
            out.append(f"eval.{k} 要写成 [{{name, round}}]" + ("，还没有就写 []" if k == "blind" else ""))
    out += [f"eval.{k} 要写成一句话" for k in ("runs", "doc", "learn_set", "blind_dir", "learn_note") if isinstance(ev.get(k), (dict, list))]
    out += [f"eval 里 {x.get('name')} 的 name 和 round 要写成一句话" for k in ("learn", "blind") if isinstance(ev.get(k), list) for x in ev[k] if isinstance(x, dict) and any(isinstance(y, (dict, list)) for y in x.values())]
    if not isinstance(ev.get("line", .9), (int, float)) or not 0 < ev.get("line", .9) <= 1:
        out.append("eval.line 要写成 0 到 1 之间的数，如 0.9")
    if not isinstance(ev.get("judges", 3), int) or ev.get("judges", 3) < 1:
        out.append("eval.judges 要写成 1、3 这样的次数")
    if ev.get("para") and not (isinstance(ev["para"], dict) and ev["para"].get("set") and ev["para"].get("round")):
        out.append("eval.para 要写成 {set, round}")
    out += [f"eval.{k} 要写成文字" for k in ("runs", "doc", "learn_set", "blind_dir") if isinstance(ev.get(k), (int, float))]
    if ev.get("para") and not out and not (conf["docs_dir"] / ev["doc"] / str(ev["para"]["set"])).exists():
        out.append(f"找不到换说法题集 {conf['docs_dir'] / ev['doc'] / str(ev['para']['set'])}")
    if not isinstance(ev.get("compare"), list) or any(isinstance(r, (dict, list)) for r in ev["compare"]):
        out.append("eval.compare 要写成 [轮次]")
    if out:
        return out
    known = {x["round"] for x in ev["learn"]}
    out += [f"eval.compare 里的 {r} 不在 eval.learn 里" for r in ev["compare"] if r not in known]
    if not (conf["docs_dir"] / ev["doc"] / ev["learn_set"]).exists():
        out.append(f"找不到学习题集 {conf['docs_dir'] / ev['doc'] / ev['learn_set']}")
    return out


def problems(d, rec, conf):
    out = shape(d)
    if out:
        return out
    out = [f"缺 {k}" for k in KEYS if not d.get(k)]
    for k, need, states in (("map", ("name", "st", "now", "boxes"), ST), ("side", ("name", "st", "now"), ST), ("plan", ("st", "t", "who", "ok"), PLAN)):
        for n, r in enumerate(d.get(k) or [], 1):
            out += [f"{k} 第 {n} 条缺 {x}" for x in need if not r.get(x)]
            if r.get("st") not in states:
                out.append(f"{k} 第 {n} 条的 st 只能是 {'、'.join(states)}")
    plan = d.get("plan") or []
    if plan and not any(p.get("st") == "now" for p in plan) and any(p.get("st") == "todo" for p in plan):
        out.append("plan 还有没开始的，却没有一步是 now：看的人不知道现在在做什么")
    batches = {str(d["cards"])} if d.get("cards") else set()
    for n, s in enumerate(d.get("steps") or [], 1):
        if not s.get("name") or not ("round" in s or "cards" in s or (s.get("state") in PS and s.get("text"))):
            out.append(f"steps 第 {n} 条要有 name，再加 round、cards 或 state + text 之一；state 只能是 {'、'.join(PS)}")
        ev = d.get("eval")
        if "round" in s and not ev:
            out.append(f"steps 第 {n} 条写了 round，但没有 eval")
        elif "round" in s and isinstance(ev, dict):
            group = "blind" if s.get("blind") else "learn"
            if isinstance(ev.get(group), list) and s["round"] not in [x.get("round") for x in ev[group] if isinstance(x, dict)]:
                out.append(f"steps 第 {n} 条的 round {s['round']} 不在 eval.{group} 里")
        if s.get("cards"):
            batches.add(str(s["cards"]))
    out += [f"找不到拍板卡 {conf['cards_dir'] / f'卡片_{b}.yaml'}" for b in sorted(batches) if not (conf["cards_dir"] / f"卡片_{b}.yaml").exists()]
    if d.get("checked") and not re.fullmatch(rf"\d{{4}}-\d\d-\d\d|{TODO}", str(d["checked"])):
        out.append("checked 要写成 2026-01-31 这样的日期")
    if d.get("eval") and TODO not in str(d["eval"]):
        out += eval_problems(d, conf)
    if not rec.exists():
        out.append(f"缺版本记录 {rec}")
    else:
        text = rec.read_text(encoding="utf-8")
        out += [f"版本记录 {rec.name} 缺“## {x}”" for x in RECORD if f"\n## {x[:2]}" not in text]
    return out


# ---------- 页面 ----------

rich = lambda x: "".join(f"<b>{p}</b>" if i % 2 else p for i, p in enumerate(esc(x).split("**")))
mark = lambda s: f'<em class="tag {s}">{ST[s]}</em>'


def table(heads, rows):
    return ('<div class="pv-wrap"><table><thead><tr>' + "".join(f"<th>{esc(h)}</th>" for h in heads) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f'<td class="{"" if i else "pv-k"}">{rich(v)}</td>' for i, v in enumerate(r)) + "</tr>" for r in rows) + "</tbody></table></div>")


def need(d, cards_dir, home):
    """要你定的事：（还剩几件, 内容）。"""
    left, body = 0, ""
    if d.get("cards"):
        got = scores.choices(cards_dir, d["cards"])
        left = sum(not c for _, c in got)
        near = os.path.relpath(cards_dir / f"{d['cards']}.html", home)
        body = f'<p class="go"><a href="/pai/{esc(d["cards"])}" data-file="{esc(near)}">{f"打开拍板卡，还有 {left} 张没选" if left else "都选好了，点开可以再看"}</a></p>' + table(["要你定的事", "你的选择"], [[q, c or "还没选"] for q, c in got])
    return left, body + f'<p class="pv-note">{rich(d["need_note"])}</p>'


def framework(d):
    main = "".join(f'<div class="{r["st"]}"><div class="fh"><b>{esc(r["name"])}</b>{mark(r["st"])}</div><div><div class="fb">'
                   + "".join(f"<span>{esc(b)}</span>" for b in r["boxes"]) + f'</div><p>{rich(r["now"])}</p></div></div>' for r in d["map"])
    side = "".join(f'<div class="{r["st"]}"><div class="fh"><b>{esc(r["name"])}</b>{mark(r["st"])}</div><p>{rich(r["now"])}</p></div>' for r in d["side"])
    return f'<div class="fm"><div class="fl">{main}</div><div class="fs">{side}</div></div>'


def plan(d):
    return '<ol class="pl">' + "".join(f'<li class="{p["st"]}"><i>{"✓" if p["st"] == "done" else n}</i><div><b>{rich(p["t"])}</b><span>做到什么算完：{rich(p["ok"])}</span></div>'
                                       f'<u>{esc(p["who"])}</u><em>{PLAN[p["st"]]}</em></li>' for n, p in enumerate(d["plan"], 1)) + "</ol>"


def record(rec):
    text = re.sub(r"\[([^\]]+)\]\((?!http)[^)]+\)", r"\1", rec.read_text(encoding="utf-8"))   # 页面上打不开本机相对链接
    intro, *parts = re.split(r"(?m)^## ", text)
    md = lambda x: markdown.markdown(x, extensions=["tables"]).replace("<table>", '<div class="pv-wrap"><table>').replace("</table>", "</table></div>")
    fold = lambda head, body: f'<details{" open" if head.startswith("二、") else ""}><summary>{esc(head)}</summary>{md(body)}</details>'
    return '<div class="rec">' + md(re.sub(r"(?m)^# .*$", "", intro)) + "".join(fold(*p.split("\n", 1)) for p in parts) + "</div>"


def page(home, v, d, conf, rec):
    board = scores.Board(d, conf)
    left, ask = need(d, conf["cards_dir"], home)
    others = " ".join(f'<a href="/{x.stem}" data-file="{x.stem}.html">{x.stem}</a>' for x in reversed(versions(home)) if x.stem != v) or ("这是第一份总览，更早的看版本记录。" if len(list(conf["records_dir"].glob("V*.md"))) > 1 else "这是第一份。")
    where = '<div class="pv-ver">' + "".join(f"<div><span>{esc(a)}</span><b>{esc(b)}</b><span>{esc(c)}</span></div>" for a, b, c in d["where"]) + "</div>"
    blocks = [   # 锚点, 导航名, 标题, 说明, 内容
        ("need", "要你定的事", "要你定的事：" + (f"还有 {left} 件" if left else "现在没有"), "", ask),
        ("map", "框架", "建设框架", f'目标：{d["goal"]}{conf["map_note"]}', framework(d)),
        ("plan", "计划", "建设计划", "", plan(d)),
        ("live", "进度", f"{v} 做到哪一步", "直接读记录，页面每分钟自己刷新。", board.live()),
        ("score", "成绩", f"{v} 的成绩", "", board.html()),
        ("rec", "改了什么", f"{v} 改了什么、为什么、参考了谁、效果、还差什么", "", record(rec)),
        ("use", "", "发布后，用的人会看到什么不同", "还没发布前，大家用的仍是下面“各处是哪一版”里写的版本。", table(["场景", "以前", "这一版"], d["use"])),
        ("where", "各处版本", "各处是哪一版", "", where),
        ("risk", "风险", "要留意的风险", "", table(["风险", "说明", "怎么处理"], d["risk"])),
        ("old", "", "其他版本", "", f"<p>{others}</p>")]
    nav = "".join(f'<a href="#{i}">{n}</a>' for i, n, *_ in blocks if n)
    body = "".join(f'<section id="{i}"><h2>{esc(t)}</h2>' + (f'<p class="pv-sub">{rich(s)}</p>' if s else "") + f"{b}</section>" for i, _, t, s, b in blocks)
    todo = (body + rich(d["now"]) + conf["title"]).count(TODO)
    css, js = ((SKILL / "assets" / f).read_text(encoding="utf-8") for f in ("overview.css", "overview.js"))
    title = f'{esc(conf["title"])} · {v}'
    return todo, board.notes if d.get("eval") else [], f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta http-equiv="refresh" content="60"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title><style>{css}</style></head>
<body><main class="pv"><header><h1>{title}</h1><p class="pv-lead">{rich(d["now"])}</p>{f'<p class="pv-lead"><b>这页还有 {todo} 处没写完。</b></p>' if todo else ""}<nav class="nav">{nav}</nav></header>{body}
<p class="pv-foot">页面生成于 {datetime.datetime.now():%Y-%m-%d %H:%M}。成绩、进度和选卡情况读自记录；框架、计划、各处版本和风险是人写的，最近一次核对是 {esc(d["checked"])}。</p></main><div id="ev-tip" hidden></div><script>{js}</script></body></html>'''


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")   # Windows 默认编码打不出中文
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("new", "check", "build", "serve")); ap.add_argument("dir"); ap.add_argument("version", nargs="?"); ap.add_argument("--port", default="8793")
    a = ap.parse_args()
    home = Path(a.dir).resolve()
    if a.cmd == "serve":
        if not SERVER.exists():
            sys.exit("serve 要同时装 decision-cards skill。没装也能用：build 以后直接双击打开 <版本>.html")
        conf = config(home)
        conf["cards_dir"].mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, str(SERVER), "serve", str(conf["cards_dir"]), "--overview", str(home), "--port", a.port]
        if os.name != "nt":
            os.execv(sys.executable, cmd)   # 换成服务本身，停掉这个进程就是停掉服务
        try:
            sys.exit(subprocess.run(cmd).returncode)
        except KeyboardInterrupt:
            return
    if a.cmd == "new":
        return new(home, a.version) if a.version else sys.exit("要写版本号")
    if not versions(home):
        sys.exit("还没有版本文件，先跑 new")
    v = a.version or versions(home)[-1].stem
    src = home / "版本" / f"{v}.yaml"
    if not src.exists():
        sys.exit(f"没有 {v}，现有：{'、'.join(x.stem for x in versions(home))}")
    d, conf = scores.read_yaml(src), config(home)
    rec = conf["records_dir"] / f"{v}.md"
    bad = problems(d, rec, conf)
    if bad:
        sys.exit("没通过，先改这些：" + "；".join(bad))
    todo, notes, text = page(home, v, d, conf, rec)
    if a.cmd == "build":
        tmp = home / f".{v}.tmp"
        tmp.write_text(text, encoding="utf-8"); tmp.replace(home / f"{v}.html")   # 先写临时文件，正在看的人不会读到半页
    age = (datetime.date.today() - datetime.date.fromisoformat(str(d["checked"]))).days if re.fullmatch(r"\d{4}-\d\d-\d\d", str(d["checked"])) else None
    print("没写完" if todo else "ok", v, *([f"打开 {home / f'{v}.html'}"] if a.cmd == "build" else []), *([f"{TODO} {todo} 处"] if todo else []), *([f"框架已 {age} 天没核对"] if age and age > 7 and v == versions(home)[-1].stem else []), sep="，")
    for x in notes:
        print("注意：" + x)
    if a.cmd == "check" and todo:
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except scores.Bad as x:
        sys.exit(f"没通过，先改这些：{x}")
    except OSError as x:
        sys.exit(f"读写不了文件：{x}")
    except (KeyError, IndexError, StopIteration, TypeError, AttributeError, ValueError) as x:
        sys.exit(f"有字段写得不对，生成不了：{type(x).__name__} {x}。对着 examples/ 和 references/fields.md 检查")
