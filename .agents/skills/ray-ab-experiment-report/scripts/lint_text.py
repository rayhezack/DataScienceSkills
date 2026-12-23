"""Flag wording in a report draft (markdown or Feishu XML) that a pattern can catch.

Usage: lint_text.py draft.md   Exit 1 when anything is found; judge each hit.
"""

import re
import sys
from html import unescape
from pathlib import Path

NUM = r"[$]?\d[\d,.]*\s*(?:%|pp|美元)"
RULES = [
    (rf"(?:下降|上升|增长|提升|降低|减少|增加|升高|降幅|增幅|低|高)(?:了|约|为|至多)*\s*{NUM}", "变化量写成“指标 ±数字”"),
    (r"每(?:万|千|百)(?:名|人|个)", "用率或人均，不做每万人换算"),
    (r"\bP\s*(?:值)?\s*[=<>＝＜＞]\s*0?\.\d+", "正文不写 P 值，留给表"),
    (r"没有(?:效果|影响|变化)|基本持平|无影响", "写“不显著”，再用累计趋势和区间说明"),
    (r"次日起|触发后(?!第)|见上表|能确认[^，。；]{0,12}变化|区间宽度|分[两三四]段", "冗余：用整体指标，验证细节留底稿，表跟着论点放"),
    (r"(?:接下来|最后|下面)(?:再|要)?看", "过场句，论点之间靠标题衔接"),
    (r"(?:未|没有|没|均未|都未)检出", "写“不显著”"),
    (r"分别(?:显著)?(?:下降|上升|提升|增长)", "逐项写组别、指标和带符号变化"),
]
SKIP = r"^>|^#"
MARK = r"\[(?:见上)?(?:表|趋势图|截图)[^\]]*\]"
JARGON = r"点估计|标准误|\bMDE\b|\bITT\b|最坏情形|对数|效应量|检出力|统计功效|cohort|多重比较|delta 法"
LIMIT = 200  # body characters without title; 150 is the target


def units(text):
    """Return paragraph-sized pieces, dropping quoted notes and tables."""
    if re.search(r"<(?:li|p|h[1-6])\b", text) and "</" in text and "<h" in text:
        text = re.sub(r"<(blockquote|table)\b.*?</\1>", "\n", text, flags=re.S)
        text = re.sub(r"</(?:li|p|h[1-6])>|<(?:ol|ul)[^>]*>", "\n", text)
    text = unescape(re.sub(r"</?(?!b>)[a-zA-Z][^>]*>", "", text))
    text = re.sub(r"</b>\s*<b>", "", text)
    return [x.strip() for x in text.splitlines() if x.strip()]


def lint(text):
    found = []
    plain = unescape(re.sub(r"<[^>]+>", "", text))
    for line in plain.splitlines():
        found += [("统计术语，换成业务的话", m.group(0), line.strip()[:40]) for m in re.finditer(JARGON, line)]
    for unit in units(text):
        if re.search(SKIP, unit):
            continue
        body = re.sub(MARK, "", unit).strip()
        for pattern, why in RULES:
            if "P 值" in why and re.search("口径说明|SRM", unit):
                continue
            found += [(why, m.group(0), unit[:40]) for m in re.finditer(pattern, unit)]
        if not unit.startswith("|") and (m := re.match(r"(?:\d+\.|[a-z]\.)\s*(?:<b>|\*\*).+?(?:</b>|\*\*)(.+)", body)):
            if len(m.group(1)) > LIMIT:
                found.append((f"论点正文 {len(m.group(1))} 字，删到 150 字左右", "", unit[:40]))
        for title in re.findall(r"^(?:\d+\.|[a-z]\.|-)?\s*(?:<b>|\*\*)(.+?)(?:</b>|\*\*)(?=.)", unit):
            if not title.endswith("："):
                found.append(("论点标题以“：”收尾", title[-12:], unit[:40]))
    clauses = {}
    for unit in units(text):
        if not re.search(SKIP + r"|^\|", unit):
            for clause in re.split(r"[，。；：]", re.sub(r"[-+]?[$]?\d[\d,.]*\s*(?:%|pp)?", "#", unit)):
                if len(clause.strip()) >= 12:
                    clauses.setdefault(clause.strip(), []).append(unit[:40])
    found += [("同一句话套用多次，合并成一条或换成各自的含义", c[:24], w[0]) for c, w in clauses.items() if len(w) > 2]
    if "不显著" in plain and "累计" not in plain:
        found.append(("写了不显著，却没有用累计趋势支撑", "", ""))
    seen = set()
    for mark in re.findall(r"\[(?:趋势图|截图)[^\]]*\]", text):
        if mark in seen:
            found.append(("同一张图只放一次，再引用写“见上图”", mark, ""))
        seen.add(mark)
    return found


if __name__ == "__main__":
    hits = lint(Path(sys.argv[1]).read_text())
    for why, hit, where in hits:
        print(f"{why}｜{hit}｜{where}")
    print(f"{len(hits)} 处")
    sys.exit(bool(hits))
