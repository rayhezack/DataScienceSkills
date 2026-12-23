"""Input contains pointwise contrasts, never infer CIs from the final p-value."""

import math
from html import escape
from string import Template
from datetime import date
from evidence import ASSETS, require


def chart(title, unit, series, dates):
    rows = []
    for arm, points in series.items():
        require(list(points) == dates, f"{arm} 日期与其他组不一致")
        for v, low, high in points.values():
            require(
                all(math.isfinite(x) for x in (v, low, high)) and low <= v <= high,
                "非法置信区间",
            )
            rows.append((low, high))
    lo, hi = min([0] + [v for v, _ in rows]), max([0] + [v for _, v in rows])
    target = (hi - lo) / 5 or 0.01
    base = 10 ** math.floor(math.log10(target))
    step = next(
        a * base for a in [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10] if a * base >= target
    )
    low, high = math.floor(lo / step), math.ceil(hi / step)
    if low == high:
        low, high = -1, 1

    def y(v):
        return 14 + 155 * (high - v / step) / (high - low)

    dx = 316 / max(1, len(dates) - 1)
    cap = min(4, dx * 0.33)
    panels = ""
    for g, (arm, points) in enumerate(series.items(), 1):
        ticks = ""
        for a in range(low, high + 1):
            yi = y(a * step)
            color = "#96a4b4" if a == 0 else "#e5eaf0"
            ticks += f'<path d="M46 {yi:.2f}H379" stroke="{color}" stroke-dasharray="{("4 3" if not a else "0")}"/><text x="37" y="{yi + 4:.2f}" text-anchor="end">{a * step:.3g}</text>'
        dots, line, bars = "", [], ""
        for i, (v, ci_low, h) in enumerate(points.values()):
            x = 54 + dx * i
            ly, hy, vy = y(ci_low), y(h), y(v)
            line.append(f"{x:.2f},{vy:.2f}")
            label = dates[i][5:].replace("-", "/")
            if i in {round((len(dates) - 1) * j / 4) for j in range(5)}:
                ticks += (
                    f'<text x="{x:.2f}" y="191" text-anchor="middle">{label}</text>'
                )
            bars += f'<path class="bar" d="M{x:.2f} {hy:.2f}V{ly:.2f} M{x - cap:.2f} {hy:.2f}h{2 * cap:.2f} M{x - cap:.2f} {ly:.2f}h{2 * cap:.2f}"/>'
            info = f"{label}　{v:+.3f}　[{ci_low:+.3f}, {h:+.3f}]"
            dots += f'<g class="dot" tabindex="0" aria-label="{info}"><circle cx="{x:.2f}" cy="{vy:.2f}" r="{min(3.4, dx / 3)}"/><rect x="{x - dx / 2:.2f}" y="0" width="{dx:.2f}" height="176" fill="transparent"/></g>'
        panels += f'<article class="g{g}"><div><b>{escape(arm)}</b><output>{info}</output></div><svg viewBox="0 0 397 202" aria-label="{escape(arm + title)}" role="group">{ticks}{bars}<polyline points="{" ".join(line)}"/>{dots}</svg></article>'
    return f"<section><h3>{escape(title)}<small>{escape(unit)}</small></h3><main>{panels}</main></section>"


def render(spec):
    panels = []
    dates = spec["dates"]
    require(
        len(dates) >= 2
        and all(
            (date.fromisoformat(b) - date.fromisoformat(a)).days == 1
            for a, b in zip(dates, dates[1:])
        ),
        "累计趋势缺日或顺序错误",
    )
    for m in spec["metrics"]:
        require(m["series"], "趋势缺比较组")
        panels.append(chart(m["label"], m["unit"], m["series"], dates))
    require(panels, "缺趋势指标")
    # several single-arm metrics sit side by side; multi-arm metrics already do so by arm
    side = ""
    if len(panels) > 1 and all(len(m["series"]) == 1 for m in spec["metrics"]):
        side = " side" + (" three" if len(panels) % 3 == 0 else "")
    html = Template((ASSETS / "trend.html").read_text()).substitute(
        title=escape(
            "、".join(m["label"] for m in spec["metrics"])
            + "累计差异与逐日 95% 置信区间"
        ),
        scope=escape(spec["scope"]),
        period=dates[0] + " – " + dates[-1],
        panels="".join(panels),
        side=side,
        last=len(dates) - 1,
        estimator=escape(spec.get("estimator", "CUPED")),
    )
    require(len(html.encode()) < 500000, "按指标拆分 HTML 块")
    return html
