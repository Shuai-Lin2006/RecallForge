"""Bounded rational arithmetic. Never pass user text to eval, sympify or Typst."""

import ast
import re
from fractions import Fraction
import sympy as sp
from .contracts import Problem

X, Y = sp.symbols("x y", real=True)


def expression(text, point):
    if len(text) > 110 or not re.fullmatch(r"[xy0-9+*/() -]+", text):
        raise ValueError("只支持 x、y、整数与四则、** 非负整数幂")
    try:
        tree = ast.parse(text, mode="eval").body
    except SyntaxError:
        raise ValueError("算式语法错误") from None
    if sum(1 for _ in ast.walk(tree)) > 60:
        raise ValueError("算式过长")

    def go(t):
        if (
            isinstance(t, ast.Constant)
            and type(t.value) is int
            and abs(t.value) <= 10000
        ):
            return sp.Integer(t.value), str(t.value), 1, 5, "num"
        if isinstance(t, ast.Name) and t.id in ("x", "y"):
            if t.id == "y" and Y not in point:
                raise ValueError("单变量题只能使用 x")
            return (X if t.id == "x" else Y), t.id, 1, 5, "var"
        if isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.USub):
            a, sa, c, pa, _ = go(t.operand)
            return -a, "-" + (f"({sa})" if pa <= 3 else sa), c, 3, "unary"
        if not isinstance(t, ast.BinOp):
            raise ValueError("未知运算")
        a, sa, c, pa, ka = go(t.left)
        b, sb, d, pb, kb = go(t.right)
        if isinstance(t.op, ast.Pow):
            if not isinstance(t.right, ast.Constant) or not 1 <= b <= 6 or c * b > 26:
                raise ValueError("指数超限")
            return a**b, (f"({sa})" if pa < 5 else sa) + "^" + sb, int(c * b), 4, "pow"
        if c + d > 26:
            raise ValueError("算式复杂度超限")
        if isinstance(t.op, ast.Div):
            if b.subs(point) == 0:
                raise ValueError("代入点分母为零")
            return a / b, f"frac({sa}, {sb})", c + d, 4, "div"
        if isinstance(t.op, ast.Mult):
            left_s = f"({sa})" if pa < 2 else sa
            right_s = f"({sb})" if pb <= 3 else sb
            # Use clean textbook juxtaposition for 2x, 3(x+1), xy, (x+1)(x^2+2);
            # keep explicit dot only when two numbers or a fraction/numeric right factor meet.
            need_dot = (
                kb == "num"
                or ka == "div"
                or kb == "div"
                or (ka == "num" and pb <= 3 and kb == "unary")
            )
            sep = " dot " if need_dot else " "
            return a * b, left_s + sep + right_s, c + d, 2, "mul"
        if isinstance(t.op, ast.Add):
            return a + b, sa + " + " + sb, c + d, 1, "add"
        if isinstance(t.op, ast.Sub):
            return a - b, sa + " - " + (f"({sb})" if pb == 1 else sb), c + d, 1, "sub"
        raise ValueError("不支持的运算")

    a, s, _, _, _ = go(tree)
    return a, s


def solve(q: Problem):
    if q.op == "open":
        return dict(status="manual", prompt=q.expr)
    point = {X: q.at}
    if q.y is not None:
        point[Y] = q.y
    f, typeset = expression(q.expr, point)
    if q.op == "implicit":
        if f.subs(point) != 0:
            raise ValueError("给定点不在曲线上")
        if sp.diff(f, Y).subs(point) == 0:
            raise ValueError("该点不能直接除以偏导数")
        expected = -sp.diff(f, X) / sp.diff(f, Y)
        stem = f"{typeset} = 0 , quad ({q.at}, {q.y})"
    elif q.op == "derivative":
        expected = sp.diff(f, X)
        stem = f"f(x) = {typeset} , quad x = {q.at}"
    else:
        expected = f
        stem = f"f(x) = {typeset} , quad x = {q.at}"
    value = expected.subs(point)
    if not value.is_Rational:
        raise ValueError("不在有理数验证域")
    if not re.fullmatch(r"-?[0-9]{1,14}(?:[./][0-9]{1,14})?", q.answer):
        raise ValueError("答案应为有理数")
    try:
        given = Fraction(q.answer)
    except ZeroDivisionError:
        raise ValueError("无效分数") from None
    correct = sp.Rational(given.numerator, given.denominator) == value
    proof = None
    formula_ok = None
    if q.formula:
        claimed, proof = expression(q.formula, point)
        formula_ok = sp.cancel(expected - claimed) == 0
        proof = (
            {"implicit": "y'", "derivative": "f'(x)", "value": "f(x)"}[q.op]
            + " = "
            + proof
        )
    return dict(
        status="verified" if correct and formula_ok is not False else "wrong",
        expected=str(value),
        answer_ok=bool(correct),
        formula_ok=formula_ok,
        stem=stem,
        proof=proof,
    )
