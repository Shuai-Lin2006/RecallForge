"""Extensible, honest, deterministic multi-discipline verifier registry (RC1).

Never executes arbitrary model code (no eval/exec/sympify on untrusted strings).
Strict three-tier honesty contract:
- status='verified': independently computed & proved by a deterministic solver
  (sympy_calculus, sympy_algebra, sympy_linalg, numeric_unit, stats_prob, boolean_bitwise).
- status='key_checked': author-supplied objective key (objective_key) validated for
  syntax/range and auto-gradable via `tf grade`, explicitly NOT independently proved.
- status='manual': open-ended essay/proof/case study requiring human grading.
"""

from __future__ import annotations

import ast
from functools import lru_cache
import math
import re
import statistics
from collections.abc import Sequence
from fractions import Fraction
from typing import Any, Protocol
import sympy as sp
from .chem_rdkit import grade_organic_chem, verify_organic_chem
from .nonstem_verifiers import (
    FinanceAccountingVerifier,
    grade_finance_accounting,
)
from .quantities import evaluate, parse_quantity
from .science_verifiers import (
    ChemistryStoichVerifier,
    CodeTestVerifier,
    ScipyStatsVerifier,
    Z3LogicVerifier,
    grade_chemistry_stoich,
    grade_code_test,
    grade_logic_smt,
    grade_scipy_stats,
)
from .verify import expression as calc_expression


class Verifier(Protocol):
    name: str
    discipline: str
    deterministic: bool
    independent_proof: bool
    auto_gradable: bool

    def verify(
        self,
        spec: dict[str, Any],
        answer: str,
        prompt: str = "",
        options: Sequence[str] = (),
    ) -> dict[str, Any]: ...


# --- 1. SymPy Calculus Verifier (preserves G1/G1.1 rational derivative/implicit/value) ---


class SympyCalculusVerifier:
    name = "sympy_calculus"
    discipline = "mathematics"
    deterministic = True
    independent_proof = True
    auto_gradable = True

    def verify(
        self,
        spec: dict[str, Any],
        answer: str,
        prompt: str = "",
        options: Sequence[str] = (),
    ) -> dict[str, Any]:
        from .contracts import Problem
        from .verify import solve

        op = spec.get("op", "derivative")
        q = Problem(
            op=op,
            expr=spec["expr"],
            at=spec.get("at", 0),
            y=spec.get("y"),
            formula=spec.get("formula"),
            answer=answer,
            steps=["步骤一：按求导或代入法则展开。", "步骤二：化简求值。"],
            level=1,
        )
        res = solve(q)
        res["verifier"] = self.name
        return res


# --- 2. SymPy Algebraic Equivalence Verifier (safe multi-variable bounded AST) ---

_ALG_VARS = {
    name: sp.Symbol(name, real=True)
    for name in ("x", "y", "z", "t", "a", "b", "c", "n", "r", "u", "v", "w")
}


def _safe_algebra_expr(text: str) -> tuple[sp.Expr, str]:
    clean = text.strip().replace("−", "-")
    if len(clean) > 120 or not re.fullmatch(r"[xyztabcnruvw0-9+*/() .-]+", clean):
        raise ValueError("代数表达式仅支持常见单字母变量、数字与 + - * / **")
    try:
        tree = ast.parse(clean, mode="eval").body
    except SyntaxError:
        raise ValueError("代数表达式语法错误") from None
    if sum(1 for _ in ast.walk(tree)) > 70:
        raise ValueError("代数表达式过长")

    # Bound expanded degree before SymPy constructs any powers.
    def cost(node):
        if isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Pow):
                if not isinstance(node.right, ast.Constant) or type(node.right.value) is not int or not 1 <= node.right.value <= 6:
                    raise ValueError("指数须为 1–6 的整数")
                return cost(node.left) * node.right.value
            return cost(node.left) + cost(node.right)
        return sum(map(cost, ast.iter_child_nodes(node))) if isinstance(node, ast.UnaryOp) else 1

    if cost(tree) > 40:
        raise ValueError("代数展开复杂度超限")

    def walk(node) -> tuple[sp.Expr, str, int]:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            if isinstance(node.value, bool) or abs(float(node.value)) > 1e6:
                raise ValueError("常量超限")
            val = (
                sp.Integer(node.value)
                if isinstance(node.value, int)
                else sp.Rational(ast.get_source_segment(clean, node))
            )
            return val, str(node.value), 5
        if isinstance(node, ast.Name) and node.id in _ALG_VARS:
            return _ALG_VARS[node.id], node.id, 5
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            a, sa, pa = walk(node.operand)
            return -a, "-" + (f"({sa})" if pa <= 3 else sa), 3
        if not isinstance(node, ast.BinOp):
            raise ValueError("不支持的代数运算")
        a, sa, pa = walk(node.left)
        b, sb, pb = walk(node.right)
        if isinstance(node.op, ast.Pow):
            if not b.is_Integer or not 1 <= int(b) <= 6:
                raise ValueError("代数指数须为 1–6 的整数")
            return a**b, (f"({sa})" if pa < 5 else sa) + "^" + sb, 4
        if isinstance(node.op, ast.Div):
            if b == 0:
                raise ValueError("代数分母不可为零")
            return a / b, f"frac({sa}, {sb})", 4
        if isinstance(node.op, ast.Mult):
            ls = f"({sa})" if pa < 2 else sa
            rs = f"({sb})" if pb <= 3 else sb
            return a * b, f"{ls} {rs}", 2
        if isinstance(node.op, ast.Add):
            return a + b, f"{sa} + {sb}", 1
        if isinstance(node.op, ast.Sub):
            return a - b, f"{sa} - " + (f"({sb})" if pb == 1 else sb), 1
        raise ValueError("不支持的代数运算")

    expr, typ, _ = walk(tree)
    return expr, typ


class SympyAlgebraVerifier:
    name = "sympy_algebra"
    discipline = "mathematics"
    deterministic = True
    independent_proof = True
    auto_gradable = True

    def verify(
        self,
        spec: dict[str, Any],
        answer: str,
        prompt: str = "",
        options: Sequence[str] = (),
    ) -> dict[str, Any]:
        lhs_raw = spec.get("lhs") or spec.get("expr")
        if not lhs_raw or not answer.strip():
            raise ValueError("sympy_algebra 需要 lhs 与 answer")
        lhs, lhs_typ = _safe_algebra_expr(str(lhs_raw))
        ans_expr, ans_typ = _safe_algebra_expr(str(answer))
        ans_ok = bool(sp.simplify(sp.cancel(lhs - ans_expr)) == 0)

        rhs_raw = spec.get("rhs")
        rhs_ok = True
        if rhs_raw is not None and str(rhs_raw).strip():
            rhs_expr, _ = _safe_algebra_expr(str(rhs_raw))
            rhs_ok = bool(sp.simplify(sp.cancel(lhs - rhs_expr)) == 0)

        ok = ans_ok and rhs_ok
        repeated = ast.dump(
            ast.parse(str(lhs_raw).strip().replace("−", "-"), mode="eval")
        ) == ast.dump(ast.parse(answer.strip().replace("−", "-"), mode="eval"))
        return dict(
            tautology_warning=repeated,
            status=("manual" if repeated else "verified") if ok else "wrong",
            verifier=self.name,
            expected=str(rhs_raw).strip() if rhs_raw else answer.strip(),
            answer_ok=ans_ok,
            formula_ok=rhs_ok,
            stem=None,
            proof=f"{lhs_typ} = {ans_typ}" if ok else None,
        )


# --- 3. SymPy Linear Algebra Verifier (det / trace / rank / solve Ax=b / eigenvalues) ---


def _parse_rational_scalar(v: Any) -> sp.Rational:
    if isinstance(v, bool):
        raise ValueError("矩阵元素不可为布尔值")
    if isinstance(v, int):
        if abs(v) > 10**6:
            raise ValueError("矩阵元素超限")
        return sp.Rational(v)
    if isinstance(v, float):
        if not math.isfinite(v) or abs(v) > 10**6:
            raise ValueError("矩阵元素超限")
        return sp.Rational(str(v))
    if isinstance(v, str):
        s = v.strip().replace("−", "-")
        if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d+)?|\d+/\d+)", s):
            raise ValueError(f"非法矩阵数值: {v}")
        f = Fraction(s)
        if abs(f) > 10**6:
            raise ValueError("矩阵元素超限")
        return sp.Rational(f.numerator, f.denominator)
    raise ValueError(f"不支持的矩阵元素类型: {type(v).__name__}")


def _parse_matrix(raw: Any) -> sp.Matrix:
    if not isinstance(raw, list) or not (1 <= len(raw) <= 6):
        raise ValueError("矩阵行数须在 1–6 之间")
    cols = len(raw[0]) if isinstance(raw[0], list) else 0
    if not (1 <= cols <= 6):
        raise ValueError("矩阵列数须在 1–6 之间")
    rows: list[list[sp.Rational]] = []
    for r in raw:
        if not isinstance(r, list) or len(r) != cols:
            raise ValueError("矩阵每行列数必须一致")
        rows.append([_parse_rational_scalar(x) for x in r])
    return sp.Matrix(rows)


def _parse_rational_sequence(text: str, *, solution: bool = False) -> list[Fraction]:
    cleaned = text.strip().replace("−", "-").strip("()[]{}")
    cleaned = re.sub(r"\s*=\s*", "=", cleaned)
    parts = [p.strip() for p in re.split(r"[,，;；\s]+", cleaned) if p.strip()]
    if not parts:
        raise ValueError("向量或特征值答案为空")
    if solution and any("=" in p for p in parts):
        if not all(p.count("=") == 1 for p in parts):
            raise ValueError("解向量不可混用有标号和无标号的分量")
        labeled = {p.split("=")[0]: p.split("=")[1] for p in parts}
        for labels in ([f"x{i+1}" for i in range(len(parts))], list("xyz"[:len(parts)])):
            if len(labels) == len(parts) and set(labels) == set(labeled):
                parts = [labeled[label] for label in labels]
                break
        else:
            raise ValueError("请使用不重复的 x1, x2 等分量标号或按顺序填写解向量")
    out: list[Fraction] = []
    for p in parts:
        # Allow labeled forms like x1=2 or x=3/2
        if "=" in p:
            p = p.split("=", 1)[1].strip()
        if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d+)?|\d+/\d+)", p):
            raise ValueError(f"无法解析有理数值: {p}")
        try:
            out.append(Fraction(p))
        except ZeroDivisionError:
            raise ValueError("有理数分母不可为零") from None
    return out


def _fmt_rational(r: sp.Rational | Fraction) -> str:
    f = Fraction(int(r.p), int(r.q)) if isinstance(r, sp.Rational) else r
    return str(f.numerator) if f.denominator == 1 else f"{f.numerator}/{f.denominator}"


class SympyLinAlgVerifier:
    name = "sympy_linalg"
    discipline = "mathematics"
    deterministic = True
    independent_proof = True
    auto_gradable = True

    def verify(
        self,
        spec: dict[str, Any],
        answer: str,
        prompt: str = "",
        options: Sequence[str] = (),
    ) -> dict[str, Any]:
        op = spec.get("linalg_op")
        if op not in ("det", "trace", "rank", "solve", "eigenvalues"):
            raise ValueError(f"不支持的线性代数校验类型: {op}")
        mat = _parse_matrix(spec.get("matrix"))

        if op in ("det", "trace", "rank"):
            if op in ("det", "trace") and mat.rows != mat.cols:
                raise ValueError(f"{op} 需要方阵")
            val_sp = (
                mat.det()
                if op == "det"
                else mat.trace()
                if op == "trace"
                else sp.Integer(mat.rank())
            )
            exp_f = Fraction(int(val_sp.p), int(val_sp.q))
            exp_str = _fmt_rational(exp_f)
            try:
                given = _parse_rational_sequence(answer)
                ok = len(given) == 1 and given[0] == exp_f
            except ValueError:
                ok = False
            return dict(
                status="verified" if ok else "wrong",
                verifier=self.name,
                linalg_op=op,
                expected=exp_str,
                expected_seq=[str(exp_f)],
                answer_ok=ok,
                formula_ok=None,
                stem=None,
                proof=None,
            )

        if op == "solve":
            rhs_raw = spec.get("rhs_vector")
            if not isinstance(rhs_raw, list) or len(rhs_raw) != mat.rows:
                raise ValueError("solve 需要与矩阵行数一致的 rhs_vector")
            if mat.rows != mat.cols or mat.det() == 0:
                raise ValueError("solve 仅支持存在唯一解的非奇异方阵 Ax=b")
            b_vec = sp.Matrix([_parse_rational_scalar(x) for x in rhs_raw])
            sol = mat.LUsolve(b_vec)
            exp_seq = [Fraction(int(x.p), int(x.q)) for x in sol]
            exp_str = "(" + ", ".join(_fmt_rational(x) for x in exp_seq) + ")"
            try:
                given = _parse_rational_sequence(answer, solution=True)
                ok = len(given) == len(exp_seq) and all(
                    a == b for a, b in zip(given, exp_seq)
                )
            except ValueError:
                ok = False
            return dict(
                status="verified" if ok else "wrong",
                verifier=self.name,
                linalg_op="solve",
                expected=exp_str,
                expected_seq=[_fmt_rational(x) for x in exp_seq],
                answer_ok=ok,
                formula_ok=None,
                stem=None,
                proof=None,
            )

        # eigenvalues (exact rational eigenvalues with multiplicities)
        if mat.rows != mat.cols:
            raise ValueError("eigenvalues 需要方阵")
        eigs = mat.eigenvals()
        exp_list: list[Fraction] = []
        for ev, mult in eigs.items():
            if not ev.is_Rational:
                raise ValueError("eigenvalues 当前仅支持精确有理特征值")
            f = Fraction(int(ev.p), int(ev.q))
            exp_list.extend([f] * int(mult))
        exp_list.sort()
        exp_str = ", ".join(_fmt_rational(x) for x in exp_list)
        try:
            given = sorted(_parse_rational_sequence(answer))
            ok = len(given) == len(exp_list) and all(
                a == b for a, b in zip(given, exp_list)
            )
        except ValueError:
            ok = False
        return dict(
            status="verified" if ok else "wrong",
            verifier=self.name,
            linalg_op="eigenvalues",
            expected=exp_str,
            expected_seq=[_fmt_rational(x) for x in exp_list],
            answer_ok=ok,
            formula_ok=None,
            stem=None,
            proof=None,
        )


# --- 4. Numeric + Compound SI Unit Verifier (Physics / Circuits / Engineering / Chemistry) ---

_SAFE_MATH_FUNCS: dict[str, Any] = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "exp": math.exp,
    "log": math.log10,
    "ln": math.log,
    "abs": abs,
}


@lru_cache(maxsize=128)
def _numeric_tree(expr: str):
    """Read-only syntax only. Each sample still evaluates with its own environment."""
    if len(expr) > 140 or not re.fullmatch(r"[A-Za-z0-9_+*/(),. -]+", expr):
        raise ValueError("数值计算式含非法字符")
    try:
        tree = ast.parse(expr, mode="eval").body
    except SyntaxError as exc:
        raise ValueError("数值计算式语法错误") from exc
    nodes = list(ast.walk(tree))
    if len(nodes) > 80:
        raise ValueError("数值计算式过长")
    return tree, any(isinstance(n, (ast.BinOp, ast.Call)) for n in nodes)


def _safe_numeric_eval(expr: str, env: dict[str, Any]) -> tuple[Any, bool]:
    """Safely evaluate a bounded numeric expression. Returns (value, is_nontrivial)."""
    tree, is_nontrivial = _numeric_tree(expr)

    def go(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            if isinstance(node.value, bool):
                raise ValueError("非法布尔常量")
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in env:
                return env[node.id]
            if node.id == "pi":
                return math.pi
            if node.id == "e":
                return math.e
            raise ValueError(f"未定义变量: {node.id}")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -go(node.operand)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            fn = _SAFE_MATH_FUNCS.get(node.func.id)
            if fn is None or len(node.args) != 1 or node.keywords:
                raise ValueError(f"不支持的数值函数: {node.func.id}")
            argument = go(node.args[0])
            if hasattr(argument, "units"):
                if node.func.id == "sqrt":
                    return argument**0.5
                if node.func.id == "abs":
                    return abs(argument)
                if node.func.id in ("sin", "cos", "tan"):
                    argument = argument.to("radian").magnitude
                else:
                    argument = argument.to("").magnitude
            return float(fn(argument))
        if isinstance(node, ast.BinOp):
            a, b = go(node.left), go(node.right)
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.Sub):
                return a - b
            if isinstance(node.op, ast.Mult):
                return a * b
            if isinstance(node.op, ast.Div):
                if b == 0:
                    raise ValueError("除数为零")
                return a / b
            if isinstance(node.op, ast.Pow):
                if hasattr(b, "units"):
                    b = b.to("").magnitude
                if abs(b) > 12:
                    raise ValueError("指数超限")
                return a**b
        raise ValueError("不支持的数值运算")

    res = go(tree)
    if not math.isfinite(getattr(res, "magnitude", res)):
        raise ValueError("计算结果非有限实数")
    return res, is_nontrivial


class NumericUnitVerifier:
    name = "numeric_unit"
    discipline = "engineering_science"
    deterministic = True
    independent_proof = True
    auto_gradable = True

    def verify(
        self,
        spec: dict[str, Any],
        answer: str,
        prompt: str = "",
        options: Sequence[str] = (),
    ) -> dict[str, Any]:
        formula_expr = spec.get("formula_expr") or spec.get("expr")
        if not formula_expr:
            raise ValueError("numeric_unit 需要 formula_expr")
        env = {str(k): float(v) for k, v in (spec.get("vars") or {}).items()}
        expected_unit = str(spec.get("expected_unit", "")).strip()
        rel_tol = float(spec.get("rel_tol", 0.01))
        symbols = spec.get("var_units") or {}
        raw_val, expected_si, exp_dim, is_nontrivial = evaluate(
            _safe_numeric_eval, str(formula_expr), env, symbols, expected_unit
        )
        ans_si, ans_dim = parse_quantity(answer)

        dim_ok = ans_dim == exp_dim
        val_ok = dim_ok and math.isclose(
            ans_si, expected_si, rel_tol=rel_tol, abs_tol=0.0
        )
        # Six significant figures can put the displayed key outside its own tolerance.
        number = repr(raw_val).removesuffix(".0")
        expected_fmt = f"{number} {expected_unit}".strip()
        if val_ok and symbols:
            # A round trip through another unit can lose a floating-point bit.
            back, dim = parse_quantity(expected_fmt)
            if dim != exp_dim or not math.isclose(back, expected_si, rel_tol=rel_tol):
                expected_fmt = answer.strip()
        return dict(
            status=("verified" if is_nontrivial else "manual") if val_ok else "wrong",
            verifier=self.name,
            expected=expected_fmt,
            expected_si=expected_si,
            expected_dim=exp_dim,
            unit_scope="formula" if symbols else "output_only",
            unit_engine="Pint",
            rel_tol=rel_tol,
            tautology_warning=not is_nontrivial,
            answer_ok=bool(val_ok),
            formula_ok=None,
            stem=None,
            proof=None,
        )


# --- 5. Probability & Statistics Verifier (mean/variance/std/z-score/binomial/Bayes/comb/perm) ---


def _parse_prob_or_number(text: str) -> float:
    s = text.strip().replace("−", "-")
    if s.endswith("%"):
        return float(Fraction(s[:-1].strip())) / 100.0
    if "/" in s:
        return float(Fraction(s))
    return float(s)


def _matches_count(value: str, expected: int) -> bool:
    # Discrete counts cannot use a relative tolerance or a floating-point key.
    s = value.strip()
    if len(s) > 512 or not re.fullmatch(r"[0-9]+(?:[./][0-9]+)?", s):
        return False
    try:
        return Fraction(s) == expected
    except ZeroDivisionError:
        return False


class StatsProbVerifier:
    name = "stats_prob"
    discipline = "statistics_economics"
    deterministic = True
    independent_proof = True
    auto_gradable = True

    def verify(
        self,
        spec: dict[str, Any],
        answer: str,
        prompt: str = "",
        options: Sequence[str] = (),
    ) -> dict[str, Any]:
        op = spec.get("stats_op")
        data = [x if type(x) is int else float(x) for x in (spec.get("data") or [])]
        if any(not math.isfinite(x) for x in data):
            raise ValueError("统计数据须为有限数值")
        params = {str(k): float(v) for k, v in (spec.get("params") or {}).items()}
        weights = [float(x) for x in (spec.get("weights") or [])]
        rel_tol = float(spec.get("rel_tol", 0.01))

        if op in ("combination", "permutation", "binomial_pmf"):
            if any(not params[key].is_integer() for key in ("n", "k") if key in params):
                raise ValueError("n 和 k 必须为整数")
        if op == "mean":
            if not data:
                raise ValueError("mean 需要非空 data")
            expected_val = float(statistics.mean(data))
        elif op in ("variance", "sample_variance", "std", "sample_std"):
            if len(data) < 2:
                raise ValueError(f"{op} 需要至少 2 个样本")
            # Avoid centering on a rounded mean when the spread is small.
            measure = {
                "variance": statistics.pvariance,
                "sample_variance": statistics.variance,
                "std": statistics.pstdev,
                "sample_std": statistics.stdev,
            }[op]
            expected_val = float(measure(data))
        elif op == "z_score":
            if "x" not in params:
                raise ValueError("z_score 缺少参数 params.x（需要 x, mu, sigma）")
            x = params["x"]
            mu_v = params.get("mu", params.get("mean"))
            sigma_v = params.get("sigma", params.get("std"))
            if mu_v is None or sigma_v is None:
                raise ValueError(
                    "z_score 需要 params 包含 x、mu（或 mean）与 sigma（或 std）"
                )
            if sigma_v <= 0:
                raise ValueError("标准差 sigma 必须为正")
            expected_val = (x - mu_v) / sigma_v
        elif op == "binomial_pmf":
            for req_k in ("n", "k", "p"):
                if req_k not in params:
                    raise ValueError(
                        f"binomial_pmf 缺少参数 params.{req_k}（需要 n, k, p）"
                    )
            n, k, p = int(params["n"]), int(params["k"]), float(params["p"])
            if not (0 <= k <= n <= 200 and 0.0 <= p <= 1.0):
                raise ValueError("二项分布参数超限")
            expected_val = math.comb(n, k) * (p**k) * ((1.0 - p) ** (n - k))
            if 0 < p < 1 and expected_val == 0:
                raise ValueError("二项概率低于浮点可表示范围，无法以零代替")
        elif op == "bayes":
            p_a = float(params.get("prior", params.get("p_a", -1.0)))
            p_b_a = float(params.get("sensitivity", params.get("p_b_given_a", -1.0)))
            if p_a < 0 or p_b_a < 0:
                raise ValueError(
                    "bayes 需要 params 包含 prior（或 p_a）、sensitivity（或 p_b_given_a）与 specificity（或 p_b_given_not_a）"
                )
            if "p_b_given_not_a" in params:
                p_b_na = float(params["p_b_given_not_a"])
            elif "specificity" in params:
                p_b_na = 1.0 - float(params["specificity"])
            else:
                raise ValueError("bayes 需要 specificity 或 p_b_given_not_a")
            if not (0 < p_a < 1 and 0 <= p_b_a <= 1 and 0 <= p_b_na <= 1):
                raise ValueError("贝叶斯概率参数必须在有效范围内")
            denom = p_b_a * p_a + p_b_na * (1.0 - p_a)
            if denom <= 0:
                raise ValueError("贝叶斯分母为零")
            expected_val = (p_b_a * p_a) / denom
        elif op in ("combination", "permutation"):
            if "n" not in params or "k" not in params:
                raise ValueError(f"{op} 需要 params 包含 n 与 k")
            n, k = int(params["n"]), int(params["k"])
            if not (0 <= k <= n <= 200):
                raise ValueError("排列组合参数超限")
            count = (math.comb if op == "combination" else math.perm)(n, k)
            ok = _matches_count(answer, count)
            return dict(
                status="verified" if ok else "wrong",
                verifier=self.name,
                stats_op=op,
                expected=str(count),
                expected_int=count,
                answer_ok=ok,
                formula_ok=None,
                stem=None,
                proof=None,
            )
        elif op == "expected_value":
            if not data or len(data) != len(weights):
                raise ValueError("expected_value 需要等长的 data 与 weights")
            if any(not 0 <= w <= 1 for w in weights):
                raise ValueError("概率权重必须在 0 到 1 之间")
            if not math.isclose(sum(weights), 1.0, rel_tol=1e-3, abs_tol=1e-4):
                raise ValueError("概率分布权重之和必须等于 1")
            expected_val = sum(x * w for x, w in zip(data, weights))
        else:
            raise ValueError(f"不支持的统计/概率校验类型: {op}")

        if not math.isfinite(expected_val):
            raise ValueError("统计结果超出有限实数范围")
        try:
            given = _parse_prob_or_number(answer)
            ok = (op not in ("binomial_pmf", "bayes") or 0 <= given <= 1) and math.isclose(
                given, expected_val, rel_tol=rel_tol
            )
        except (ValueError, ArithmeticError):
            ok = False

        exp_fmt = repr(float(expected_val)).removesuffix(".0")
        return dict(
            status="verified" if ok else "wrong",
            verifier=self.name,
            stats_op=op,
            expected=exp_fmt,
            expected_float=expected_val,
            rel_tol=rel_tol,
            answer_ok=ok,
            formula_ok=None,
            stem=None,
            proof=None,
        )


# --- 6. Objective Assessment Key Verifier (HONEST: key_checked, NOT independently proved!) ---

_TF_TRUE = {"对", "正确", "是", "t", "true", "√", "yes"}
_TF_FALSE = {"错", "错误", "否", "f", "false", "×", "no"}


def _norm_exact(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().replace("−", "-")).lower()


class ObjectiveKeyVerifier:
    """Validates objective-question key format & option bounds for deterministic grading.

    IMPORTANT HONESTY BOUNDARY: This verifier does NOT independently prove that the
    chosen option or exact-match phrase is factually true; it only checks key syntax
    and range so `tf grade` can deterministically compare student submissions against
    the author's stated key. Therefore it returns status='key_checked', NEVER 'verified'.
    """

    name = "objective_key"
    discipline = "general"
    deterministic = True
    independent_proof = False
    auto_gradable = True

    def verify(
        self,
        spec: dict[str, Any],
        answer: str,
        prompt: str = "",
        options: Sequence[str] = (),
    ) -> dict[str, Any]:
        kind = spec.get("kind", "choice")
        ans = answer.strip()
        if kind == "choice":
            if len(options) < 2:
                raise ValueError("单选题至少需要 2 个选项")
            valid_keys = [chr(ord("A") + i) for i in range(len(options))]
            key = ans.upper()
            ok = key in valid_keys
            return dict(
                status="key_checked" if ok else "wrong",
                verifier=self.name,
                objective_kind="choice",
                expected=key if ok else valid_keys[0],
                answer_ok=ok,
                formula_ok=None,
                stem=None,
                proof=None,
            )
        if kind == "multi_choice":
            if len(options) < 2:
                raise ValueError("多选题至少需要 2 个选项")
            valid_set = {chr(ord("A") + i) for i in range(len(options))}
            picked = sorted({c for c in re.findall(r"[A-Za-z]", ans.upper())})
            ok = bool(_valid_multi(ans)) and set(picked) <= valid_set
            return dict(
                status="key_checked" if ok else "wrong",
                verifier=self.name,
                objective_kind="multi_choice",
                expected=",".join(picked),
                answer_ok=ok,
                formula_ok=None,
                stem=None,
                proof=None,
            )
        if kind == "true_false":
            low = ans.lower()
            if low in _TF_TRUE:
                norm = "正确"
                ok = True
            elif low in _TF_FALSE:
                norm = "错误"
                ok = True
            else:
                norm = ans
                ok = False
            return dict(
                status="key_checked" if ok else "wrong",
                verifier=self.name,
                objective_kind="true_false",
                expected=norm,
                answer_ok=ok,
                formula_ok=None,
                stem=None,
                proof=None,
            )
        if kind == "exact_match":
            accepted = [ans, *(spec.get("accepted") or [])]
            norm_set = sorted({_norm_exact(x) for x in accepted if x.strip()})
            ok = bool(norm_set)
            return dict(
                status="key_checked" if ok else "wrong",
                verifier=self.name,
                objective_kind="exact_match",
                expected=ans,
                accepted=norm_set,
                answer_ok=ok,
                formula_ok=None,
                stem=None,
                proof=None,
            )
        raise ValueError(f"未知客观题校验类型: {kind}")


# --- 7. Computer Science Bitwise / Boolean Logic / Base Conversion Verifier ---


def _safe_int_bitwise_eval(expr: str, env: dict[str, int]) -> int:
    if len(expr) > 100 or not re.fullmatch(r"[A-Za-z0-9_&|^~<>()+ -]+", expr):
        raise ValueError("位运算/逻辑表达式含非法字符")
    tree = ast.parse(expr, mode="eval").body
    if sum(1 for _ in ast.walk(tree)) > 60:
        raise ValueError("位运算表达式过长")

    def go(node) -> int:
        if isinstance(node, ast.Constant) and type(node.value) is int:
            if abs(node.value) > 0xFFFFFFFF:
                raise ValueError("整数常量超限")
            return int(node.value)
        if isinstance(node, ast.Name) and node.id in env:
            return int(env[node.id])
        if isinstance(node, ast.UnaryOp):
            v = go(node.operand)
            if isinstance(node.op, ast.Invert):
                return ~v
            if isinstance(node.op, ast.USub):
                return -v
        if isinstance(node, ast.BinOp):
            a, b = go(node.left), go(node.right)
            if isinstance(node.op, ast.BitAnd):
                return a & b
            if isinstance(node.op, ast.BitOr):
                return a | b
            if isinstance(node.op, ast.BitXor):
                return a ^ b
            if isinstance(node.op, ast.LShift):
                if not 0 <= b <= 32:
                    raise ValueError("左移位数超限")
                return a << b
            if isinstance(node.op, ast.RShift):
                if not 0 <= b <= 32:
                    raise ValueError("右移位数超限")
                return a >> b
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.Sub):
                return a - b
        raise ValueError("不支持的位运算或逻辑操作")

    return go(tree)


def _parse_int_literal(s: str) -> int:
    clean = s.strip().replace("_", "").replace("−", "-")
    return int(clean, 0)


class BooleanBitwiseVerifier:
    name = "boolean_bitwise"
    discipline = "computer_science"
    deterministic = True
    independent_proof = True
    auto_gradable = True

    def verify(
        self,
        spec: dict[str, Any],
        answer: str,
        prompt: str = "",
        options: Sequence[str] = (),
    ) -> dict[str, Any]:
        expr = spec.get("expr")
        if not expr:
            raise ValueError("boolean_bitwise 需要 expr")
        env = spec.get("vars") or {}
        if any(
            type(v) not in (int, float) or int(v) != v or abs(v) > 0xFFFFFFFF
            for v in env.values()
        ):
            raise ValueError("位运算参数须为范围内整数")
        mask_bits = spec.get("mask_bits")
        original = val = _safe_int_bitwise_eval(str(expr), env)
        if mask_bits:
            val &= (1 << int(mask_bits)) - 1
        try:
            given = _parse_int_literal(answer)
        except ValueError:
            return dict(
                status="wrong",
                verifier=self.name,
                expected=str(val),
                answer_ok=False,
                formula_ok=None,
                stem=None,
                proof=None,
            )
        ok = given == val
        root = ast.parse(str(expr), mode="eval").body
        computed = (
            isinstance(root, ast.BinOp)
            or (isinstance(root, ast.UnaryOp) and isinstance(root.op, ast.Invert))
            or (mask_bits is not None and val != original)
        )
        return dict(
            tautology_warning=not computed,
            status=("verified" if computed else "manual") if ok else "wrong",
            verifier=self.name,
            expected=str(val),
            expected_int=val,
            answer_ok=ok,
            formula_ok=None,
            stem=None,
            proof=None,
        )


# --- 8. Honest Manual Rubric Verifier (Open Proofs / Essays / Case Studies) ---


class ManualRubricVerifier:
    name = "manual_rubric"
    discipline = "general"
    deterministic = False
    independent_proof = False
    auto_gradable = False

    def verify(
        self,
        spec: dict[str, Any],
        answer: str,
        prompt: str = "",
        options: Sequence[str] = (),
    ) -> dict[str, Any]:
        return dict(
            status="manual",
            verifier=self.name,
            prompt=prompt,
            expected=None,
            answer_ok=None,
            formula_ok=None,
            stem=None,
            proof=None,
        )


class OrganicChemVerifier:
    name = "organic_chem"
    discipline = "chemistry"
    deterministic = True
    independent_proof = True
    auto_gradable = True

    def verify(
        self,
        spec: dict[str, Any],
        answer: str,
        prompt: str = "",
        options: Sequence[str] = (),
    ) -> dict[str, Any]:
        return verify_organic_chem(spec, answer)


# --- Registry & Grading Helper ---

REGISTRY: dict[str, Verifier] = {}


def register_verifier(v: Verifier) -> None:
    REGISTRY[v.name] = v


for _v in (
    SympyCalculusVerifier(),
    SympyAlgebraVerifier(),
    SympyLinAlgVerifier(),
    NumericUnitVerifier(),
    StatsProbVerifier(),
    ScipyStatsVerifier(),
    Z3LogicVerifier(),
    CodeTestVerifier(),
    ChemistryStoichVerifier(),
    OrganicChemVerifier(),
    FinanceAccountingVerifier(),
    ObjectiveKeyVerifier(),
    BooleanBitwiseVerifier(),
    ManualRubricVerifier(),
):
    register_verifier(_v)


def list_verifiers() -> list[dict[str, Any]]:
    return [
        dict(
            name=v.name,
            discipline=v.discipline,
            deterministic=v.deterministic,
            independent_proof=v.independent_proof,
            auto_gradable=v.auto_gradable,
        )
        for v in REGISTRY.values()
    ]


def verify_assessment(
    spec: dict[str, Any] | None,
    answer: str,
    prompt: str = "",
    options: Sequence[str] = (),
) -> dict[str, Any]:
    if not spec:
        return REGISTRY["manual_rubric"].verify({}, answer, prompt, options)
    vname = spec.get("verifier", "manual_rubric")
    verifier = REGISTRY.get(vname)
    if verifier is None:
        raise ValueError(f"未注册的验证器: {vname}")
    try:
        if spec.get("circuit"):
            from .circuits import inputs, describe

            result = verifier.verify(inputs(spec), answer, prompt, options)
            result["diagram"] = describe(spec)
            return result
        return verifier.verify(spec, answer, prompt, options)
    except (ArithmeticError, SyntaxError, KeyError, TypeError) as exc:
        raise ValueError(f"{vname} 输入缺失、语法或运算域错误") from exc


def _valid_multi(value):
    text = value.upper().strip()
    if not re.fullmatch(r"[A-F](?:\s*[,，、]?\s*[A-F])*", text):
        return False
    letters = re.findall("[A-F]", text)
    return len(set(letters)) == len(letters)


def grade_submission(checked_item: dict[str, Any], submitted: str) -> bool:
    """Deterministically score a student's submission against a verified or key_checked item."""
    vname = checked_item.get("verifier", "sympy_calculus")
    status = checked_item.get("status")
    if status not in ("verified", "key_checked"):
        raise ValueError("该题未通过确定性校验或客观键校验，不可自动判分")
    sub = submitted.strip()
    if vname == "sympy_calculus":
        sub = sub.replace("−", "-").replace("／", "/")
        if not re.fullmatch(r"-?[0-9]{1,14}(?:[./][0-9]{1,14})?", sub):
            raise ValueError("请填数字或分数字符串")
        try:
            return Fraction(sub) == Fraction(checked_item["expected"])
        except ZeroDivisionError:
            raise ValueError("分母不可为零") from None
    if vname == "numeric_unit":
        try:
            val, dim = parse_quantity(sub)
        except ValueError:
            return False
        return dim == checked_item["expected_dim"] and math.isclose(
            val,
            float(checked_item["expected_si"]),
            rel_tol=float(checked_item.get("rel_tol", 0.01)),
            abs_tol=0.0,
        )
    if vname == "stats_prob":
        if "expected_int" in checked_item:
            return _matches_count(sub, checked_item["expected_int"])
        try:
            given = _parse_prob_or_number(sub)
        except (ValueError, ArithmeticError):
            return False
        if checked_item.get("stats_op") in ("binomial_pmf", "bayes") and not 0 <= given <= 1:
            return False
        return math.isclose(
            given,
            float(checked_item["expected_float"]),
            rel_tol=float(checked_item.get("rel_tol", 0.01)),
            abs_tol=0.0,
        )
    if vname == "sympy_linalg":
        try:
            given_seq = _parse_rational_sequence(sub, solution=checked_item.get("linalg_op") == "solve")
        except ValueError:
            return False
        exp_seq = [Fraction(x) for x in checked_item.get("expected_seq") or []]
        if checked_item.get("linalg_op") == "eigenvalues":
            return sorted(given_seq) == sorted(exp_seq)
        return len(given_seq) == len(exp_seq) and all(
            a == b for a, b in zip(given_seq, exp_seq)
        )
    if vname == "objective_key":
        okind = checked_item.get("objective_kind")
        if okind == "choice":
            return sub.upper() == str(checked_item["expected"]).upper()
        if okind == "multi_choice":
            picked = ",".join(sorted({c for c in re.findall(r"[A-Za-z]", sub.upper())}))
            return _valid_multi(sub) and picked == checked_item["expected"]
        if okind == "true_false":
            low = sub.lower()
            norm = "正确" if low in _TF_TRUE else "错误" if low in _TF_FALSE else sub
            return norm == checked_item["expected"]
        if okind == "exact_match":
            return _norm_exact(sub) in set(checked_item.get("accepted") or [])
    if vname == "boolean_bitwise":
        try:
            return _parse_int_literal(sub) == int(checked_item["expected_int"])
        except ValueError:
            return False
    if vname == "sympy_algebra":
        try:
            e1, _ = _safe_algebra_expr(sub)
            e2, _ = _safe_algebra_expr(str(checked_item["expected"]))
        except ValueError:
            return False
        return bool(sp.simplify(sp.cancel(e1 - e2)) == 0)
    if vname == "logic_smt":
        return grade_logic_smt(checked_item, sub)
    if vname == "scipy_stats":
        return grade_scipy_stats(checked_item, sub)
    if vname == "code_test":
        return grade_code_test(checked_item, sub)
    if vname == "chemistry_stoich":
        return grade_chemistry_stoich(checked_item, sub)
    if vname == "organic_chem":
        return grade_organic_chem(checked_item, sub)
    if vname == "finance_accounting":
        return grade_finance_accounting(checked_item, sub)
    raise ValueError(f"验证器 {vname} 不支持自动判分")


__all__ = [
    "REGISTRY",
    "Verifier",
    "calc_expression",
    "grade_submission",
    "list_verifiers",
    "register_verifier",
    "verify_assessment",
]
