"""One gate for a report: structure, tables, colours, wording, repeats, charts.

Usage: check.py 稿件 cup.csv [--ref 参考报告.json] [--text 冷读稿.txt]
稿件 is a local XML draft or a Feishu docs +fetch JSON export. Exit 1 on any problem.
"""

import argparse
import collections
import csv
import difflib
import re
import sys
from html import unescape
from pathlib import Path

import lint_text
import verify

BLOCK = r"<(h1|blockquote|table|sheet|html5-block|img|ol|ul)\b"


def load(path):
    raw = Path(path).read_text()
    if raw.lstrip().startswith("{"):
        return verify.document(path)["content"], True
    return raw, False


def repeats(content, limit=2):
    """Tested changes (coloured numbers) used more than `limit` times in the body."""
    body = re.split(r"<h1\b[^>]*>附件", content)[0]
    seen = collections.Counter(
        re.findall(r"<span background-color=[^>]*>([+-]\d[\d.,]*(?:%|pp))</span>", body)
    )
    return [f"{n} 出现 {k} 次，只留护栏或核心命题表和论点两处" for n, k in seen.items() if k > limit]


def outline(content):
    """Block sequence before the first analysis chapter."""
    at = content.find("Insights // 核心发现<")
    stop = content.find("<h2", at)
    body = re.sub(r"<(table|blockquote)\b.*?</\1>", r"<\1>", content[:stop], flags=re.S)
    return re.findall(BLOCK, body)


def plain(content):
    """Readable text for a cold reader; tables and charts become markers."""
    s = re.sub(r"<sheet\b[^>]*>(?:</sheet>)?", "\n[表]\n", content)
    s = re.sub(r'<html5-block\b[^>]*?(?:alt="([^"]*)")?[^>]*>(?:</html5-block>)?', r"\n[趋势图 \1]\n", s)
    s = re.sub(r"<img\b[^>]*>", "\n[截图]\n", s)
    s = re.sub(r'<li\b[^>]*seq="(\d+)"[^>]*>', r"\n\1. ", s)
    s = re.sub(r"<li\b[^>]*>", "\n- ", s)
    s = re.sub(r"</p>\s*</t[dh]>|</t[dh]>", " | ", s)
    s = re.sub(r"</(?:p|li|tr|h[1-6])>|<h[1-6]\b[^>]*>", "\n", s)
    return re.sub(r"\s*\n\s*", "\n", unescape(re.sub(r"<[^>]+>", "", s))).strip() + "\n"


def check(content, rows):
    """Return (problems, numbers to judge by hand)."""
    problems, manual = [], []
    for step in (verify.outer, verify.tables):
        try:
            step(content)
        except ValueError as e:
            problems.append(str(e))
    try:
        manual = verify.marks(content, rows)
    except ValueError as e:
        problems.append(str(e))
    problems += [f"{why}｜{hit}｜{where}" for why, hit, where in lint_text.lint(content)]
    return problems + repeats(content), manual


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("draft")
    a.add_argument("cup")
    a.add_argument("--ref")
    a.add_argument("--text")
    a = a.parse_args()
    content, exported = load(a.draft)
    with open(a.cup, encoding="utf-8-sig") as f:
        problems, manual = check(content, list(csv.DictReader(f)))
    if exported and "<html5-block" in content:
        try:
            verify.charts(a.draft)
        except ValueError as e:
            problems.append(str(e))
    if a.ref:
        x, y = outline(load(a.ref)[0]), outline(content)
        for tag, i, j, k, m in difflib.SequenceMatcher(None, x, y).get_opcodes():
            if tag != "equal":
                print(f"人工核对｜与参考报告不同：参考 {x[i:j] or '无'}，本稿 {y[k:m] or '无'}")
    if "截图待补" in content or "<img" not in content:
        print("人工核对｜没有界面截图或仍有待补，交付时向用户要")
    for n in manual:
        print(f"人工核对｜cup.csv 里没有：{n}")
    if a.text:
        Path(a.text).write_text(plain(content))
    for p in problems:
        print(f"问题｜{p}")
    print(f"{len(problems)} 处问题" if problems else "PASS")
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
