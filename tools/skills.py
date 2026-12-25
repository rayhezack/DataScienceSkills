"""仓库管理：检查所有 skill，或把本地 skill 的改动同步进来。不提交，不推送。

python3 tools/skills.py check                       结构、清单、链接、内部信息，CI 每次推送都跑
python3 tools/skills.py sync <skill 名> <本地目录>   只复制两边相同的文件；KEEP 里的是公开版措辞，列出来手工合并
"""
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / ".agents/skills"
# 公开版和本地版写法不同的文件：样例换成了虚构业务，路径和工具改成了通用说法。
KEEP = {
    "ray-prd-writing": {"SKILL.md", "agents/openai.yaml", "references/doc-skeleton.xml", "references/flow-spec-example.json",
                        "references/flowchart-board.md", "references/interaction-spec.md", "references/quality-gates.md",
                        "references/writing-guide.md"},
    "ray-data-analysis-report": {"references/indicator-interpretation.md", "references/ray-argument-patterns.md"},
    "decision-cards": set(),   # 这两个本地版和公开版完全一样
    "version-overview": set(),
}
PRIVATE = re.compile(r"(?i:(?:feishu\.cn|larksuite\.com)/(?:docx|wiki|base|sheets)/\w)"
                     r"|/Users/\w"
                     r"|\b(?=\w*\d)(?=\w*[a-z])(?=\w*[A-Z])[A-Za-z0-9]{27}\b"  # 飞书文档 token
                     r"|\bou_[0-9a-f]{16,}|\bLTAI\w{12,}|\bgh[pousr]_\w{30,}|\bsk-[\w-]{20,}")
# 不能出现的内部名称，只存小写后 sha256 的前 16 位，避免名称本身写进公开仓库。
SECRET_WORDS = {"359ee8d482d3cac0", "da6b6f641eb51874", "c2d64a5b584d35d7"}
SKIP = {".DS_Store", "__pycache__", ".git", ".gitignore"}


def files(root):
    return sorted(p for p in root.rglob("*") if p.is_file() and not SKIP & set(p.relative_to(root).parts))


def leaks(root):
    bad = []
    for p in files(root):
        text = p.read_text(errors="ignore")
        named = f"{p.relative_to(root).as_posix()}\n{text}"
        words = {w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+", named)}
        words |= set(re.findall(r"(?=\b([a-z]+[_.][a-z]+))", named.lower()))
        found = [m[0] for m in PRIVATE.finditer(text)]
        found += sorted(w for w in words if hashlib.sha256(w.encode()).hexdigest()[:16] in SECRET_WORDS)
        if SKILLS in p.parents:  # README 要写本地路径，skill 里不能写死
            found += re.findall(r"~/\.(?:claude|codex)/", text)
        bad += [f"{p.relative_to(ROOT)}：疑似内部信息 {x}" for x in found]
    return bad


def check():
    bad, names = leaks(ROOT), sorted(p.name for p in SKILLS.iterdir() if p.is_dir())
    plugins = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())["plugins"]
    listed = sorted(Path(s).name for p in plugins for s in p["skills"])
    if listed != names:
        bad.append(f"marketplace.json 应当每个 skill 恰好列一次：目录 {names}，清单 {listed}")
    readme = (ROOT / "README.md").read_text()
    for name in names:
        head = (SKILLS / name / "SKILL.md").read_text().split("---")[1]
        if not re.search(rf"^name: {re.escape(name)}$", head, re.M) or not re.search(r"^description: \S", head, re.M):
            bad.append(f"{name}：SKILL.md 开头的 name 要和目录同名，并且要有 description")
        if not (SKILLS / name / "agents/openai.yaml").exists():
            bad.append(f"{name}：缺 agents/openai.yaml")
        if f"`{name}`" not in readme:
            bad.append(f"{name}：README 没有列出")
        for md in (SKILLS / name).rglob("*.md"):
            for link in re.findall(r"\]\(([^)#\s]+)", md.read_text()):
                # 参考文件里的链接有的相对自己，有的相对 skill 根目录，两种都认
                if "://" not in link and not any((d / link).exists() for d in (md.parent, SKILLS / name)):
                    bad.append(f"{md.relative_to(ROOT)}：链接失效 {link}")
    print("\n".join(bad) or f"{len(names)} 个 skill 检查通过")
    return bool(bad)


def sync(name, src):
    if name not in KEEP:
        raise SystemExit(f"只支持 {'、'.join(KEEP)}；其他 skill 在仓库里直接改")
    src, out = Path(src).expanduser().resolve(), SKILLS / name
    if not (src / "SKILL.md").exists():
        raise SystemExit(f"不是 skill 目录：{src}")
    local = {p.relative_to(src).as_posix() for p in files(src)}
    for rel in sorted(local - KEEP[name]):
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        if not (out / rel).exists() or (out / rel).read_bytes() != (src / rel).read_bytes():
            shutil.copyfile(src / rel, out / rel)
            print("已复制：", rel)
    print("手工合并（对照本地版改，保留公开措辞）：", "、".join(sorted(local & KEEP[name])))
    gone = {p.relative_to(out).as_posix() for p in files(out)} - local - KEEP[name]
    if gone:
        print("本地已没有，确认后自行删除：", "、".join(sorted(gone)))
    return check()


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        sys.exit(check())
    if len(sys.argv) == 4 and sys.argv[1] == "sync":
        sys.exit(sync(*sys.argv[2:]))
    sys.exit(__doc__)
