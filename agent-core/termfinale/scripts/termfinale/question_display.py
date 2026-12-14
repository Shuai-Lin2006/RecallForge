"""Offline MathML for the bounded calculus language after successful audit."""

import ast
from html import escape


def _expression(node, parent=0):
    if isinstance(node, ast.Name) and node.id in ("x", "y"):
        return f"<mi>{node.id}</mi>"
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return f"<mn>{node.value}</mn>"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = "<mo>−</mo>" + _expression(node.operand, 4)
        precedence = 3
    elif isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Div):
            return f"<mfrac>{_expression(node.left)}{_expression(node.right)}</mfrac>"
        if isinstance(node.op, ast.Pow):
            inner = f"<msup>{_expression(node.left, 5)}{_expression(node.right)}</msup>"
            precedence = 4
        else:
            precedence, op = {ast.Add: (1, "+"), ast.Sub: (1, "−"), ast.Mult: (2, "·")}[
                type(node.op)
            ]
            inner = (
                _expression(node.left, precedence)
                + f"<mo>{op}</mo>"
                + _expression(node.right, precedence + 1)
            )
    else:
        raise ValueError("不支持的数学表达式")
    if precedence < parent:
        inner = f"<mo>(</mo>{inner}<mo>)</mo>"
    return f"<mrow>{inner}</mrow>"


def formula(item, checked):
    if not checked.get("stem"):
        return ""
    spec = item.verification
    expr = _expression(ast.parse(spec.expr, mode="eval").body)
    x = escape(str(spec.at if spec.at is not None else 0))
    if spec.op == "implicit":
        text = f"{expr}<mo>=</mo><mn>0</mn><mspace width='1em'/><mtext>({x}, {escape(str(spec.y))})</mtext>"
    else:
        text = f"<mtext>f(x)</mtext><mo>=</mo>{expr}<mspace width='1em'/><mi>x</mi><mo>=</mo><mn>{x}</mn>"
    return f'<math display="block" xmlns="http://www.w3.org/1998/Math/MathML">{text}</math>'
