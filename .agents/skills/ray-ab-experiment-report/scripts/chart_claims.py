"""Check exported chart panels against a predeclared argument plan."""
import json
import re
import sys
from html import unescape
from pathlib import Path
from xml.etree import ElementTree as ET
from verify import document, html
from evidence import require

def check(path, plan):
    doc = document(path)
    root = ET.fromstring("<root>" + doc["content"] + "</root>")
    blocks = doc["reference_map"]["html5-block"]
    parents = {child: parent for parent in root.iter() for child in parent}
    section = previous = ""
    count = 0
    for node in root.iter():
        if node.tag in ("h1", "h2", "h3"):
            section = "".join(node.itertext()).strip()
            previous = ""
        if node.tag in ("li", "p"):
            previous = "".join(node.itertext()).strip()
        if node.tag != "html5-block":
            continue
        require(count < len(plan), "多出未绑定论点的趋势图")
        title, anchor, labels = plan[count]
        parent = parents[node]
        claim = "".join(parent.itertext()) if parent.tag in ("li","p") else previous
        require(title == section and anchor and anchor in claim, f"图{count+1}位置与论点不符，预期 {title} / {anchor}")
        block = blocks[node.attrib["data-ref"]]
        source = block.get("data") or (Path(path).parent / block["path"].lstrip("@")).read_text()
        html(source)
        actual = [unescape(x).strip() for x in re.findall(r"<h3[^>]*>([^<]+)", source)]
        require(labels and actual == labels, f"{title} / {anchor} 指标错配，预期 {labels}，实际 {actual}")
        count += 1
    require(count == len(plan) and count, "缺少计划中的趋势图")
    return count

if __name__ == "__main__":
    print("PASS", check(sys.argv[1], json.loads(Path(sys.argv[2]).read_text())))
