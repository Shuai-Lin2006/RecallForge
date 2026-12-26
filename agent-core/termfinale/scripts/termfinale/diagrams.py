"""Deterministic offline native-Typst vector diagram compiler.

Compiles bounded declarative specs (function_plot, tree_graph, distribution,
geometry_vectors) into exact millimeter-space vector scenes rendered natively
by templates/diagrams.typ with zero network fetches and 100% open-font fidelity.
"""

from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from collections import deque
from typing import Any

from .verifiers import _safe_numeric_eval

_PALETTE = {
    "ink": "ink",
    "primary": "navy",
    "accent": "crimson",
    "muted": "muted",
    "grid": "hairline",
}


def _fmt_num(val: float) -> str:
    if abs(val) < 1e-9:
        return "0"
    if abs(val - round(val)) < 1e-6 and abs(val) < 1e6:
        return str(int(round(val)))
    return f"{val:.3g}".replace("-", "−")


def _nice_ticks(lo: float, hi: float, target: int = 5) -> list[float]:
    span = hi - lo
    if span <= 0 or not math.isfinite(span):
        return [lo]
    raw = span / max(2, target)
    mag = 10 ** math.floor(math.log10(raw))
    norm = raw / mag
    step = (1 if norm < 1.5 else 2 if norm < 3.5 else 5 if norm < 7.5 else 10) * mag
    start = math.ceil(lo / step - 1e-9) * step
    ticks: list[float] = []
    cur = start
    for _ in range(24):
        if cur > hi + 1e-9 * step:
            break
        ticks.append(0.0 if abs(cur) < 1e-9 * step else round(cur, 9))
        cur += step
    return ticks


def _arrow_head(
    x1: float, y1: float, x2: float, y2: float, size: float = 2.4
) -> list[list[float]]:
    dx, dy = x2 - x1, y2 - y1
    dist = math.hypot(dx, dy)
    if dist < 1e-6:
        return []
    ux, uy = dx / dist, dy / dist
    px, py = -uy, ux
    bx, by = x2 - ux * size, y2 - uy * size
    half = size * 0.42
    return [
        [round(x2, 2), round(y2, 2)],
        [round(bx + px * half, 2), round(by + py * half, 2)],
        [round(bx - px * half, 2), round(by - py * half, 2)],
    ]


def _label_width(text):
    # Full-width CJK and conservative proportional Latin widths in ems.
    return sum(1 if unicodedata.east_asian_width(ch) in ("W", "F") else
               .82 if ch.isupper() or ch in "wm" else .60 for ch in text)


def _wrap_label(text, width, size=7.3):
    limit = width / (size * .37)
    lines = []
    current = ""
    for ch in text:
        if current and _label_width(current + ch) > limit:
            lines.append(current.rstrip())
            current = ""
        current += ch
    return lines + [current]


def _make_scene(
    kind: str,
    width_mm: float,
    height_mm: float,
    caption: str,
    primitives: list[dict[str, Any]],
    readings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if kind in ("flowchart", "matrix_2x2"):
        for box in primitives:
            if box["op"] != "textbox":
                continue
            lines = [line for para in box["text"].splitlines()
                     for line in _wrap_label(para, box["w"] - 1, box["size"])]
            if len(lines) * box["size"] * .48 > box["h"] + .35:
                raise ValueError(f"图内文字超出框高，请缩短标签或移至图注：{box['text'][:35]}")
            box["text"] = "\n".join(lines)
    payload = dict(
        kind=kind,
        width_mm=round(width_mm, 2),
        height_mm=round(height_mm, 2),
        caption=caption,
        primitives=primitives,
    )
    if readings:
        payload["readings"] = readings
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    payload["sha256"] = digest
    payload["id"] = f"diag-{digest[:16]}"
    payload["alt"] = caption
    return payload


def _eval_fn(expr: str, x: float) -> float | None:
    try:
        val, _ = _safe_numeric_eval(expr, {"x": float(x)})
        fval = float(val)
        return fval if math.isfinite(fval) else None
    except (ValueError, ArithmeticError, TypeError):
        return None


def _compile_function_plot(spec: dict[str, Any]) -> dict[str, Any]:
    expr = str(spec["expr"]).strip()
    x_min, x_max = float(spec.get("x_min", -4.0)), float(spec.get("x_max", 4.0))
    if not (math.isfinite(x_min) and math.isfinite(x_max) and x_min < x_max):
        raise ValueError("函数图 x 范围无效")

    samples = 160
    xs = [x_min + (x_max - x_min) * i / samples for i in range(samples + 1)]
    pts_primary = [(x, _eval_fn(expr, x)) for x in xs]
    valid_y = [y for _, y in pts_primary if y is not None and abs(y) < 1e5]

    secondary = spec.get("secondary_expr")
    pts_secondary: list[tuple[float, float | None]] = []
    if secondary:
        pts_secondary = [(x, _eval_fn(str(secondary), x)) for x in xs]
        valid_y.extend(y for _, y in pts_secondary if y is not None and abs(y) < 1e5)

    for p in spec.get("points") or []:
        valid_y.append(float(p["y"]))

    if not any(y is not None for _, y in pts_primary) or (secondary and not any(y is not None for _, y in pts_secondary)):
        raise ValueError("曲线没有有效实数采样点，检查表达式与定义域（乘方用 **）")
    if not valid_y:
        raise ValueError("函数在指定区间内无有效实数值")

    y_min = (
        float(spec["y_min"])
        if spec.get("y_min") is not None
        else min(valid_y)
    )
    y_max = (
        float(spec["y_max"])
        if spec.get("y_max") is not None
        else max(valid_y)
    )
    if spec.get("shade_interval"):
        if spec.get("y_min") is None:
            y_min = min(y_min, 0)
        if spec.get("y_max") is None:
            y_max = max(y_max, 0)
    if y_min >= y_max and (spec.get("y_min") is not None or spec.get("y_max") is not None):
        raise ValueError("函数图 y 范围无效或没有覆盖曲线")
    if y_min >= y_max:
        y_min -= 1.0
        y_max += 1.0
    else:
        pad = (y_max - y_min) * 0.12
        if spec.get("y_min") is None:
            y_min -= pad
        if spec.get("y_max") is None:
            y_max += pad
    if y_min > 0 and spec.get("y_min") is None and y_min < (y_max - y_min) * 0.35:
        y_min = 0.0
    if y_max < 0 and spec.get("y_max") is None and abs(y_max) < (y_max - y_min) * 0.35:
        y_max = 0.0

    w, h = 104.0, 49.0
    ml, mr, mt, mb = 14.0, 8.0, 6.5, 9.5
    pw, ph = w - ml - mr, h - mt - mb

    def mx(x: float) -> float:
        return round(ml + (x - x_min) / (x_max - x_min) * pw, 2)

    def my(y: float) -> float:
        clamped = max(y_min, min(y_max, y))
        return round(mt + (1.0 - (clamped - y_min) / (y_max - y_min)) * ph, 2)

    prims: list[dict[str, Any]] = []

    # Subtle grid lines
    xticks = _nice_ticks(x_min, x_max, 5)
    yticks = _nice_ticks(y_min, y_max, 4)
    for tx in xticks:
        px = mx(tx)
        prims.append(dict(op="line", x1=px, y1=mt, x2=px, y2=mt + ph, color="hairline", stroke=0.35))
    for ty in yticks:
        py = my(ty)
        prims.append(dict(op="line", x1=ml, y1=py, x2=ml + pw, y2=py, color="hairline", stroke=0.35))

    # Optional shaded integral region under primary curve
    shade = spec.get("shade_interval")
    if shade and len(shade) == 2:
        a, b = float(shade[0]), float(shade[1])
        if a > b:
            a, b = b, a
        a = max(x_min, a)
        b = min(x_max, b)
        if a >= b or not (y_min <= 0 <= y_max):
            raise ValueError("积分阴影需要可见的区间与零轴，请调整范围")
        y0_px = my(0.0)
        poly: list[list[float]] = [[mx(a), y0_px]]
        steps = 48
        for i in range(steps + 1):
            xi = a + (b - a) * i / steps
            yi = _eval_fn(expr, xi)
            if yi is None or yi < y_min or yi > y_max:
                raise ValueError("阴影区间有未定义或越界的采样点，请核实范围")
            poly.append([mx(xi), my(yi)])
        poly.append([mx(b), y0_px])
        if len(poly) >= 4:
            prims.append(dict(op="polygon", pts=poly, fill="navy_tint", stroke=0.0))
            for bound in (a, b):
                yb = _eval_fn(expr, bound)
                if yb is not None:
                    prims.append(
                        dict(
                            op="line",
                            x1=mx(bound),
                            y1=y0_px,
                            x2=mx(bound),
                            y2=my(yb),
                            color="navy",
                            stroke=0.6,
                            dashed=True,
                        )
                    )

    # Coordinate axes (at 0 if in range, else along bottom/left frame)
    ax_y = my(0.0) if y_min <= 0 <= y_max else mt + ph
    ax_x = mx(0.0) if x_min <= 0 <= x_max else ml
    prims.append(dict(op="line", x1=ml, y1=ax_y, x2=ml + pw + 2.5, y2=ax_y, color="ink", stroke=0.75))
    prims.append(dict(op="polygon", pts=_arrow_head(ml, ax_y, ml + pw + 3.0, ax_y, 2.2), fill="ink", stroke=0.0))
    prims.append(dict(op="line", x1=ax_x, y1=mt + ph, x2=ax_x, y2=mt - 2.5, color="ink", stroke=0.75))
    prims.append(dict(op="polygon", pts=_arrow_head(ax_x, mt + ph, ax_x, mt - 3.0, 2.2), fill="ink", stroke=0.0))

    # Tick marks & numeric labels along outer frame so they never collide with curves
    for tx in xticks:
        px = mx(tx)
        prims.append(dict(op="line", x1=px, y1=ax_y - 1.0, x2=px, y2=ax_y + 1.0, color="ink", stroke=0.55))
        if abs(tx) > 1e-9 or not (x_min < 0 < x_max):
            prims.append(dict(op="label", x=px, y=mt + ph + 3.6, text=_fmt_num(tx), size=7.2, color="muted", anchor="center"))
    for ty in yticks:
        py = my(ty)
        prims.append(dict(op="line", x1=ax_x - 1.0, y1=py, x2=ax_x + 1.0, y2=py, color="ink", stroke=0.55))
        if abs(ty) > 1e-9 or not (y_min < 0 < y_max):
            prims.append(dict(op="label", x=ml - 2.0, y=py, text=_fmt_num(ty), size=7.2, color="muted", anchor="right"))

    # Axis titles
    prims.append(dict(op="label", x=ml + pw + 4.0, y=ax_y, text=str(spec.get("x_label") or "x"), size=8.2, color="ink", anchor="left"))
    prims.append(dict(op="label", x=ax_x, y=mt - 4.8, text=str(spec.get("y_label") or "y"), size=8.2, color="ink", anchor="center"))

    # Plot curves as segmented polylines (handles discontinuities cleanly)
    def add_curve(pairs: list[tuple[float, float | None]], color: str, dashed: bool = False):
        seg: list[list[float]] = []
        for x, y in pairs:
            if y is None or y < y_min - 0.05 * (y_max - y_min) or y > y_max + 0.05 * (y_max - y_min):
                if len(seg) >= 2:
                    prims.append(dict(op="polyline", pts=seg, color=color, stroke=1.25, dashed=dashed))
                seg = []
            else:
                seg.append([mx(x), my(y)])
        if len(seg) >= 2:
            prims.append(dict(op="polyline", pts=seg, color=color, stroke=1.25, dashed=dashed))

    n_before = len(prims)
    add_curve(pts_primary, "navy", False)
    if n_before == len(prims):
        raise ValueError("视窗内没有可见的主曲线，请调整范围")
    if pts_secondary:
        add_curve(pts_secondary, "crimson", True)

    # Optional tangent line at x0
    if spec.get("tangent_at") is not None:
        x0 = float(spec["tangent_at"])
        y0 = _eval_fn(expr, x0)
        h_step = max(1e-5, (x_max - x_min) * 1e-4)
        ym = _eval_fn(expr, x0 - h_step)
        yp = _eval_fn(expr, x0 + h_step)
        if y0 is None or ym is None or yp is None or not (x_min <= x0 <= x_max and y_min <= y0 <= y_max):
            raise ValueError("切点不在可见范围或两侧无法采样")
        if not math.isclose((yp-y0)/h_step, (y0-ym)/h_step, rel_tol=0.02, abs_tol=0.01):
            # Refine once to distinguish high curvature from a corner.
            delta = h_step / 100
            left, right = _eval_fn(expr, x0-delta), _eval_fn(expr, x0+delta)
            if left is None or right is None or not math.isclose((right-y0)/delta, (y0-left)/delta, rel_tol=0.02, abs_tol=0.01):
                raise ValueError("切点两侧斜率不一致，请核对可导性")
            ym, yp, h_step = left, right, delta
        slope = (yp - ym) / (2.0 * h_step)
        dx = (x_max - x_min) * 0.24
        t_pts = []
        lo, hi = max(x_min, x0 - dx), min(x_max, x0 + dx)
        if slope:
            left, right = sorted(x0 + (v - y0) / slope for v in (y_min, y_max))
            lo, hi = max(lo, left), min(hi, right)
        if lo < hi:
            t_pts = [[mx(tx), my(y0 + slope * (tx - x0))] for tx in (lo, hi)]
        if len(t_pts) == 2:
            prims.append(dict(op="line", x1=t_pts[0][0], y1=t_pts[0][1], x2=t_pts[1][0], y2=t_pts[1][1], color="crimson", stroke=0.95, dashed=True))
        prims.append(dict(op="circle", x=mx(x0), y=my(y0), r=1.4, fill="crimson", color="crimson", stroke=0.5))
        prims.append(
            dict(
                op="label",
                x=min(ml + pw - 8.0, mx(x0) + 2.6),
                y=max(mt + 3.0, my(y0) - 3.2),
                text=f"({_fmt_num(x0)}, {_fmt_num(y0)})",
                size=7.6,
                color="crimson",
                anchor="left",
            )
        )
    # Marked points
    for p in spec.get("points") or []:
        if not (x_min <= float(p["x"]) <= x_max and y_min <= float(p["y"]) <= y_max):
            raise ValueError("标记点超出绘图区，请调整坐标范围")
        px, py = mx(float(p["x"])), my(float(p["y"]))
        prims.append(dict(op="circle", x=px, y=py, r=1.35, fill="crimson", color="crimson", stroke=0.5))
        if p.get("label"):
            prims.append(dict(op="label", x=px + 2.2, y=max(mt + 2.5, py - 2.8), text=str(p["label"]), size=7.6, color="ink", anchor="left"))

    caption = str(spec.get("caption") or f"函数 y = {expr} 图像")
    return _make_scene("function_plot", w, h, caption, prims)


def _compile_tree_graph(spec: dict[str, Any]) -> dict[str, Any]:
    raw_nodes = spec.get("nodes") or []
    raw_edges = spec.get("edges") or []
    if not 1 <= len(raw_nodes) <= 24:
        raise ValueError("结构图节点数量须在 1–24 之间")
    layout = str(spec.get("layout") or "tree")

    node_ids = [str(n["id"]) for n in raw_nodes]
    if len(set(node_ids)) != len(node_ids):
        raise ValueError("结构图节点 ID 不可重复")
    node_map = {str(n["id"]): n for n in raw_nodes}
    for e in raw_edges:
        if str(e["src"]) not in node_map or str(e["dst"]) not in node_map:
            raise ValueError("结构图边引用了未定义节点")

    w = 112.0
    coords: dict[str, tuple[float, float]] = {}

    if layout == "linear":
        if len(node_ids) > 9:
            raise ValueError("线性图节点过密，建议分段或改为圆形布局")
        w = 136.0 if len(node_ids) > 6 else w
        h = 38.0
        pad_x = 12.0
        span = w - 2 * pad_x
        for i, nid in enumerate(node_ids):
            x = w / 2.0 if len(node_ids) == 1 else pad_x + span * i / (len(node_ids) - 1)
            coords[nid] = (round(x, 2), round(h / 2.0, 2))
    elif layout == "circle":
        rx = min(50.0, 14.0 + len(node_ids) * 3.0)
        ry = max(min(22.0, 11.0 + len(node_ids) * 1.6), len(node_ids) * 2.05)
        w, h = max(w, 2*rx + 32), max(62.0, 2*ry + 38)
        cx, cy = w / 2.0, h / 2.0
        for i, nid in enumerate(node_ids):
            ang = -math.pi / 2 + 2.0 * math.pi * i / len(node_ids)
            coords[nid] = (round(cx + rx * math.cos(ang), 2), round(cy + ry * math.sin(ang), 2))
    else:
        # Layered tree / DAG layout via BFS topological depths
        indeg = {nid: 0 for nid in node_ids}
        adj: dict[str, list[str]] = {nid: [] for nid in node_ids}
        for e in raw_edges:
            s, t = str(e["src"]), str(e["dst"])
            adj[s].append(t)
            indeg[t] += 1
        roots = [nid for nid in node_ids if indeg[nid] == 0] or [node_ids[0]]
        depth: dict[str, int] = {}
        q = deque((r, 0) for r in roots)
        while q:
            u, d = q.popleft()
            if u in depth:
                continue
            depth[u] = d
            for v in adj[u]:
                if v not in depth:
                    q.append((v, d + 1))
        for nid in node_ids:
            depth.setdefault(nid, 0)
        layers: dict[int, list[str]] = {}
        for nid in node_ids:
            layers.setdefault(depth[nid], []).append(nid)
        n_layers = max(layers) + 1
        h = max(36.0, 22.0 + (n_layers-1) * 16.0)
        if h > 194 or max(map(len, layers.values())) > 8:
            raise ValueError("树图过密，请把较深或较宽的子树分开绘制")
        w = 136.0 if max(map(len, layers.values())) > 5 else w
        pad_y = 11.0
        for lv, items in layers.items():
            y = h / 2.0 if n_layers == 1 else pad_y + (h - 2 * pad_y) * lv / (n_layers - 1)
            pad_x = 14.0
            for idx, nid in enumerate(items):
                x = w / 2.0 if len(items) == 1 else pad_x + (w - 2 * pad_x) * idx / (len(items) - 1)
                coords[nid] = (round(x, 2), round(y, 2))

    radius = 5.4 if len(node_ids) <= 9 else 4.5
    prims: list[dict[str, Any]] = []

    # Draw edges first so nodes sit crisply on top (supports FSM self-loops & bidirectional edges)
    edge_pairs = {(str(e["src"]), str(e["dst"])) for e in raw_edges}
    for e in raw_edges:
        s_id, d_id = str(e["src"]), str(e["dst"])
        x1, y1 = coords[s_id]
        x2, y2 = coords[d_id]
        if s_id == d_id:
            # Self-loop arc above node (ideal for finite automata / Markov chains)
            loop_r = radius * 0.82
            cy_l = y1 - radius - loop_r * 0.45
            arc_pts = []
            for k in range(25):
                ang = math.radians(225 - 270 * k / 24)
                arc_pts.append(
                    [round(x1 + loop_r * math.cos(ang), 2), round(cy_l - loop_r * math.sin(ang), 2)]
                )
            prims.append(dict(op="polyline", pts=arc_pts, color="ink", stroke=0.85, dashed=False))
            if e.get("directed", True):
                prims.append(
                    dict(
                        op="polygon",
                        pts=_arrow_head(arc_pts[-2][0], arc_pts[-2][1], arc_pts[-1][0], arc_pts[-1][1], 2.0),
                        fill="ink",
                        stroke=0.0,
                    )
                )
            if e.get("label"):
                prims.append(
                    dict(
                        op="label",
                        x=x1,
                        y=max(2.5, round(cy_l - loop_r - 2.2, 2)),
                        text=str(e["label"]),
                        size=7.4,
                        color="navy",
                        anchor="center",
                    )
                )
            continue
        dx, dy = x2 - x1, y2 - y1
        dist = math.hypot(dx, dy)
        if dist < 1e-4:
            continue
        ux, uy = dx / dist, dy / dist
        px_off, py_off = (-uy * 1.6, ux * 1.6) if (d_id, s_id) in edge_pairs else (0.0, 0.0)
        sx, sy = round(x1 + ux * radius + px_off, 2), round(y1 + uy * radius + py_off, 2)
        ex, ey = round(x2 - ux * (radius + (1.6 if e.get("directed", True) else 0.0)) + px_off, 2), round(y2 - uy * (radius + (1.6 if e.get("directed", True) else 0.0)) + py_off, 2)
        prims.append(dict(op="line", x1=sx, y1=sy, x2=ex, y2=ey, color="ink", stroke=0.85))
        if e.get("directed", True):
            tx, ty = round(x2 - ux * radius + px_off, 2), round(y2 - uy * radius + py_off, 2)
            prims.append(dict(op="polygon", pts=_arrow_head(sx, sy, tx, ty, 2.3), fill="ink", stroke=0.0))
        if e.get("label"):
            mx_e, my_e = (sx + ex) / 2.0, (sy + ey) / 2.0
            ox, oy = -uy * 2.8, ux * 2.8
            prims.append(dict(op="label", x=round(mx_e + ox, 2), y=round(my_e + oy, 2), text=str(e["label"]), size=7.4, color="navy", anchor="center"))

    # Draw nodes
    for n in raw_nodes:
        nid = str(n["id"])
        x, y = coords[nid]
        hl = bool(n.get("highlight"))
        prims.append(
            dict(
                op="circle",
                x=x,
                y=y,
                r=radius,
                fill="navy_tint" if hl else "white",
                color="navy" if hl else "ink",
                stroke=1.2 if hl else 0.85,
            )
        )
        prims.append(
            dict(
                op="label",
                x=x,
                y=y,
                text=str(n.get("label") or nid),
                size=8.2 if len(str(n.get("label") or nid)) <= 4 else 7.2,
                color="navy" if hl else "ink",
                anchor="center",
            )
        )

    caption = str(spec.get("caption") or "结构示意图")
    return _make_scene("tree_graph", w, h, caption, prims)


def _compile_distribution(spec: dict[str, Any]) -> dict[str, Any]:
    dist = str(spec.get("dist") or "normal")
    w, h = 104.0, 45.0
    ml, mr, mt, mb = 14.0, 8.0, 6.0, 10.0
    pw, ph = w - ml - mr, h - mt - mb
    prims: list[dict[str, Any]] = []

    if dist == "normal":
        mu = float(spec.get("mu", 0.0))
        sigma = float(spec.get("sigma", 1.0))
        if sigma <= 0 or not math.isfinite(sigma):
            raise ValueError("正态分布标准差须大于零")
        x_min, x_max = mu - 3.6 * sigma, mu + 3.6 * sigma
        y_max = 1.0 / (sigma * math.sqrt(2.0 * math.pi)) * 1.15

        def pdf(x: float) -> float:
            z = (x - mu) / sigma
            return math.exp(-0.5 * z * z) / (sigma * math.sqrt(2.0 * math.pi))

        def cdf(x: float) -> float:
            return 0.5 * (1.0 + math.erf((x - mu) / (sigma * math.sqrt(2.0))))

        def mx(x: float) -> float:
            return round(ml + (x - x_min) / (x_max - x_min) * pw, 2)

        def my(y: float) -> float:
            return round(mt + (1.0 - y / y_max) * ph, 2)

        base_y = mt + ph
        shade = spec.get("shade")
        if shade and len(shade) == 2:
            a, b = float(shade[0]), float(shade[1])
            if a > b:
                a, b = b, a
            ca, cb = max(x_min, a), min(x_max, b)
            poly = [[mx(ca), base_y]]
            for i in range(61):
                xi = ca + (cb - ca) * i / 60
                poly.append([mx(xi), my(pdf(xi))])
            poly.append([mx(cb), base_y])
            prims.append(dict(op="polygon", pts=poly, fill="navy_tint", stroke=0.0))
            area = max(0.0, cdf(b) - cdf(a))
            mid_x = (ca + cb) / 2.0
            prims.append(
                dict(
                    op="label",
                    x=mx(mid_x),
                    y=my(pdf(mid_x) * 0.42),
                    text=f"P = {area:.4f}",
                    size=7.8,
                    color="navy",
                    anchor="center",
                )
            )
            for bound in (a, b):
                if x_min < bound < x_max:
                    prims.append(dict(op="line", x1=mx(bound), y1=base_y, x2=mx(bound), y2=my(pdf(bound)), color="crimson", stroke=0.75, dashed=True))
                    prims.append(dict(op="label", x=mx(bound), y=base_y + 4.2, text=_fmt_num(bound), size=7.4, color="crimson", anchor="center"))

        # Mean vertical dashed line
        prims.append(dict(op="line", x1=mx(mu), y1=base_y, x2=mx(mu), y2=my(pdf(mu)), color="muted", stroke=0.5, dashed=True))
        # Baseline & curve
        prims.append(dict(op="line", x1=ml, y1=base_y, x2=ml + pw + 2.5, y2=base_y, color="ink", stroke=0.75))
        prims.append(dict(op="polygon", pts=_arrow_head(ml, base_y, ml + pw + 3.0, base_y, 2.2), fill="ink", stroke=0.0))
        pts = [[mx(x_min + (x_max - x_min) * i / 120), my(pdf(x_min + (x_max - x_min) * i / 120))] for i in range(121)]
        prims.append(dict(op="polyline", pts=pts, color="navy", stroke=1.25, dashed=False))
        for k in (-3, -2, -1, 0, 1, 2, 3):
            xv = mu + k * sigma
            px = mx(xv)
            prims.append(dict(op="line", x1=px, y1=base_y - 0.9, x2=px, y2=base_y + 0.9, color="ink", stroke=0.5))
            if not (shade and any(abs(xv - float(s)) < 0.25 * sigma for s in shade)):
                prims.append(dict(op="label", x=px, y=base_y + 4.2, text=_fmt_num(xv), size=7.2, color="muted", anchor="center"))
        caption = str(spec.get("caption") or f"正态分布 N({_fmt_num(mu)}, {_fmt_num(sigma)}²)")
    else:
        cats = [str(c) for c in (spec.get("categories") or [])]
        vals = [float(v) for v in (spec.get("values") or [])]
        if not cats or len(cats) != len(vals) or len(cats) > 16:
            raise ValueError("柱状图 categories 与 values 须等长且 1–16 项")
        v_min, v_max = min(0.0, min(vals)) * 1.22, max(0.0, max(vals)) * 1.22
        if v_min == v_max:
            v_max = 1.0
        def bar_y(v):
            return round(mt + (v_max-v) / (v_max-v_min) * ph, 2)
        base_y = bar_y(0)
        for ty in _nice_ticks(v_min, v_max, 4):
            py = bar_y(ty)
            prims.append(dict(op="line", x1=ml, y1=py, x2=ml + pw, y2=py, color="hairline", stroke=0.35))
            prims.append(dict(op="label", x=ml - 2.0, y=py, text=_fmt_num(ty), size=7.2, color="muted", anchor="right"))
        prims.append(dict(op="line", x1=ml, y1=base_y, x2=ml + pw, y2=base_y, color="ink", stroke=0.75))
        prims.append(dict(op="line", x1=ml, y1=mt + ph, x2=ml, y2=mt, color="ink", stroke=0.75))
        slot = pw / len(cats)
        bar_w = min(12.0, slot * 0.56)
        for i, (cat, val) in enumerate(zip(cats, vals)):
            cx = ml + slot * (i + 0.5)
            bh = abs(bar_y(val) - base_y)
            bx = round(cx - bar_w / 2.0, 2)
            by = min(base_y, bar_y(val))
            prims.append(dict(op="rect", x=bx, y=by, w=round(bar_w, 2), h=round(bh, 2), fill="navy_tint", color="navy", stroke=0.8))
            prims.append(dict(op="label", x=round(cx, 2), y=mt + ph + 6.5, text=cat, size=7.4, color="ink", anchor="center"))
            prims.append(dict(op="label", x=round(cx, 2), y=bar_y(val) + (2.4 if val < 0 else -2.4), text=_fmt_num(val), size=7.0, color="navy", anchor="center"))
        if spec.get("y_label"):
            prims.append(dict(op="label", x=ml, y=mt - 4.0, text=str(spec["y_label"]), size=7.8, color="ink", anchor="left"))
        caption = str(spec.get("caption") or "分布统计图")
    return _make_scene("distribution", w, h, caption, prims)


def _compile_geometry_vectors(spec: dict[str, Any]) -> dict[str, Any]:
    vectors = spec.get("vectors") or []
    segments = spec.get("segments") or []
    points = spec.get("points") or []
    polygons = spec.get("polygons") or []
    circles = spec.get("circles") or []
    if not (vectors or segments or points or polygons or circles):
        raise ValueError("几何/矢量图至少需要一个元素")

    all_x: list[float] = []
    all_y: list[float] = []
    for v in vectors:
        all_x.extend([float(v["origin"][0]), float(v["tip"][0])])
        all_y.extend([float(v["origin"][1]), float(v["tip"][1])])
    for s in segments:
        all_x.extend([float(s["p1"][0]), float(s["p2"][0])])
        all_y.extend([float(s["p1"][1]), float(s["p2"][1])])
    for p in points:
        all_x.append(float(p["x"]))
        all_y.append(float(p["y"]))
    for poly in polygons:
        for pt in poly:
            all_x.append(float(pt[0]))
            all_y.append(float(pt[1]))
    for c in circles:
        cx_c, cy_c, r_c = float(c["center"][0]), float(c["center"][1]), float(c["r"])
        all_x.extend([cx_c - r_c, cx_c + r_c])
        all_y.extend([cy_c - r_c, cy_c + r_c])

    x_min, x_max = min(all_x), max(all_x)
    y_min, y_max = min(all_y), max(all_y)
    span = max(x_max - x_min, y_max - y_min, 1.0)
    pad = span * 0.22
    cx, cy = (x_min + x_max) / 2.0, (y_min + y_max) / 2.0

    w, h = 94.0, 48.0
    ml, mr, mt, mb = 10.0, 12.0, 6.5, 6.5
    pw, ph = w - ml - mr, h - mt - mb
    scale = min(pw / (x_max - x_min + 2 * pad), ph / (y_max - y_min + 2 * pad))

    def mx(x: float) -> float:
        return round(ml + pw / 2.0 + (x - cx) * scale, 2)

    def my(y: float) -> float:
        return round(mt + ph / 2.0 - (y - cy) * scale, 2)

    prims: list[dict[str, Any]] = []
    if spec.get("show_axes", False):
        ox, oy = mx(0.0), my(0.0)
        if mt <= oy <= mt + ph:
            prims.append(dict(op="line", x1=ml, y1=oy, x2=ml + pw, y2=oy, color="hairline", stroke=0.6))
        if ml <= ox <= ml + pw:
            prims.append(dict(op="line", x1=ox, y1=mt + ph, x2=ox, y2=mt, color="hairline", stroke=0.6))

    for poly in polygons:
        pts = [[mx(float(p[0])), my(float(p[1]))] for p in poly]
        if len(pts) >= 3:
            prims.append(dict(op="polygon", pts=pts, fill="ivory", color="ink", stroke=0.8))

    for c in circles:
        cx_c, cy_c = mx(float(c["center"][0])), my(float(c["center"][1]))
        r_mm = round(float(c["r"]) * scale, 2)
        if r_mm > 0.5:
            prims.append(
                dict(
                    op="circle",
                    x=cx_c,
                    y=cy_c,
                    r=r_mm,
                    fill=None,
                    color="ink",
                    stroke=0.85,
                    dashed=bool(c.get("dashed")),
                )
            )
            if c.get("label"):
                prims.append(
                    dict(
                        op="label",
                        x=cx_c,
                        y=max(3.5, round(cy_c - r_mm - 2.6, 2)),
                        text=str(c["label"]),
                        size=7.6,
                        color="muted",
                        anchor="center",
                    )
                )

    for s in segments:
        x1, y1 = mx(float(s["p1"][0])), my(float(s["p1"][1]))
        x2, y2 = mx(float(s["p2"][0])), my(float(s["p2"][1]))
        prims.append(dict(op="line", x1=x1, y1=y1, x2=x2, y2=y2, color="ink", stroke=0.85, dashed=bool(s.get("dashed"))))
        if s.get("label"):
            dx, dy = x2 - x1, y2 - y1
            d = max(1e-4, math.hypot(dx, dy))
            prims.append(dict(op="label", x=round((x1 + x2) / 2 - dy / d * 3.0, 2), y=round((y1 + y2) / 2 + dx / d * 3.0, 2), text=str(s["label"]), size=7.8, color="ink", anchor="center"))

    for v in vectors:
        x1, y1 = mx(float(v["origin"][0])), my(float(v["origin"][1]))
        x2, y2 = mx(float(v["tip"][0])), my(float(v["tip"][1]))
        col = "crimson" if v.get("style") == "accent" else "navy"
        prims.append(dict(op="line", x1=x1, y1=y1, x2=x2, y2=y2, color=col, stroke=1.25))
        head = _arrow_head(x1, y1, x2, y2, 2.8)
        if head:
            prims.append(dict(op="polygon", pts=head, fill=col, stroke=0.0))
        if v.get("label"):
            dx, dy = x2 - x1, y2 - y1
            d = max(1e-4, math.hypot(dx, dy))
            if abs(dx) > abs(dy) * 1.2:
                anchor = "left" if dx >= 0 else "right"
                lx = round(x2 + (2.6 if dx >= 0 else -2.6), 2)
                ly = round(y2, 2)
            else:
                anchor = "center"
                lx = round(x2 + dx / d * 3.6, 2)
                ly = round(y2 + dy / d * 4.2, 2)
            prims.append(
                dict(
                    op="label",
                    x=max(4.0, min(w - 4.0, lx)),
                    y=max(4.0, min(h - 4.0, ly)),
                    text=str(v["label"]),
                    size=8.2,
                    color=col,
                    anchor=anchor,
                )
            )

    for p in points:
        px, py = mx(float(p["x"])), my(float(p["y"]))
        prims.append(dict(op="circle", x=px, y=py, r=1.35, fill="ink", color="ink", stroke=0.4))
        if p.get("label"):
            prims.append(dict(op="label", x=px + 2.4, y=max(4.0, py - 2.6), text=str(p["label"]), size=8.0, color="ink", anchor="left"))

    caption = str(spec.get("caption") or "几何与矢量示意图")
    return _make_scene("geometry_vectors", w, h, caption, prims)


def _compile_timeline(spec: dict[str, Any]) -> dict[str, Any]:
    events = spec.get("events") or []
    if not 2 <= len(events) <= 8:
        raise ValueError("时间轴事件数量须在 2–8 之间")
    width = 136.0
    row_height = 11.0
    height = len(events) * row_height + 4.0
    prims: list[dict[str, Any]] = [
        dict(op="line", x1=5.0, y1=5.0, x2=5.0,
             y2=5.0 + (len(events) - 1) * row_height, color="navy", stroke=0.8)
    ]
    for index, event in enumerate(events):
        y = 2.0 + index * row_height
        prims.append(dict(op="circle", x=5.0, y=y + 3.0, r=1.4, fill="navy"))
        prims.append(dict(
            op="rect", x=9.0, y=y, w=125.0, h=10.5, radius=1.0, fill="ivory"
        ))
        # Give each field room for its schema maximum in full-width characters.
        # Separate text primitives also preserve the line layout in SVG.
        fields = (
            ("date", 11.0, y + 0.5, 50.0, "crimson"),
            ("title", 62.0, y + 0.5, 70.0, "navy"),
            ("detail", 11.0, y + 5.5, 121.0, "ink"),
        )
        for field, x, top, field_width, color in fields:
            if event.get(field):
                prims.append(dict(
                    op="textbox", x=x, y=top, w=field_width, h=4.5,
                    text=event[field], size=7.2, color=color,
                    bold=field != "detail", align="left",
                ))
    caption = str(spec.get("caption") or "演进时间轴")
    return _make_scene("timeline", width, height, caption, prims)


def _compile_flowchart(spec: dict[str, Any]) -> dict[str, Any]:
    raw_steps = spec.get("steps") or []
    raw_edges = spec.get("edges") or []
    if not 2 <= len(raw_steps) <= 14:
        raise ValueError("流程图节点数量须在 2–14 之间")
    step_ids = [str(s["id"]) for s in raw_steps]
    if len(set(step_ids)) != len(step_ids):
        raise ValueError("流程图节点 ID 不可重复")
    step_map = {str(s["id"]): s for s in raw_steps}
    for e in raw_edges:
        if str(e["src"]) not in step_map or str(e["dst"]) not in step_map:
            raise ValueError("流程图连线引用了未定义节点")

    direction = str(spec.get("direction") or "LR")
    indeg = {nid: 0 for nid in step_ids}
    adj: dict[str, list[str]] = {nid: [] for nid in step_ids}
    for e in raw_edges:
        s, t = str(e["src"]), str(e["dst"])
        adj[s].append(t)
        indeg[t] += 1
    roots = [nid for nid in step_ids if indeg[nid] == 0] or [step_ids[0]]
    depth: dict[str, int] = {}
    q = deque((r, 0) for r in roots)
    while q:
        u, d = q.popleft()
        if u in depth:
            continue
        depth[u] = d
        for v in adj[u]:
            if v not in depth:
                q.append((v, d + 1))
    for nid in step_ids:
        depth.setdefault(nid, 0)
    layers: dict[int, list[str]] = {}
    for nid in step_ids:
        layers.setdefault(depth[nid], []).append(nid)
    n_layers = max(layers) + 1
    max_per_layer = max(len(v) for v in layers.values())

    # Prefer portrait for long chains and landscape for wide fan-outs.
    if direction == "LR" and n_layers > 5:
        direction = "TB"
    elif direction == "TB" and max_per_layer > 4:
        direction = "LR"
    if direction == "TB" and max_per_layer > 4:
        raise ValueError("流程图过密，请按阶段拆成两幅图，避免节点重叠")
    if direction == "TB":
        w = 132.0
        box_w = min(38.0, max(24.0, (w - 14.0) / max_per_layer - 6.0))
        box_h = 9.0 if n_layers > 11 else 11.5
        h = max(40.0, 20.0 + (n_layers-1) * (14.0 if n_layers > 11 else 18.0))
        coords: dict[str, tuple[float, float]] = {}
        for lv, items in layers.items():
            y = h / 2.0 if n_layers == 1 else 10.0 + (h - 20.0) * lv / (n_layers - 1)
            for idx, nid in enumerate(items):
                x = w / 2.0 if len(items) == 1 else 22.0 + (w - 44.0) * idx / (len(items) - 1)
                coords[nid] = (round(x, 2), round(y, 2))
    else:
        w = 138.0
        box_w = min(29.0, max(19.0, (w - 10.0) / n_layers - 6.5))
        box_h = 9.0 if max_per_layer > 10 else 12.0
        h = max(34.0, 24.0 + (max_per_layer-1) * (14.0 if max_per_layer > 10 else 18.0))
        coords = {}
        for lv, items in layers.items():
            x = w / 2.0 if n_layers == 1 else (box_w / 2.0 + 4.0) + (w - box_w - 8.0) * lv / (n_layers - 1)
            for idx, nid in enumerate(items):
                y = h / 2.0 if len(items) == 1 else 12.0 + (h - 24.0) * idx / (len(items) - 1)
                coords[nid] = (round(x, 2), round(y, 2))

    prims: list[dict[str, Any]] = []
    # Draw edges first clipped to box half-dimensions
    hw, hh = box_w / 2.0, box_h / 2.0
    for e in raw_edges:
        x1, y1 = coords[str(e["src"])]
        x2, y2 = coords[str(e["dst"])]
        dx, dy = x2 - x1, y2 - y1
        if math.hypot(dx, dy) < 1e-4:
            continue
        # Ray-box intersection distance along direction (dx, dy)
        tx = hw / abs(dx) if abs(dx) > 1e-6 else 1e9
        ty = hh / abs(dy) if abs(dy) > 1e-6 else 1e9
        t_off = min(tx, ty)
        sx, sy = round(x1 + dx * t_off, 2), round(y1 + dy * t_off, 2)
        ex, ey = round(x2 - dx * t_off, 2), round(y2 - dy * t_off, 2)
        prims.append(dict(op="line", x1=sx, y1=sy, x2=ex, y2=ey, color="ink", stroke=0.8))
        prims.append(dict(op="polygon", pts=_arrow_head(sx, sy, ex, ey, 2.2), fill="ink", stroke=0.0))
        if e.get("label"):
            mx_e, my_e = (sx + ex) / 2.0, (sy + ey) / 2.0
            d = math.hypot(dx, dy)
            ox, oy = -dy / d * 2.6, dx / d * 2.6
            prims.append(dict(op="label", x=round(mx_e + ox, 2), y=round(my_e + oy, 2), text=str(e["label"]), size=7.2, color="crimson", anchor="center"))

    # Draw nodes (rect, pill, or diamond)
    for s in raw_steps:
        nid = str(s["id"])
        cx, cy = coords[nid]
        shape = str(s.get("shape") or "rect")
        hl = bool(s.get("highlight"))
        fill = "navy_tint" if hl else ("ivory" if shape == "diamond" else "white")
        col = "navy" if hl else ("crimson" if shape == "diamond" else "ink")
        if shape == "diamond":
            dw, dh = hw * 1.08, hh * 1.25
            pts = [[round(cx, 2), round(cy - dh, 2)], [round(cx + dw, 2), round(cy, 2)], [round(cx, 2), round(cy + dh, 2)], [round(cx - dw, 2), round(cy, 2)]]
            prims.append(dict(op="polygon", pts=pts, fill=fill, color=col, stroke=0.95))
        else:
            rad = hh if shape == "pill" else 1.4
            prims.append(dict(op="rect", x=round(cx - hw, 2), y=round(cy - hh, 2), w=round(box_w, 2), h=round(box_h, 2), radius=round(rad, 2), fill=fill, color=col, stroke=1.0 if hl else 0.85))
        prims.append(dict(op="textbox", x=round(cx - hw + 1.2, 2), y=round(cy - hh + 0.8, 2), w=round(box_w - 2.4, 2), h=round(box_h - 1.6, 2), text=str(s.get("label") or nid), size=7.3, color=col if hl else "ink", bold=hl, align="center"))

    caption = str(spec.get("caption") or "机制与判定流程图")
    return _make_scene("flowchart", w, h, caption, prims)


def _compile_matrix_2x2(spec: dict[str, Any]) -> dict[str, Any]:
    quads = spec.get("quadrants") or []
    if len(quads) != 4:
        raise ValueError("四象限矩阵须严格提供 4 个象限（左上、右上、左下、右下）")
    # Reserve space for every bullet, including wrapped text in either renderer.
    rows = max(sum(len(_wrap_label("• " + item, 49.5, 7.4)) for item in q["items"])
               for q in quads)
    w, h = 136.0, max(60.0, 35.0 + rows * 8.0)
    if h > 180:
        raise ValueError("四象限项目过长，请拆分图表或把解释移至正文")
    ml, mt = 21.0, 6.5
    gw, gh = w - ml - 4.0, h - mt - 9.5
    cw, ch = gw / 2.0, gh / 2.0
    prims: list[dict[str, Any]] = []

    positions = [
        (ml, mt, "ivory", "navy"),
        (ml + cw, mt, "white", "crimson"),
        (ml, mt + ch, "white", "muted"),
        (ml + cw, mt + ch, "ivory", "navy"),
    ]
    for q, (qx, qy, fill, col) in zip(quads, positions):
        prims.append(dict(op="rect", x=round(qx, 2), y=round(qy, 2), w=round(cw, 2), h=round(ch, 2), fill=fill, color="ink", stroke=0.65))
        prims.append(dict(op="textbox", x=round(qx + 2.5, 2), y=round(qy + 1.8, 2), w=round(cw - 5.0, 2), h=5.0, text=str(q.get("title") or ""), size=8.2, color=col, bold=True, sans=True, align="left"))
        bullets = "\n".join(f"• {item}" for item in (q.get("items") or [])[:5])
        prims.append(dict(op="textbox", x=round(qx + 2.5, 2), y=round(qy + 7.2, 2), w=round(cw - 5.0, 2), h=round(ch - 8.5, 2), text=bullets, size=7.4, color="ink", align="left"))

    # Outer heavy axis lines & axis titles
    prims.append(dict(op="line", x1=ml, y1=mt + gh, x2=ml + gw + 2.0, y2=mt + gh, color="ink", stroke=1.0))
    prims.append(dict(op="polygon", pts=_arrow_head(ml, mt + gh, ml + gw + 3.0, mt + gh, 2.2), fill="ink", stroke=0.0))
    prims.append(dict(op="line", x1=ml, y1=mt + gh, x2=ml, y2=mt - 2.0, color="ink", stroke=1.0))
    prims.append(dict(op="polygon", pts=_arrow_head(ml, mt + gh, ml, mt - 3.0, 2.2), fill="ink", stroke=0.0))
    x_lbl = str(spec.get("x_axis") or "横轴维度")
    y_lbl = str(spec.get("y_axis") or "纵轴维度")
    prims.append(dict(op="textbox", x=ml, y=round(mt + gh + 2.0, 2), w=round(gw, 2), h=6.0, text=x_lbl, size=8.0, color="ink", bold=True, sans=True, align="center"))
    prims.append(dict(op="textbox", x=0.5, y=round(mt + gh / 2.0 - 12.0, 2), w=19.0, h=24.0, text=y_lbl, size=7.8, color="ink", bold=True, sans=True, align="center"))

    caption = str(spec.get("caption") or "四象限分析矩阵")
    return _make_scene("matrix_2x2", w, h, caption, prims)


def _eval_expr_samples(expr: str, x_min: float, x_max: float, n: int = 120) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for i in range(n + 1):
        x = x_min + (x_max - x_min) * i / n
        y = _eval_fn(expr, x)
        if y is not None and abs(y) < 1e5:
            out.append((x, y))
    if len(out) < 2:
        raise ValueError(f"曲线表达式在给定区间无足够有效采样点：{expr}")
    return out


def _compile_econ_curves(spec: dict[str, Any]) -> dict[str, Any]:
    """Compile Economics Supply/Demand, IS-LM, or Monopoly curves with equilibrium & surplus shading."""
    curves = spec.get("curves") or []
    if not 2 <= len(curves) <= 5:
        raise ValueError("经济学曲线图须提供 2–5 条曲线（如需求 D 与供给 S）")
    x_min = float(spec.get("x_min") if spec.get("x_min") is not None else 0.0)
    x_max = float(spec.get("x_max") if spec.get("x_max") is not None else 10.0)
    if x_max <= x_min:
        raise ValueError("x_max 须大于 x_min")

    w, h = 132.0, 68.0
    ml, mr, mt, mb = 16.0, 16.0, 8.0, 12.0
    pw, ph = w - ml - mr, h - mt - mb

    sampled: list[tuple[dict[str, Any], list[tuple[float, float]]]] = []
    all_ys: list[float] = []
    for c in curves:
        pts = _eval_expr_samples(str(c["expr"]), x_min, x_max, n=120)
        sampled.append((c, pts))
        all_ys.extend(y for _, y in pts)

    y_min = float(spec["y_min"]) if spec.get("y_min") is not None else min(0.0, min(all_ys))
    y_max = float(spec["y_max"]) if spec.get("y_max") is not None else max(all_ys) * 1.12
    if y_max <= y_min:
        y_max = y_min + 10.0

    def mx(x: float) -> float:
        return round(ml + (x - x_min) / (x_max - x_min) * pw, 2)

    def my(y: float) -> float:
        return round(mt + ph - (y - y_min) / (y_max - y_min) * ph, 2)

    prims: list[dict[str, Any]] = []

    # Solve primary equilibrium between curve 0 and curve 1 (sign-change linear interpolation)
    eq_pt: tuple[float, float] | None = None
    pts0, pts1 = sampled[0][1], sampled[1][1]
    if len(pts0) == len(pts1):
        for i in range(len(pts0) - 1):
            x_a, y0_a = pts0[i]
            x_b, y0_b = pts0[i + 1]
            y1_a = pts1[i][1]
            y1_b = pts1[i + 1][1]
            d_a, d_b = y0_a - y1_a, y0_b - y1_b
            if d_a == 0.0:
                eq_pt = (x_a, y0_a)
                break
            if d_a * d_b <= 0.0 and (d_b - d_a) != 0.0:
                t = -d_a / (d_b - d_a)
                ex = x_a + t * (x_b - x_a)
                ey = y0_a + t * (y0_b - y0_a)
                eq_pt = (ex, ey)
                break

    # Optional surplus shading around equilibrium
    if spec.get("shade_surplus") and eq_pt is not None:
        ex, ey = eq_pt
        cs_pts = [[mx(x_min), my(ey)]]
        for x, y in pts0:
            if x <= ex and y_min <= y <= y_max:
                cs_pts.append([mx(x), my(y)])
        cs_pts.append([mx(ex), my(ey)])
        if len(cs_pts) >= 3:
            prims.append(dict(op="polygon", pts=cs_pts, fill="navy_tint", stroke=0.0))
            prims.append(dict(op="label", x=mx(x_min + (ex - x_min) * 0.30), y=my(ey + (pts0[0][1] - ey) * 0.35), text="CS", size=8.0, color="navy", bold=True, anchor="center"))

        ps_pts = [[mx(x_min), my(ey)]]
        for x, y in pts1:
            if x <= ex and y_min <= y <= y_max:
                ps_pts.append([mx(x), my(y)])
        ps_pts.append([mx(ex), my(ey)])
        if len(ps_pts) >= 3:
            prims.append(dict(op="polygon", pts=ps_pts, fill="ivory", stroke=0.0))
            prims.append(dict(op="label", x=mx(x_min + (ex - x_min) * 0.30), y=my(ey - (ey - pts1[0][1]) * 0.35), text="PS", size=8.0, color="crimson", bold=True, anchor="center"))

    # Axes with arrows
    ax_x0 = mx(x_min)
    prims.append(dict(op="line", x1=ax_x0, y1=mt + ph, x2=ml + pw + 3.0, y2=mt + ph, color="ink", stroke=1.0))
    prims.append(dict(op="polygon", pts=_arrow_head(ax_x0, mt + ph, ml + pw + 4.0, mt + ph, 2.2), fill="ink", stroke=0.0))
    prims.append(dict(op="line", x1=ml, y1=mt + ph, x2=ml, y2=mt - 2.5, color="ink", stroke=1.0))
    prims.append(dict(op="polygon", pts=_arrow_head(ml, mt + ph, ml, mt - 3.5, 2.2), fill="ink", stroke=0.0))
    prims.append(dict(op="label", x=ml + pw + 5.5, y=mt + ph, text=str(spec.get("x_label") or "Q"), size=8.5, color="ink", bold=True, anchor="left"))
    prims.append(dict(op="label", x=ml, y=mt - 5.2, text=str(spec.get("y_label") or "P"), size=8.5, color="ink", bold=True, anchor="center"))
    prims.append(dict(op="label", x=ml - 2.5, y=mt + ph + 3.5, text="O", size=7.8, color="muted", anchor="right"))

    # Draw each curve + right-end label
    for idx, (c, pts) in enumerate(sampled):
        style = str(c.get("style") or ("primary" if idx == 0 else "accent" if idx == 1 else "dashed"))
        col = "navy" if style == "primary" else ("crimson" if style == "accent" else "muted")
        dashed = style == "dashed"
        clipped = [[mx(x), my(y)] for x, y in pts if y_min <= y <= y_max]
        if len(clipped) >= 2:
            prims.append(dict(op="polyline", pts=clipped, color=col, stroke=1.3 if not dashed else 1.0, dashed=dashed))
            lx, ly = clipped[-1]
            # Avoid touching bottom X-axis arrow when curve slopes down to y=0
            if ly > mt + ph - 5.0:
                prims.append(dict(op="label", x=max(ml + 4.0, lx - 3.0), y=ly - 4.5, text=str(c.get("label") or f"C{idx+1}"), size=8.2, color=col, bold=True, anchor="right"))
            else:
                prims.append(dict(op="label", x=min(w - 3.0, lx + 2.0), y=ly, text=str(c.get("label") or f"C{idx+1}"), size=8.2, color=col, bold=True, anchor="left"))

    # Highlight equilibrium point & dashed projections
    if eq_pt is not None:
        ex, ey = eq_pt
        px, py = mx(ex), my(ey)
        prims.append(dict(op="line", x1=px, y1=py, x2=px, y2=mt + ph, color="muted", stroke=0.65, dashed=True))
        prims.append(dict(op="line", x1=ml, y1=py, x2=px, y2=py, color="muted", stroke=0.65, dashed=True))
        prims.append(dict(op="circle", x=px, y=py, r=1.6, fill="crimson", color="white", stroke=0.4))
        eq_lbl = str(spec.get("eq_label") or f"E*({ex:.1f}, {ey:.1f})")
        prims.append(dict(op="label", x=px + 5.2, y=py + 0.5, text=eq_lbl, size=7.8, color="crimson", bold=True, anchor="left"))
        prims.append(dict(op="label", x=px, y=mt + ph + 4.2, text=f"Q*={ex:.1f}", size=7.4, color="ink", anchor="center"))
        prims.append(dict(op="label", x=ml - 2.0, y=py, text=f"P*={ey:.1f}", size=7.4, color="ink", anchor="right"))

    caption = str(spec.get("caption") or "市场供需均衡与剩余分析图")
    return _make_scene("econ_curves", w, h, caption, prims)


def _compile_fbd_forces(spec: dict[str, Any]) -> dict[str, Any]:
    """Compile a Physics/Engineering Free-Body Diagram (受力分析图) on flat or inclined plane."""
    forces = spec.get("forces") or []
    if not 1 <= len(forces) <= 10:
        raise ValueError("受力分析图须提供 1–10 个力矢量")
    deg = float(spec.get("incline_deg") or 0.0)
    if not 0.0 <= deg <= 60.0:
        raise ValueError("斜面倾角须在 0°–60° 之间")

    w, h = 128.0, 66.0
    cx, cy = w / 2.0, h / 2.0 + 3.0
    rad = math.radians(deg)
    prims: list[dict[str, Any]] = []

    # Draw ground / inclined plane surface
    if deg > 0.5:
        base_y = cy + 19.0
        # Wedge vertices: bottom-left, bottom-right, top-right
        x_left = cx - 42.0
        x_right = cx + 38.0
        rise = (x_right - x_left) * math.tan(rad)
        rise = min(rise, 44.0)
        actual_x_right = x_left + rise / max(math.tan(rad), 1e-4)
        prims.append(
            dict(
                op="polygon",
                pts=[[round(x_left, 2), round(base_y, 2)], [round(actual_x_right, 2), round(base_y, 2)], [round(actual_x_right, 2), round(base_y - rise, 2)]],
                fill="ivory",
                color="ink",
                stroke=0.85,
            )
        )
        # Re-center block cleanly on the middle of the slope
        mid_t = 0.50
        sx = x_left + mid_t * (actual_x_right - x_left)
        sy = base_y - mid_t * rise
        # Shift block center perpendicular above the slope by half-height (5.5mm)
        nx, ny = -math.sin(rad), -math.cos(rad)
        cx, cy = round(sx + nx * 6.0, 2), round(sy + ny * 6.0, 2)
        prims.append(dict(op="label", x=round(x_left + 12.0, 2), y=round(base_y - 2.6, 2), text=f"θ = {deg:g}°", size=7.6, color="muted", anchor="left"))
    else:
        surf_y = cy + 6.0
        prims.append(dict(op="line", x1=cx - 42.0, y1=surf_y, x2=cx + 42.0, y2=surf_y, color="ink", stroke=1.0))
        for hx in range(-38, 40, 6):
            prims.append(dict(op="line", x1=cx + hx, y1=surf_y, x2=cx + hx - 2.5, y2=surf_y + 3.2, color="muted", stroke=0.45))

    # Draw rotated block centered at (cx, cy)
    bw, bh = 16.0, 11.0
    ux, uy = math.cos(rad), -math.sin(rad)  # up-slope unit vector (screen y down)
    vx, vy = -math.sin(rad), -math.cos(rad)  # normal-outward unit vector
    corners = []
    for sx_s, sy_s in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        px = cx + sx_s * (bw / 2.0) * ux + sy_s * (bh / 2.0) * vx
        py = cy + sx_s * (bw / 2.0) * uy + sy_s * (bh / 2.0) * vy
        corners.append([round(px, 2), round(py, 2)])
    prims.append(dict(op="polygon", pts=corners, fill="navy_tint", color="navy", stroke=0.95))
    prims.append(dict(op="circle", x=cx, y=cy, r=1.1, fill="ink", color="ink", stroke=0.3))
    mass_lbl = str(spec.get("mass_label") or "m")
    prims.append(dict(op="label", x=cx + 3.2, y=cy + 3.0, text=mass_lbl, size=7.6, color="navy", bold=True, anchor="left"))

    # Draw force arrows
    lengths = [float(f.get("length", 1.0)) for f in forces]
    if min(lengths) <= 0:
        raise ValueError("力矢量长度应为正数")
    unit_len = min(18.0, (min(cx, cy, w-cx, h-cy) - 7.0) / max(lengths))
    for f in forces:
        ang_deg = float(f["angle_deg"])
        flen = float(f.get("length", 1.0)) * unit_len
        arad = math.radians(ang_deg)
        # Math polar angle -> screen coords (y inverted)
        tx = round(cx + flen * math.cos(arad), 2)
        ty = round(cy - flen * math.sin(arad), 2)
        style = str(f.get("style") or "primary")
        col = "crimson" if style == "accent" else ("muted" if style == "dashed" else "navy")
        dashed = style == "dashed"
        prims.append(dict(op="line", x1=cx, y1=cy, x2=tx, y2=ty, color=col, stroke=1.2 if not dashed else 0.85, dashed=dashed))
        prims.append(dict(op="polygon", pts=_arrow_head(cx, cy, tx, ty, 2.3), fill=col, stroke=0.0))
        if f.get("label"):
            lx = round(tx + 3.5 * math.cos(arad), 2)
            ly = round(ty - 3.5 * math.sin(arad), 2)
            anchor = "left" if math.cos(arad) > 0.25 else ("right" if math.cos(arad) < -0.25 else "center")
            prims.append(dict(op="label", x=lx, y=ly, text=str(f["label"]), size=8.2, color=col, bold=not dashed, anchor=anchor))

    caption = str(spec.get("caption") or "物体受力分析图 (FBD)")
    return _make_scene("fbd_forces", w, h, caption, prims)


def compile_diagram(spec: dict[str, Any]) -> dict[str, Any]:
    """Validate and compile a bounded DiagramSpec dict into a native Typst vector scene."""
    kind = spec.get("kind")
    if kind == "flipflop":
        from .logic_diagram import flipflop_scene
        return flipflop_scene(spec)
    if kind == "logic":
        from .logic_diagram import logic_scene
        return logic_scene(spec.get("expr") or "")
    if kind in ("beam", "timing", "rc_response"):
        from .engineering import engineering_scene
        return engineering_scene(spec)
    if kind == "function_plot":
        return _compile_function_plot(spec)
    if kind == "tree_graph":
        return _compile_tree_graph(spec)
    if kind == "distribution":
        return _compile_distribution(spec)
    if kind == "geometry_vectors":
        return _compile_geometry_vectors(spec)
    if kind == "timeline":
        return _compile_timeline(spec)
    if kind == "flowchart":
        return _compile_flowchart(spec)
    if kind == "matrix_2x2":
        return _compile_matrix_2x2(spec)
    if kind == "econ_curves":
        return _compile_econ_curves(spec)
    if kind == "fbd_forces":
        return _compile_fbd_forces(spec)
    raise ValueError(f"不支持的矢量图类型: {kind}")
