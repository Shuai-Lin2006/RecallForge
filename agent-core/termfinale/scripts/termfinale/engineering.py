"""Lecture-only worked diagrams. Use the same primitives for paper and offline HTML."""

from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation
from statistics import linear_regression

from .diagrams import _arrow_head, _label_width, _make_scene


def _num(x):
    return f"{x:.5g}" if x else "0"


class _Canvas:
    def __init__(self):
        self.items = []

    def line(self, x, y, u, v, color="hairline", width=0.65, dashed=False):
        self.items.append(
            dict(
                op="line",
                x1=x,
                y1=y,
                x2=u,
                y2=v,
                color=color,
                stroke=width,
                dashed=dashed,
            )
        )

    def label(self, x, y, text, color="ink", anchor="center", size=8.6):
        self.items.append(
            dict(op="label", x=x, y=y, text=text, color=color, anchor=anchor, size=size)
        )

    def path(self, pts, color="navy", width=1.35):
        self.items.append(dict(op="polyline", pts=pts, color=color, stroke=width))

    def dot(self, x, y, color="crimson"):
        self.items.append(dict(op="circle", x=x, y=y, r=1.15, fill=color, stroke=0))

    def arrow(self, x, y, end):
        self.line(x, y, x, end, "crimson", 1.1)
        self.items.append(
            dict(op="polygon", pts=_arrow_head(x, y, x, end), fill="crimson", stroke=0)
        )


def _beam(s):
    """Simply supported or left-clamped, one downward force OR full-span UDL."""
    span, p, a, q = s["span_m"], s.get("point_kn"), s.get("at_m"), s.get("udl_kn_m")
    fixed = s["support"] == "cantilever"
    if (p is None) == (q is None) or (p is None) != (a is None):
        raise ValueError("请选一种向下载荷：point_kn 和 at_m，或全跨均布 udl_kn_m")
    if p and (a > span or (not fixed and a == span)):
        raise ValueError("集中力位置从左端量起，须在跨内，悬臂梁可取自由端")
    total = p or q * span
    arm = a or span / 2
    rb = 0 if fixed else total * arm / span
    ra = total if fixed else total * (span - arm) / span
    peak = -(total * arm) if fixed else (ra * arm if p else q * span**2 / 8)
    c = _Canvas()
    left, right = 25, 132

    def x(d):
        return left + (right - left) * d / span

    c.label(3, 16, "载荷", "muted", "left")
    c.line(left, 16, right, 16, "ink", 2)
    if fixed:
        c.line(left, 10, left, 22, "ink", 1.6)
        for y in range(10, 22, 2):
            c.line(left, y, left - 2, y + 1.5, "muted")
    else:
        for end in (left, right):
            c.path([[end - 3, 20], [end, 16], [end + 3, 20], [end - 3, 20]], "ink", 0.9)
            if end == right:
                c.line(end - 4, 21.2, end + 4, 21.2, "ink")
    if p:
        c.arrow(x(a), 6, 15.8)
        c.label(min(110, max(18, x(a) - 10)), 3, f"{_num(p)} kN", "crimson", "left")
    else:
        c.label(65, 3, f"q = {_num(q)} kN/m", "crimson", "left")
        c.line(left, 6, right, 6, "crimson")
        for i in range(11):
            c.arrow(x(i * span / 10), 6, 15.8)
    c.label(left, 25, "A", "navy")
    c.label(right, 25, "B", "navy")
    c.label(
        43,
        25,
        f"L = {_num(span)} m" + (f"     载荷距 A  {_num(a)} m" if p else ""),
        "ink",
        "left",
    )
    c.label(3, 41, "V / kN", "muted", "left")
    c.label(3, 69, "M / kN·m", "muted", "left")
    for y in (41, 69):
        c.line(left, y, right, y, "muted")
    for u in (left, x(arm), right):
        c.line(u, 29, u, 79, dashed=True)
    # Positive shear = upward resultant to the left; sagging moments positive.
    scale = 9 / max(ra, rb)
    shear = [[left, 41], [left, 41 - ra * scale]]
    if p:
        shear.extend([[x(a), 41 - ra * scale], [x(a), 41 + rb * scale]])
    shear.extend([[right, 41 + rb * scale], [right, 41]])
    c.path(shear)
    c.label(3, 55, f"左反力  {_num(ra)} kN", "navy", "left")
    if not fixed:
        c.label(80, 55, f"右反力  {_num(rb)} kN", "navy", "left")
    if p:
        moment = (
            [[left, 78], [x(a), 69], [right, 69]]
            if fixed
            else [[left, 69], [x(a), 60], [right, 69]]
        )
    else:
        moment = [
            [x(t * span), 69 + 9 * (1 - t) ** 2 if fixed else 69 - 36 * t * (1 - t)]
            for t in (i / 64 for i in range(65))
        ]
    c.path(moment, "crimson")
    c.dot(left if fixed else x(arm), 78 if fixed else 60)
    c.label(3, 84, f"弯矩极值  {_num(peak)} kN·m      正弯矩向上画", "crimson", "left")
    title = ("左端固定悬臂梁" if fixed else "简支梁") + "的剪力图与弯矩图"
    readings = dict(left_kn=ra, moment_kn_m=peak, peak_at_m=0 if fixed else arm)
    if not fixed:
        readings["right_kn"] = rb
    return _make_scene("beam", 142, 88, title, c.items, readings)


def _timing(s):
    gate, a, b = s["gate"], s.get("a"), s.get("b")
    unary = gate == "NOT"
    default_inputs = a is None and b is None
    if default_inputs:
        a, b = ("01", None) if unary else ("0011", "0101")
    if not a or (unary and b) or (not unary and (not b or len(a) != len(b))):
        raise ValueError(
            "NOT 只填 a，双输入门须同时给等长 a、b，或都省略查看全部输入组合"
        )
    signals = [("A", a)]
    if unary:
        out = a.translate(str.maketrans("10", "01"))
    else:
        signals.append(("B", b))
        table = {
            "AND": "0001",
            "OR": "0111",
            "XOR": "0110",
            "NAND": "1110",
            "NOR": "1000",
            "XNOR": "1001",
        }[gate]
        out = "".join(table[int(i + j, 2)] for i, j in zip(a, b))
    signals.append(("Y", out))
    c = _Canvas()
    step = 112 / len(a)
    for j in range(len(a) + 1):
        c.line(18 + j * step, 3, 18 + j * step, 19 * len(signals), dashed=True)
    for i, (name, values) in enumerate(signals):
        y = 16 + 19 * i
        color = "crimson" if name == "Y" else "navy"
        c.label(6, y - 4, name, color, size=10)
        pts = []
        for j, bit in enumerate(values):
            h = y - 8 * int(bit)
            pts.extend([[18 + j * step, h], [18 + (j + 1) * step, h]])
            c.label(18 + (j + 0.5) * step, y - 12, bit, color)
        c.path(pts, color)
    return _make_scene(
        "timing",
        137,
        19 * len(signals) + 1,
        f"{gate} 门时序" + ("示例" if default_inputs else "") + "（等长时段，忽略传播延迟）",
        c.items,
        readings=dict(signals),
    )


def _rc(s):
    v = s["voltage_v"]
    tau = s["r_ohm"] * s["c_uf"] / 1000  # ms
    charge = s["mode"] == "charge"

    def fraction(t):
        return -math.expm1(-t) if charge else math.exp(-t)

    c = _Canvas()
    c.label(
        3,
        3,
        f"电容电压 / V       R = {_num(s['r_ohm'])} Ω     C = {_num(s['c_uf'])} μF",
        "ink",
        "left",
    )
    for i in range(6):
        u = 23 + i * 21
        c.line(u, 11, u, 51)
        c.label(u, 56, str(i) + "τ" if i else "0", "muted")
    c.line(23, 11, 128, 11, "muted", dashed=True)
    c.line(23, 51, 128, 51, "ink")
    c.label(21, 11, _num(v), "navy", "right")
    c.label(21, 51, "0", "muted", "right")
    c.path([[23 + i * 1.05, 51 - 40 * fraction(i / 20)] for i in range(101)])
    y = 51 - 40 * fraction(1)
    c.line(44, y, 44, 51, "crimson", dashed=True)
    c.dot(44, y)
    c.label(
        51,
        y + (6 if charge else -6),
        f"t = τ 时  {_num(v * fraction(1))} V",
        "crimson",
        "left",
    )
    c.label(23, 63, f"时间常数  τ = {_num(tau)} ms", "navy", "left")
    return _make_scene(
        "rc_response",
        138,
        67,
        "一阶 RC " + ("零初压充电" if charge else "自然放电"),
        c.items,
        readings=dict(tau_ms=tau, voltage_at_tau_v=v * fraction(1)),
    )


def engineering_scene(spec):
    return {"beam": _beam, "timing": _timing, "rc_response": _rc}[spec["kind"]](spec)


def table_scene(table):
    """Plot the actual cells, preserving replicates and never fitting by default."""
    if len(table.headers) != 2 or any(_label_width(h) > 20 for h in table.headers):
        raise ValueError("绘图需要两列，表头用简短变量和单位")
    if len(table.rows) < 2:
        raise ValueError("绘图至少需要两行数据")
    data = []
    for i, row in enumerate(table.rows, 1):
        if any(
            not re.fullmatch(
                r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", t
            )
            for t in row
        ):
            raise ValueError(
                f"第 {i} 行不是纯数值，单位请放表头；缺测或低于检出限不能当零"
            )
        try:
            pair = tuple(map(Decimal, row))
            if any(
                v and not Decimal("1e-12") <= v.copy_abs() <= Decimal("1e12")
                for v in pair
            ):
                raise InvalidOperation
        except InvalidOperation as exc:
            raise ValueError(f"第 {i} 行数值超出绘图范围，请换算单位") from exc
        data.append(tuple(map(float, pair)))
    xs, ys = zip(*data)
    if min(xs) == max(xs):
        raise ValueError("横坐标完全相同，请检查数据列")
    mode = table.plot
    if mode == "line" and any(a >= b for a, b in zip(xs, xs[1:])):
        raise ValueError("折线图的横坐标须严格递增，重复测量请用散点图")
    line = []
    readings = {}
    if mode == "linear":
        if len(data) < 3 or min(ys) == max(ys):
            raise ValueError("线性拟合至少需要三行，且纵坐标不能全部相同")
        slope, offset = linear_regression(xs, ys)
        line = [(x, slope * x + offset) for x in (min(xs), max(xs))]
        avg = math.fsum(ys) / len(ys)
        r2 = 1 - math.fsum((y - slope * x - offset) ** 2 for x, y in data) / math.fsum(
            (y - avg) ** 2 for y in ys
        )
    c = _Canvas()

    def axis(vals, start, end, vertical):
        lo, hi = min(vals), max(vals)
        if lo == hi:
            pad = abs(lo) * 0.1 or 1
            lo, hi = lo - pad, hi + pad
        ticks = [_num(lo + (hi - lo) * i / 4) for i in range(5)]
        if len(set(ticks)) != 5:
            raise ValueError("刻度间距太小，先选取相对基准或换算单位")
        for i, t in enumerate(ticks):
            pos = start + (end - start) * i / 4
            if vertical:
                c.line(24, pos, 126, pos)
                c.label(22, pos, t, "muted", "right", 7.5)
            else:
                c.line(pos, 10, pos, 54)
                c.label(pos, 59, t, "muted", size=7.5)
        return lambda v: start + (v - lo) / (hi - lo) * (end - start)

    mx = axis(xs, 24, 126, False)
    my = axis([*ys, *(y for _, y in line)], 54, 10, True)
    c.label(3, 3, table.headers[1], "navy", "left")
    c.label(73, 66, table.headers[0], "navy", "left")
    if mode == "linear":
        c.path([[mx(x), my(y)] for x, y in line])
        sign = "+" if offset >= 0 else "−"
        c.label(
            6,
            74,
            f"y = {_num(slope)} x {sign} {_num(abs(offset))}       R² = {r2:.5f}       n = {len(data)}",
            "navy",
            "left",
        )
        readings.update(slope=slope, intercept=offset, r_squared=r2, n=len(data))
        if table.inverse_y is not None:
            y = table.inverse_y
            if not slope or r2 <= 0:
                raise ValueError("拟合线不能可靠反求横坐标")
            x = (y - offset) / slope
            eps = 1e-12 * (max(xs) - min(xs))
            if not min(xs) - eps <= x <= max(xs) + eps:
                raise ValueError("反求值超出标定区间，请去掉 inverse_y 并说明不能外推")
            x = min(max(x, min(xs)), max(xs))
            readings.update(inverse_y=y, inverse_x=x)
            c.line(24, my(y), mx(x), my(y), "crimson", 1, True)
            c.line(mx(x), my(y), mx(x), 54, "crimson", 1, True)
            c.dot(mx(x), my(y), "navy")
            c.label(
                6,
                82,
                f"读数 y = {_num(y)}     区间内反求 x ≈ {_num(x)}",
                "crimson",
                "left",
            )
    if mode == "line":
        c.path([[mx(x), my(y)] for x, y in data])
    for x, y in data:
        c.dot(mx(x), my(y))
    title = {
        "linear": "最小二乘直线拟合（含截距）",
        "scatter": "数据散点图",
        "line": "按原表顺序连线",
    }[mode]
    height = 87 if table.inverse_y is not None else (79 if line else 70)
    return _make_scene("data_plot", 140, height, title, c.items, readings)
