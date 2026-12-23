"""Validate actual Feishu exports against a reference or generated artifacts."""

import csv
import sys
import json
import re
from pathlib import Path
from evidence import STYLE, require


def document(path):
    data = json.loads(Path(path).read_text())
    return data["data"]["document"]


def compare(ref, doc):
    a, b = ref["content"], doc["content"]

    def heads(s):
        return re.findall(r"<(h[12])\b[^>]*>(.*?)</h[12]>", s)

    x, y = heads(a), heads(b)
    require([i for i, _ in x] == [i for i, _ in y], "章节层级或数量偏离参考")
    require(
        [t for i, t in x if i == "h1"] == [t for i, t in y if i == "h1"],
        "一级章节或顺序错误",
    )
    for tag in ["table", "blockquote", "sheet"]:
        require(a.count("<" + tag) == b.count("<" + tag), tag + " 数量不同，逐一复核")
    pattern = r"<(h[12]|table|blockquote|sheet)\b"
    require(
        re.findall(pattern, a) == re.findall(pattern, b),
        "图表或说明块所在章节与参考不一致",
    )
    require("<ol" not in a or "<ol" in b, "缺分层论据")
    for text in [
        "核心命题",
        "核心结论",
        "本次实验支持什么业务决策",
        "下一步应如何验证与决策",
    ]:
        if text in a:
            require(text in b, "缺 " + text)
    require("BH校准显著性" not in b and "BH修正显著性" not in b, "混入旧表头")
    return [(old, new) for old, new in zip(x, y) if old != new]


def outer(content):
    """Check the opening sections: background, expectation, settings."""
    marks = [
        "Background and Expectation // 实验背景和预期",
        "Background // 背景",
        "Expectation // 预期",
        "AB-test settings // 实验配置",
        "Guardrail Metrics Review // 护栏指标速览",
    ]
    at = [content.find(">" + x + "<") for x in marks]
    require(-1 not in at and at == sorted(at), "开头标题缺失或顺序错误，应与骨架一致")
    background, expectation, settings = (
        content[a:b] for a, b in zip(at[1:], at[2:])
    )

    def blocks(s):
        s = re.sub(r"<blockquote\b[^>]*>.*?</blockquote>", "<quote/>", s, flags=re.S)
        s = re.sub(r"<table\b[^>]*>.*?</table>", "<grid/>", s, flags=re.S)
        s = re.sub(r"<h[12]\b[^>]*>.*", "", s, flags=re.S)
        return re.findall(r"<(quote|grid|p|ul|ol|sheet)\b", s)

    def quotes(s):
        return re.findall(r"<blockquote\b[^>]*>(.*?)</blockquote>", s, flags=re.S)

    for name, part, want in [
        ("背景", background, ["quote"]),
        ("预期", expectation, ["quote", "grid"]),
        ("实验配置", settings, ["quote", "quote", "grid"]),
    ]:
        require(blocks(part) == want, name + "应依次为引用框和表格，不写散段落")
        require(re.match(r"\s*<p\b[^>]*><b>", quotes(part)[0]), name + "首段应为加粗判断")
    for name, part in [("背景", background), ("预期", expectation)]:
        require(quotes(part)[0].count("<li") >= 2, name + "缺编号论点")
    require("？</b>" in quotes(expectation)[0], "预期应写成要回答的问题")
    for text in ["//核心指标", "//过程指标", "//护栏指标"]:
        require(text in expectation, "指标表缺 " + text)
    items = re.findall(r"<li\b[^>]*><b>(.*?)：?</b>", quotes(settings)[1])
    require(
        items == ["取数周期", "实验单位", "分流时机", "生效范围", "实验判断"],
        "实验配置应为固定五项",
    )
    require("策略差异" in settings, "缺策略差异表")


GREEN, RED, GRAY = "rgba(183,237,177,0.8)", "rgb(251,191,188)", "rgba(222,224,227,0.8)"
NAMES = {GREEN: "绿", "light-green": "绿", RED: "红", "light-red": "红", GRAY: "灰", "light-gray": "灰"}


def marks(content, rows):
    """Every tested change in the body carries a background.

    Significant: green up, red down. Not significant or 线索: gray. rows: cup.csv rows.
    Interval bounds are skipped. One-decimal numbers may round from another metric,
    so they are never matched. Returns signed numbers that cup.csv cannot settle,
    to be judged by hand.
    """
    start = content.find("护栏指标速览<")
    require(start >= 0, "找不到护栏指标速览，无法定位正文")
    end = re.search(r"<h1\b[^>]*>附件", content)
    body = content[start : end.start() if end else len(content)]
    want = {}
    for r in rows:
        if not r["p"]:
            continue
        sig = float(r["p"]) < 0.05 and "线索" not in (r.get("备注") or "")
        texts = {f"{float(r['绝对差']) * 100:+.{n}f}pp" for n in (2, 3)}
        if r["相对差"]:
            texts.add(f"{float(r['相对差']):+.2%}")
        for t in texts:
            want.setdefault(t, set()).add(("绿" if t[0] == "+" else "红") if sig else "灰")
    wrong, manual, colour, seen = [], [], None, ""
    for token in re.split(r"(<[^>]+>)", body):
        if token.startswith("<"):
            if token.startswith("<span"):
                m = re.search(r'background-color="([^"]+)"', token)
                colour = NAMES.get(m[1].replace(" ", ""), "其他色") if m else None
            elif token == "</span>":
                colour = None
            elif re.match(r"</?(p|li|td|h[1-6])\b", token):
                seen = ""
            continue
        for m in re.finditer(r"[+-]\d[\d,]*(?:\.\d+)?(?:%|pp)", token):
            n, before = m[0], (seen + token[: m.start()])[-12:]
            if not colour and re.search(r"(区间|上界|下界|稳定在|至|预期的?|\d(?:%|pp) 和) ?[^，。；]{0,4}$", before):
                continue
            expected = want.get(n, set())
            if colour not in (None, "灰", "绿" if n[0] == "+" else "红"):
                wrong.append(f"{n} 底色与方向不符")
            elif len(expected) == 1 and colour not in expected:
                wrong.append(f"{n} 应标{next(iter(expected))}，现为{colour or '未标'}")
            elif len(expected) != 1:
                manual.append(f"{n}（{colour or '未标'}）")
        seen += token
    require(not wrong, "正文底色：" + "；".join(wrong))
    return manual


def tables(content):
    """Each numbered point in the analysis chapters is followed by its own table."""
    start = content.find("Insights // 核心发现<")
    end = content.find("Suggestions // 建议<")
    require(0 <= start < end, "找不到核心发现或建议")
    body = re.sub(r"<table\b.*?</table>", "<grid/>", content[start:end], flags=re.S)
    body = body[body.find("<h2") :]
    missing, title, depth = [], None, 0
    for m in re.finditer(r"<(h2|ol|/ol|sheet|grid|li)\b[^>]*>(?:<b>(.*?)</b>)?", body, flags=re.S):
        tag = m[1]
        depth += (tag == "ol") - (tag == "/ol")
        if tag in ("sheet", "grid"):
            title = None
        elif tag == "h2" or (tag == "li" and depth == 1):
            if title:
                missing.append(title)
            title = re.sub(r"<[^>]+>", "", m[2] or "") if tag == "li" else None
    if title:
        missing.append(title)
    require(not missing, "论点下没有结果表：" + "；".join(missing))


def html(text):
    require(
        "<polygon" not in text
        and not re.search(r'<path[^>]*fill="(?!none|transparent)', text),
        "不应包含阴影面积图",
    )
    dots = re.findall(r"<circle\b", text)
    bars = re.findall(r'<path class="bar" d="([^"]+)"', text)
    require("html-box-height-mode" in text and "<polyline" in text, "需要 HTML 折线图")
    require(
        bars
        and len(bars) == len(dots)
        and all(x.count("h") == 2 and "V" in x for x in bars),
        "缺点位或误差线端帽",
    )
    require("阴影为" not in text and "95%" in text, "区间说明错误")
    return len(bars)


def charts(path):
    """Check every trend block in a Feishu export; return bars per block."""
    doc = document(path)
    blocks = doc["reference_map"]["html5-block"]
    refs = re.findall(r'<html5-block[^>]*data-ref="([^"]+)"', doc["content"])
    require(refs and "阴影为" not in doc["content"], "趋势块或读图说明缺失")
    out = []
    for ref in refs:
        v = blocks[ref]
        text = v.get("data") or (Path(path).parent / v["path"].lstrip("@")).read_text()
        out.append((ref, html(text)))
    return out


def verify_sheet(c, m, expected=None):
    require(not c.get("has_more"), "读取被截断")
    cells = c["ranges"][0]["cells"]
    require(cells and all(len(row) == 8 for row in cells), "检验表应有八列")
    header = [x.get("value") for x in cells[0]]
    classic = [*STYLE["columns"][:6], "P值（CUPED／经典）", STYLE["columns"][7]]
    require(header in (STYLE["columns"], classic), "列名错误")
    require(
        m["frozen_rows"] == 1
        and [x["width"] for x in m["column_widths"]]
        == [x["size"] for x in STYLE["widths"]],
        "冻结或宽度不符",
    )
    if expected:
        require(len(cells) == len(expected["values"]), "行数不符")
    starts = []
    for i, row in enumerate(cells):
        if i and row[0].get("value"):
            starts.append(i + 1)
        if expected:
            for j, value in enumerate(expected["values"][i]):
                actual = row[j].get("value")
                if value == "" and not actual:
                    continue
                if isinstance(value, (int, float)):
                    fmt = row[j]["cell_styles"].get("number_format", "")
                    if "%" in fmt:
                        target = f"{value:.2%}"
                    elif "$" in fmt:
                        target = ("-" if value < 0 else "") + f"${abs(value):.2f}"
                    elif fmt == "#,##0":
                        target = f"{value:,.0f}"
                    else:
                        target = f"{value:.4f}" if fmt == "0.0000" else f"{value:.2f}"
                    require(
                        str(actual) == target or actual == value,
                        f"第{i + 1}行第{j + 1}列与底稿不符",
                    )
                else:
                    require(value == actual, f"第{i + 1}行第{j + 1}列标签或判断不符")
        if i:
            p = row[6].get("value")
            sig = row[7].get("value")
            if p not in (None, "", "—"):
                if expected:
                    v = expected["values"][i][6]
                    require(v not in (None, "", "—"), "P 值缺失")
                    if isinstance(v, str):
                        require(p == v, "P 值错误")
                    else:
                        require(abs(float(p) - v) <= 0.0000501, "P 值错误")
                    p = v
                if str(p) != "0.0500" or expected:
                    require(
                        sig
                        == (
                            "显著"
                            if str(p).startswith("<")
                            or float(str(p).lstrip(">")) < 0.05
                            else "不显著"
                        ),
                        "显著性冲突",
                    )
            else:
                require(sig in [None, "", "无法检验", "描述性"], "无 P 值不能判显著")
        for j, cell in enumerate(row):
            st = cell["cell_styles"]
            pref = STYLE["body" if i else "header"].copy()
            if i and 2 <= j <= 6:
                pref["horizontal_alignment"] = "right"
            if i and sig == "显著" and j in [4, 5]:
                pref.update(
                    STYLE["negative" if "-" in str(row[4]["value"]) else "positive"]
                )
            for k, v in pref.items():
                value = st.get(k, "#FFFFFF" if k == "background_color" else None)
                require(
                    str(value).lower() == str(v).lower(),
                    f"第{i + 1}行 第{j + 1}列 {k} 不符",
                )
            require(
                not cell.get("isColTruncated") and not cell.get("isRowTruncated"),
                "单元格截断",
            )
    merges = [
        f"A{x}:A{y - 1}"
        for x, y in zip(starts, starts[1:] + [len(cells) + 1])
        if y - x > 1
    ]
    require(
        starts
        and starts[0] == 2
        and sorted(merges) == sorted(r["range"] for r in m["merged_cells"]),
        "分组或合并错误",
    )


if __name__ == "__main__":
    kind, *paths = sys.argv[1:]
    if kind == "structure":
        print("核对业务题名变化", compare(*map(document, paths)))
    elif kind == "sheet":
        verify_sheet(
            *(json.loads(Path(x).read_text())["data"] for x in paths[:2]),
            json.loads(Path(paths[2]).read_text()) if len(paths) > 2 else None,
        )
    elif kind == "charts":
        for ref, n in charts(paths[0]):
            print(ref, n)
    elif kind == "outer":
        raw = Path(paths[0]).read_text()
        outer(document(paths[0])["content"] if raw.lstrip().startswith("{") else raw)
    elif kind == "tables":
        raw = Path(paths[0]).read_text()
        tables(document(paths[0])["content"] if raw.lstrip().startswith("{") else raw)
    elif kind == "marks":
        raw = Path(paths[0]).read_text()
        body = document(paths[0])["content"] if raw.lstrip().startswith("{") else raw
        with open(paths[1], encoding="utf-8-sig") as f:
            print("cup.csv 里没有，需人工核对", marks(body, list(csv.DictReader(f))))
    elif kind == "html":
        print(html(Path(paths[0]).read_text()))
    else:
        raise SystemExit("structure|outer|tables|marks|sheet|charts|html")
    print("PASS")
