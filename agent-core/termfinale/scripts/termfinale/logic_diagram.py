"""Small combinational logic lessons. No execution or string-to-SymPy parsing."""

from __future__ import annotations

import ast
import itertools
import re

from .diagrams import _make_scene
from .engineering import _Canvas

_GATES = {ast.BitAnd: "&", ast.BitOr: "≥1", ast.BitXor: "=1"}


def _parse(expr):
    if not 1 <= len(expr) <= 80 or not re.fullmatch(r"[A-H~&|^() ]+", expr):
        raise ValueError("组合逻辑仅支持单字母 A–H、~ 非、& 与、^ 异或、| 或及括号")
    try:
        root = ast.parse(expr.strip(), mode="eval").body
    except SyntaxError as exc:
        raise ValueError("逻辑式缺少运算符或括号不配对") from exc
    names = set()
    leaves = 0

    def visit(node):
        nonlocal leaves
        if isinstance(node, ast.Name) and len(node.id) == 1:
            names.add(node.id)
            leaves += 1
            return 0
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Invert):
            return 1 + visit(node.operand)
        if isinstance(node, ast.BinOp) and type(node.op) in _GATES:
            return 1 + max(visit(node.left), visit(node.right))
        raise ValueError("逻辑变量须为单字母，乘积请写成 A & B")

    depth = visit(root)
    if not depth or len(names) > 4 or leaves > 8 or depth > 5:
        raise ValueError(
            "请用 1–4 个变量、最多 8 个输入端和 5 层逻辑门，复杂电路分级画图"
        )
    return root, sorted(names), leaves


def _evaluate(node, values):
    if isinstance(node, ast.Name):
        return values[node.id]
    if isinstance(node, ast.UnaryOp):
        return 1 - _evaluate(node.operand, values)
    a, b = _evaluate(node.left, values), _evaluate(node.right, values)
    return {ast.BitAnd: a & b, ast.BitOr: a | b, ast.BitXor: a ^ b}[type(node.op)]


def _draw_tree(c, node, x, ys):
    if isinstance(node, ast.Name):
        y = next(ys)
        c.label(4, y, node.id, "navy")
        return 7, y
    inv = isinstance(node, ast.UnaryOp)
    children = [node.operand] if inv else [node.left, node.right]
    points = [_draw_tree(c, n, x - 16, ys) for n in children]
    y = sum(p[1] for p in points) / len(points)
    for i, (u, v) in enumerate(points):
        target = y if inv else y + (-2 if i == 0 else 2)
        c.path([[u, v], [x - 3, v], [x - 3, target], [x, target]], "ink", 0.95)
    c.items.append(
        dict(
            op="rect", x=x, y=y - 3.6, w=9, h=7.2, stroke=1, color="navy", fill="ivory"
        )
    )
    c.label(x + 4.5, y, "1" if inv else _GATES[type(node.op)], "navy")
    if inv:
        c.items.append(
            dict(
                op="circle", x=x + 10, y=y, r=1, stroke=0.9, color="navy", fill="white"
            )
        )
    return x + (11 if inv else 9), y


def flipflop_scene(s):
    """One input sample per cycle, held stable around the active edge."""
    device = s["device"]
    names = {"D": "d", "T": "t", "JK": "jk"}[device]
    if {k for k in "dtjk" if s.get(k)} != set(names):
        raise ValueError(f"{device} 触发器只填写输入 {'、'.join(names)}")
    count = len(s[names[0]])
    if any(len(s[k]) != count for k in names):
        raise ValueError("J 与 K 的采样长度必须一致")
    q = s["initial"]
    falling = s["edge"] == "falling"
    values = []
    for i in range(count):
        if device == "D":
            q = int(s["d"][i])
        elif device == "T":
            q ^= int(s["t"][i])
        else:
            j, k = int(s["j"][i]), int(s["k"][i])
            q = j * (1 - q) + (1 - k) * q
        values.append(str(q))
    # Clock periods are split at the sampling edge. The next datum appears
    # on the inactive edge, half a period before the next sample.
    c = _Canvas()
    step = 112 / count
    output = "".join(values)
    samples = [("CLK", ("10" if falling else "01") * count)]
    samples.extend(
        (name.upper(), "".join(bit * 2 for bit in s[name])) for name in names
    )
    samples.append(("Q", str(s["initial"]) + "".join(bit * 2 for bit in output)[:-1]))
    for i in range(count):
        x = 18 + step * (i + 0.5)
        c.line(x, 7, x, len(samples) * 16 + 4, "muted", 0.65, True)
        c.label(x, 3, str(i + 1), "muted", size=7.8)
        c.label(x + step * 0.25, len(samples) * 16 + 9, output[i], "crimson", size=8)
    for i, (name, trace) in enumerate(samples):
        y = 17 + i * 16
        color = "crimson" if name == "Q" else "navy"
        c.label(8, y - 4, name, color)
        points = []
        for j, bit in enumerate(trace):
            h = y - 8 * int(bit)
            points.extend([[18 + j * step / 2, h], [18 + (j + 1) * step / 2, h]])
        c.path(points, color)
    edge = "下降沿" if falling else "上升沿"
    return _make_scene(
        "flipflop",
        138,
        len(samples) * 16 + 14,
        f"{device} 触发器 · {edge}采样，初始 Q = {s['initial']}（忽略延时）",
        c.items,
        dict(initial=s["initial"], q_after=output, edge=s["edge"]),
    )


def logic_scene(expr):
    from sympy import Symbol
    from sympy.logic.boolalg import SOPform

    root, names, count = _parse(expr)
    rows = list(itertools.product((0, 1), repeat=len(names)))
    outputs = [_evaluate(root, dict(zip(names, row))) for row in rows]
    ones = [i for i, value in enumerate(outputs) if value]
    symbols = [Symbol(n) for n in names]
    sop = SOPform(symbols, ones)
    # Cross-check every assignment against the independently represented reduced form.
    if any(
        int(bool(sop.xreplace(dict(zip(symbols, row))))) != v
        for row, v in zip(rows, outputs)
    ):
        raise ValueError("化简结果未通过真值表核对")
    simplified = str(sop).replace("True", "1").replace("False", "0")
    c = _Canvas()
    c.label(2, 3, "门电路   同名输入为同一信号", "navy", "left")
    end, y = _draw_tree(c, root, 74, iter(11 + 9 * i for i in range(count)))
    c.line(end, y, 89, y, "crimson", 1.1)
    c.label(92, y, "Y", "crimson")
    c.label(99, 3, "真值表", "navy", "left")
    for j, name in enumerate([*names, "Y"]):
        x = 102 + j * 8.5
        col = "crimson" if name == "Y" else "ink"
        c.label(x, 9, name, col)
        for i, row in enumerate(rows):
            c.label(x, 15 + i * 4.6, str(outputs[i] if name == "Y" else row[j]), col)
    c.line(98, 12, 140, 12, "navy")
    bottom = 18 + 9 * (count - 1)
    if len(names) > 1:
        split = len(names) // 2
        gray = {1: ["0", "1"], 2: ["00", "01", "11", "10"]}
        row_bits, cols = gray[split], gray[len(names) - split]
        c.label(2, bottom + 1, "卡诺图", "navy", "left")
        c.label(
            2,
            bottom + 8,
            f"行 {''.join(names[:split])}   列 {''.join(names[split:])}",
            "muted",
            "left",
        )
        for j, bits in enumerate(cols):
            c.label(45 + j * 11, bottom + 1, bits, "muted")
        for i, rb in enumerate(row_bits):
            cy = bottom + 7 + i * 6
            c.label(34, cy, rb, "muted")
            for j, cb in enumerate(cols):
                cx = 45 + j * 11
                val = outputs[int(rb + cb, 2)]
                c.items.append(
                    dict(
                        op="rect",
                        x=cx - 5.5,
                        y=cy - 3,
                        w=11,
                        h=6,
                        stroke=0.6,
                        color="hairline",
                        fill="navy_tint" if val else "white",
                    )
                )
                c.label(cx, cy, str(val), "crimson" if val else "muted")
        bottom += 6 * len(row_bits) + 6
    bottom = max(bottom, 19 + 4.6 * (len(rows) - 1))
    c.label(
        2,
        bottom + 3,
        "& 与     ≥1 或     =1 异或     1 加输出小圆圈表示非门",
        "muted",
        "left",
        7.6,
    )
    # Long formulas are displayed as plain text instead of interpreted math.
    for label, formula in (("原式", expr), ("与或式", simplified)):
        for i in range(0, len(formula), 54):
            bottom += 6
            c.label(
                2,
                bottom + 4,
                (label + "   Y = " if not i else "     ") + formula[i : i + 54],
                "navy",
                "left",
                8.1,
            )
    return _make_scene(
        "logic",
        142,
        bottom + 9,
        "组合逻辑与逐行核对",
        c.items,
        dict(
            inputs=names,
            output_bits="".join(map(str, outputs)),
            minterms=ones,
            sop=simplified,
        ),
    )
