"""把趋势图渲染成飞书 HTML 块。
用法：python3 render_block.py trend spec.json out.html        样例：assets/examples/trend.json
也可 import：trend(spec) 返回完整 HTML 字符串。"""
import html, json, sys

E = lambda s: html.escape(str(s), quote=True)
HEAD = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="use-iframe" content="true"><meta name="html-box-height-mode" content="auto"><meta name="description" content="%s"><title>%s</title><style>*{box-sizing:border-box}body{margin:0;padding:6px 2px;width:100%%;background:#fff;color:#1f2937;font:13px/1.5 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}%s</style></head><body>'''

TREND_CSS = '''
h3{font-size:15px;margin:2px 4px 6px}.leg{display:flex;flex-wrap:wrap;gap:4px 18px;margin:0 4px 4px;font-size:13px}.leg i{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}
svg{width:100%;display:block}svg text{font-size:12px;fill:#646a73}.v{font-weight:600}.hit{fill:transparent;cursor:crosshair;outline:none}.g{stroke:#8f959e;stroke-width:1;opacity:0}.dot{stroke:#fff;stroke-width:1.5}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:5px 6px;border-top:1px solid #eceef0;font-weight:400}th{color:#646a73;font-size:12px}td:nth-child(2){font-weight:600}
@media(max-width:600px){svg text{font-size:20px}.v{display:none}}'''

def trend(spec):
    """spec: {title, x:[...], unit:'%', series:[{name, color, values, info:[每期的补充说明]}], events:[{after:2, label}], info_head, note}
    events.after 表示事件发生在第几个点之后（从 0 数）。series 的值为 None 时断开。"""
    X, S = spec['x'], spec['series']; u = spec.get('unit', ''); d = spec.get('digits', 1)
    fmt = lambda v: '—' if v is None else (f'${v:,.{d}f}' if u == '$' else f'{v:,.{d}f}{u}')
    W, H, L, R, T, B = 820, 330, 48, 28, 26, 34; vals = [v for s in S for v in s['values'] if v is not None]
    for s in S: assert len(s['values']) == len(X), s['name']
    lo = min(0, min(vals)); raw = (max(vals) - lo) / 5; mag = 10 ** __import__('math').floor(__import__('math').log10(raw)); step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    lo = -step * __import__('math').ceil(-lo / step); hi = step * __import__('math').ceil(max(vals) * 1.04 / step)
    px = lambda i: L + 34 + i * (W - L - R - 68) / max(1, len(X) - 1); py = lambda v: T + (hi - v) / (hi - lo) * (H - T - B)
    o = ''; v = lo
    while v <= hi + step / 1e6:
        o += f'<line x1="{L}" x2="{W-R}" y1="{py(v):.1f}" y2="{py(v):.1f}" stroke="{"#c9cdd4" if abs(v) < step/1e6 else "#eceef0"}"/><text x="{L-8}" y="{py(v)+4:.1f}" text-anchor="end">{fmt(v) if step < 1 else fmt(v).replace("."+"0"*d, "") if d else fmt(v)}</text>'; v += step
    every = max(1, -(-len(X) // 8))
    for i, x in enumerate(X):
        if i % every == 0 or i == len(X) - 1: o += f'<text x="{px(i):.1f}" y="{H-10}" text-anchor="middle">{E(x)}</text>'
    for e in spec.get('events', []):
        ex = (px(e['after']) + px(e['after'] + 1)) / 2; o += f'<line x1="{ex:.1f}" x2="{ex:.1f}" y1="{T-10}" y2="{H-B}" stroke="#8f959e" stroke-dasharray="4 4"/><text x="{ex+6:.1f}" y="{T-1}">{E(e["label"])}</text>'
    o += ''.join(f'<line class="g" x1="{px(i):.1f}" x2="{px(i):.1f}" y1="{T}" y2="{H-B}"/>' for i in range(len(X)))
    for s in S:
        seg = []; 
        for i, v in enumerate(s['values'] + [None]):
            if v is None:
                if len(seg) > 1: o += f'<polyline fill="none" stroke="{s["color"]}" stroke-width="2.2" stroke-linejoin="round" points="{" ".join(seg)}"/>'
                seg = []
            else: seg.append(f'{px(i):.1f},{py(v):.1f}')
        o += ''.join(f'<circle class="dot" cx="{px(i):.1f}" cy="{py(v):.1f}" r="4" fill="{s["color"]}"/>' for i, v in enumerate(s['values']) if v is not None)
    if len(X) <= 8:  # 点少时直接标数；同一期靠得近的，上面的标在上方，下面的标在下方，中间的留给悬停
        for i in range(len(X)):
            q = sorted(((py(s['values'][i]), s) for s in S if s['values'][i] is not None), key=lambda z: z[0]); used = []
            for j, (y, s) in enumerate(q):
                near_up = j and y - q[j-1][0] < 30; near_dn = j < len(q) - 1 and q[j+1][0] - y < 30
                if near_up and near_dn: continue
                ty = y + 19 if near_up else y - 10
                if any(abs(ty - z) < 13 for z in used): continue
                used.append(ty); o += f'<text class="v" x="{px(i):.1f}" y="{ty:.1f}" text-anchor="middle" style="fill:{s["color"]}">{fmt(s["values"][i])}</text>'
    bw = (px(1) - px(0)) if len(X) > 1 else W
    o += ''.join(f'<rect class="hit" tabindex="0" role="img" aria-label="{E(x)}：{E("；".join(s["name"]+" "+fmt(s["values"][i]) for s in S))}" x="{px(i)-bw/2:.1f}" y="{T}" width="{bw:.1f}" height="{H-T-B}"/>' for i, x in enumerate(X))
    ih = spec.get('info_head'); data = [[[fmt(s['values'][i]), (s.get('info') or [''] * len(X))[i]] for s in S] for i in range(len(X))]; last = len(X) - 1
    tb = f'<table><thead><tr><th id="when"></th><th>{E(spec.get("value_head", "数值"))}</th>{f"<th>{E(ih)}</th>" if ih else ""}</tr></thead><tbody>' + ''.join(f'<tr><td><i style="display:inline-block;width:10px;height:10px;border-radius:50%;background:{s["color"]};margin-right:6px"></i>{E(s["name"])}</td><td></td>{"<td></td>" if ih else ""}</tr>' for s in S) + '</tbody></table>'
    leg = ''.join(f'<span><i style="background:{s["color"]}"></i>{E(s["name"])}</span>' for s in S)
    return (HEAD % (E(spec['title'] + '；' + '；'.join(f'{s["name"]} {fmt(next(v for v in s["values"] if v is not None))}→{fmt(next(v for v in reversed(s["values"]) if v is not None))}' for s in S)), E(spec['title']), TREND_CSS)
            + f'<h3>{E(spec["title"])}</h3><div class="leg">{leg}</div><svg viewBox="0 0 {W} {H}">{o}</svg>{tb}'
            + (f'<div style="color:#646a73;font-size:12px;margin:6px 4px 0">{E(spec["note"])}</div>' if spec.get('note') else '')
            + f'<script>var D={json.dumps(data, ensure_ascii=False).replace("</", "<"+chr(92)+"/")},X={json.dumps(X, ensure_ascii=False).replace("</", "<"+chr(92)+"/")},G=document.querySelectorAll(".g"),R=document.querySelectorAll("tbody tr");function show(i){{G.forEach(function(g,k){{g.style.opacity=k===i?1:0}});document.getElementById("when").textContent=X[i];R.forEach(function(r,k){{r.cells[1].textContent=D[i][k][0];if(r.cells[2])r.cells[2].textContent=D[i][k][1]}})}}document.querySelectorAll(".hit").forEach(function(h,i){{["pointerenter","focus","click"].forEach(function(e){{h.addEventListener(e,function(){{show(i)}})}})}});show({last})</script></body></html>')

if __name__ == '__main__':
    kind, src, out = sys.argv[1:4]
    h = {'trend': trend}[kind](json.load(open(src, encoding='utf-8')))
    assert len(h.encode()) < 500_000, '超过飞书 HTML 块 500KB 上限'
    open(out, 'w', encoding='utf-8').write(h); print(out, len(h.encode()), 'bytes')
