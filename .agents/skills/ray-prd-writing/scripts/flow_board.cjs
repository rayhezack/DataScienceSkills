// Build a native Feishu board (whiteboard DSL v2, dagre layout) from a small spec.
// Usage: node flow_board.cjs spec.json diagram.json
//
// spec.json:
// {
//   "rankdir": "LR",                       // optional, LR (default) or TB
//   "nodes": [
//     {"id": "p1", "text": "路径 ①\nPricing → Buy Now", "kind": "entry"},
//     {"id": "d1", "text": "1 点返回\n符合条件？", "kind": "check", "shape": "diamond", "width": 200},
//     ...
//   ],
//   "edges": [["p1", "d1", "X / 蒙层"], ...]  // [from, to, label]; every id must exist in nodes
// }
//
// kind: entry (线上入口, gray) | step (本期改动步骤, blue) | check (判断/复核, orange)
//       | ok (成功终态, green) | stop (失败/过期/失效, red) | online (沿用线上, white)
// shape: rect (default) | diamond | ellipse
const fs = require("fs");
const [specPath, outPath = "diagram.json"] = process.argv.slice(2);
if (!specPath) { console.error("usage: node flow_board.cjs spec.json diagram.json"); process.exit(1); }
const spec = JSON.parse(fs.readFileSync(specPath, "utf8"));

const STYLE = {
  entry:  { fillColor: "#F2F3F5", borderColor: "#8F959E", textColor: "#1F2329" },
  step:   { fillColor: "#E1EAFF", borderColor: "#3370FF", textColor: "#1F2329" },
  check:  { fillColor: "#FFF5EB", borderColor: "#FF8800", textColor: "#1F2329" },
  ok:     { fillColor: "#E4F7E9", borderColor: "#34C724", textColor: "#1F2329" },
  stop:   { fillColor: "#FDE2E2", borderColor: "#F54A45", textColor: "#1F2329" },
  online: { fillColor: "#FFFFFF", borderColor: "#BBBFC4", textColor: "#646A73" },
};

const ids = new Set();
const children = spec.nodes.map((n) => {
  if (!STYLE[n.kind || "step"]) throw new Error(`unknown kind ${n.kind} on ${n.id}`);
  ids.add(n.id);
  const shape = n.shape || "rect";
  return {
    type: shape, id: n.id, text: n.text,
    width: n.width || 180,
    height: shape === "diamond" ? (n.height || 110) : "fit-content",
    borderWidth: 2, ...(shape === "rect" ? { borderRadius: 8 } : {}),
    fontSize: 14, padding: [10, 12], textAlign: "center",
    ...STYLE[n.kind || "step"],
  };
});
for (const [a, b] of spec.edges) {
  if (!ids.has(a) || !ids.has(b)) throw new Error(`edge ${a} -> ${b} references a missing node`);
}
const longest = Math.max(0, ...spec.edges.map((e) => (e[2] || "").length));
const doc = { version: 2, nodes: [{
  type: "frame", id: "root", x: 0, y: 0, layout: "dagre",
  width: "fit-content", height: "fit-content", padding: 40,
  fillColor: "#FFFFFF", borderColor: "#FFFFFF", borderWidth: 0,
  layoutOptions: {
    rankdir: spec.rankdir || "LR", nodesep: 50,
    ranksep: Math.min(220, Math.max(100, longest * 12)), edges: spec.edges,
  },
  children,
}]};
fs.writeFileSync(outPath, JSON.stringify(doc, null, 2));
console.log(`wrote ${outPath}: ${children.length} nodes, ${spec.edges.length} edges`);
