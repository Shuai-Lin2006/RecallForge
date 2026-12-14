"""Extended deterministic verifiers: Z3 SMT logic, SciPy statistics/calculus, and sandboxed CS code tests."""

from __future__ import annotations

import ast
import json
import math
import re
import subprocess
import sys
from collections.abc import Sequence
from typing import Any


# =============================================================================
# 1. Z3 Propositional Logic & SMT Verifier (Discrete Math / Formal Logic)
# =============================================================================

_LOGIC_TOKEN_RE = re.compile(
    r"\s*(<->|->|&&|\|\||[~!¬∧∨→↔⊕()]|\b(?:and|or|not|xor|iff|implies|true|false)\b|[A-Za-z][A-Za-z0-9_]*)\s*",
    re.IGNORECASE,
)


def _parse_bool_answer(text: str) -> bool:
    s = text.strip().lower().rstrip("。.")
    if s in ("true", "t", "1", "yes", "是", "成立", "重言式", "永真", "等价", "可满足", "对", "正确"):
        return True
    if s in ("false", "f", "0", "no", "否", "不成立", "非重言式", "不等价", "不可满足", "错", "错误"):
        return False
    raise ValueError(f"无法解析布尔逻辑答案: {text}")


def _compile_z3_prop(expr: str, env: dict[str, Any]):
    import z3

    s = expr.strip()
    if not s or len(s) > 200:
        raise ValueError("逻辑公式长度超限")
    pos = 0
    tokens: list[str] = []
    while pos < len(s):
        m = _LOGIC_TOKEN_RE.match(s, pos)
        if not m:
            raise ValueError(f"逻辑公式含非法记号: {s[pos : pos + 16]}")
        tok = m.group(1)
        pos = m.end()
        low = tok.lower()
        if low in ("∧", "&&", "and"):
            tokens.append("AND")
        elif low in ("∨", "||", "or"):
            tokens.append("OR")
        elif low in ("¬", "~", "!", "not"):
            tokens.append("NOT")
        elif low in ("→", "->", "implies"):
            tokens.append("IMP")
        elif low in ("↔", "<->", "iff"):
            tokens.append("IFF")
        elif low in ("⊕", "xor"):
            tokens.append("XOR")
        elif low == "true":
            tokens.append("TRUE")
        elif low == "false":
            tokens.append("FALSE")
        elif tok in ("(", ")"):
            tokens.append(tok)
        else:
            tokens.append("VAR:" + tok)

    idx = 0

    def peek() -> str | None:
        return tokens[idx] if idx < len(tokens) else None

    def take() -> str:
        nonlocal idx
        t = tokens[idx]
        idx += 1
        return t

    # Precedence (low -> high): IFF -> IMP -> OR/XOR -> AND -> NOT -> ATOM
    def parse_iff():
        left = parse_imp()
        while peek() == "IFF":
            take()
            right = parse_imp()
            left = left == right
        return left

    def parse_imp():
        left = parse_or()
        if peek() == "IMP":
            take()
            right = parse_imp()  # right-associative
            return z3.Implies(left, right)
        return left

    def parse_or():
        left = parse_and()
        while peek() in ("OR", "XOR"):
            op = take()
            right = parse_and()
            left = z3.Or(left, right) if op == "OR" else z3.Xor(left, right)
        return left

    def parse_and():
        left = parse_not()
        while peek() == "AND":
            take()
            right = parse_not()
            left = z3.And(left, right)
        return left

    def parse_not():
        if peek() == "NOT":
            take()
            return z3.Not(parse_not())
        return parse_atom()

    def parse_atom():
        tok = peek()
        if tok is None:
            raise ValueError("逻辑公式不完整")
        if tok == "(":
            take()
            node = parse_iff()
            if peek() != ")":
                raise ValueError("逻辑公式缺少右括号")
            take()
            return node
        take()
        if tok == "TRUE":
            return z3.BoolVal(True)
        if tok == "FALSE":
            return z3.BoolVal(False)
        if tok.startswith("VAR:"):
            name = tok[4:]
            if name not in env:
                if len(env) >= 10:
                    raise ValueError("命题变元数量超过上限 10")
                env[name] = z3.Bool(name)
            return env[name]
        raise ValueError(f"逻辑公式语法错误: {tok}")

    node = parse_iff()
    if idx != len(tokens):
        raise ValueError("逻辑公式尾部存在多余符号")
    return node


class Z3LogicVerifier:
    name = "logic_smt"
    discipline = "discrete_math_logic"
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
        try:
            import z3
        except ImportError as exc:
            raise ValueError(
                "logic_smt 需要安装科学验证组件，请使用 --with-science 或 --with-all 安装 z3-solver"
            ) from exc

        op = spec.get("logic_op")
        if op not in ("tautology", "satisfiable", "equivalent", "truth_count"):
            raise ValueError(f"不支持的逻辑验证操作: {op}")

        env: dict[str, Any] = {}
        solver = z3.Solver()
        solver.set("timeout", 3000)

        if op == "equivalent":
            lhs_s, rhs_s = spec.get("lhs"), spec.get("rhs")
            if not lhs_s or not rhs_s:
                raise ValueError("equivalent 需要提供 lhs 与 rhs")
            lhs = _compile_z3_prop(str(lhs_s), env)
            rhs = _compile_z3_prop(str(rhs_s), env)
            solver.add(lhs != rhs)
            res = solver.check()
            if res == z3.unknown:
                raise ValueError("Z3 求解超时")
            expected_bool = res == z3.unsat
            ans_bool = _parse_bool_answer(answer)
            ok = ans_bool == expected_bool
            return dict(
                status="verified" if ok else "wrong",
                verifier=self.name,
                logic_op=op,
                expected="True" if expected_bool else "False",
                expected_value=expected_bool,
                answer_ok=ok,
                formula_ok=None,
                stem=None,
                proof=None,
            )

        expr_s = spec.get("expr")
        if not expr_s:
            raise ValueError(f"{op} 需要提供 expr")
        phi = _compile_z3_prop(str(expr_s), env)

        if op == "tautology":
            solver.add(z3.Not(phi))
            res = solver.check()
            if res == z3.unknown:
                raise ValueError("Z3 求解超时")
            expected_bool = res == z3.unsat
            ans_bool = _parse_bool_answer(answer)
            ok = ans_bool == expected_bool
            return dict(
                status="verified" if ok else "wrong",
                verifier=self.name,
                logic_op=op,
                expected="True" if expected_bool else "False",
                expected_value=expected_bool,
                answer_ok=ok,
                formula_ok=None,
                stem=None,
                proof=None,
            )

        if op == "satisfiable":
            solver.add(phi)
            res = solver.check()
            if res == z3.unknown:
                raise ValueError("Z3 求解超时")
            expected_bool = res == z3.sat
            ans_bool = _parse_bool_answer(answer)
            ok = ans_bool == expected_bool
            return dict(
                status="verified" if ok else "wrong",
                verifier=self.name,
                logic_op=op,
                expected="True" if expected_bool else "False",
                expected_value=expected_bool,
                answer_ok=ok,
                formula_ok=None,
                stem=None,
                proof=None,
            )

        # truth_count: count satisfying assignments over declared variables (max 8 vars = 256 models)
        if len(env) > 8:
            raise ValueError("truth_count 最多支持 8 个命题变元")
        vars_list = [env[k] for k in sorted(env)]
        solver.add(phi)
        count = 0
        while solver.check() == z3.sat:
            model = solver.model()
            block = [
                v != model.evaluate(v, model_completion=True) for v in vars_list
            ]
            count += 1
            if not block or count > 256:
                break
            solver.add(z3.Or(block))
        try:
            ans_int = int(answer.strip())
        except ValueError as exc:
            raise ValueError(f"truth_count 答案须为整数: {answer}") from exc
        ok = ans_int == count
        return dict(
            status="verified" if ok else "wrong",
            verifier=self.name,
            logic_op=op,
            expected=str(count),
            expected_value=count,
            answer_ok=ok,
            formula_ok=None,
            stem=None,
            proof=None,
        )


def grade_logic_smt(checked_item: dict[str, Any], submitted: str) -> bool:
    op = checked_item.get("logic_op")
    if op == "truth_count":
        try:
            return int(submitted.strip()) == int(checked_item["expected_value"])
        except ValueError:
            return False
    try:
        return _parse_bool_answer(submitted) == bool(checked_item["expected_value"])
    except ValueError:
        return False


# =============================================================================
# 2. SciPy Statistical Inference & Numerical Integration Verifier
# =============================================================================


class ScipyStatsVerifier:
    name = "scipy_stats"
    discipline = "statistics_science"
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
        try:
            from scipy import integrate, stats
        except ImportError as exc:
            raise ValueError(
                "scipy_stats 需要安装科学验证组件，请使用 --with-science 或 --with-all 安装 scipy"
            ) from exc

        from .verifiers import _parse_prob_or_number, _safe_numeric_eval

        op = spec.get("scipy_op")
        params = spec.get("params") or {}
        data = [float(x) for x in (spec.get("data") or [])]
        data2 = [float(x) for x in (spec.get("data2") or [])]
        weights = [float(x) for x in (spec.get("weights") or [])]
        target = str(spec.get("target") or "statistic")
        rel_tol = float(spec.get("rel_tol", 0.01))

        if op in ("t_test_1samp", "t_test_2samp", "chi2_gof") and target not in ("statistic", "p_value"):
            raise ValueError(f"{op} 需要 target 为 statistic 或 p_value")
        if op == "normal_cdf":
            val = float(
                stats.norm.cdf(
                    float(params["x"]),
                    loc=float(params.get("mu", 0.0)),
                    scale=float(params.get("sigma", 1.0)),
                )
            )
        elif op == "normal_ppf":
            val = float(
                stats.norm.ppf(
                    float(params["q"]),
                    loc=float(params.get("mu", 0.0)),
                    scale=float(params.get("sigma", 1.0)),
                )
            )
        elif op == "t_ppf":
            val = float(stats.t.ppf(float(params["q"]), df=float(params["df"])))
        elif op == "chi2_ppf":
            val = float(stats.chi2.ppf(float(params["q"]), df=float(params["df"])))
        elif op == "t_test_1samp":
            if len(data) < 2:
                raise ValueError("t_test_1samp 至少需要 2 个样本")
            res = stats.ttest_1samp(data, popmean=float(params["popmean"]))
            val = float(res.pvalue if target == "p_value" else res.statistic)
        elif op == "t_test_2samp":
            if len(data) < 2 or len(data2) < 2:
                raise ValueError("t_test_2samp 两组样本各需至少 2 个观测值")
            if params.get("equal_var", 1) not in (0, 1):
                raise ValueError("equal_var 须为 0 或 1")
            equal_var = bool(params.get("equal_var", 1))
            res = stats.ttest_ind(data, data2, equal_var=equal_var)
            val = float(res.pvalue if target == "p_value" else res.statistic)
        elif op == "chi2_gof":
            if len(data) < 2:
                raise ValueError("chi2_gof 至少需要 2 组频数")
            if any(x < 0 for x in data) or not sum(data):
                raise ValueError("观测频数须非负且总和大于零")
            if weights and (len(weights) != len(data) or any(x <= 0 for x in weights)):
                raise ValueError("期望频数须为等长正数序列")
            res = stats.chisquare(data, f_exp=weights or None)
            val = float(res.pvalue if target == "p_value" else res.statistic)
        elif op == "linregress":
            if len(data) < 2 or len(data) != len(data2):
                raise ValueError("linregress 需要等长的 data(x) 与 data2(y)")
            res = stats.linregress(data, data2)
            field_map = {
                "slope": res.slope,
                "intercept": res.intercept,
                "r_value": res.rvalue,
                "r2": res.rvalue**2,
                "p_value": res.pvalue,
            }
            if target not in field_map:
                raise ValueError(f"linregress 不支持目标字段: {target}")
            val = float(field_map[target])
        elif op == "quad":
            expr = str(spec.get("expr") or spec.get("formula_expr") or "").strip()
            if not expr:
                raise ValueError("quad 定积分需要提供 expr")
            a, b = float(params["a"]), float(params["b"])
            if not (math.isfinite(a) and math.isfinite(b)):
                raise ValueError("积分上下限须为有限实数")

            def integrand(x: float) -> float:
                r, _ = _safe_numeric_eval(expr, {"x": float(x)})
                return float(r)

            # QUADPACK may return an approximation even on a divergent integral.
            result = integrate.quad(integrand, a, b, limit=100, full_output=1,
                                    epsrel=min(1e-8, rel_tol / 10), epsabs=1e-14)
            if len(result) != 3:
                raise ValueError("定积分未收敛，无法独立核验答案")
            val, error, _ = result
            val = float(val)
            if not math.isfinite(error) or error > max(abs(val) * rel_tol, 1e-14):
                raise ValueError("定积分估计误差超过判分容差")
        elif op == "ode_ivp":
            expr = str(spec.get("expr") or spec.get("formula_expr") or "").strip()
            if not expr:
                raise ValueError("ode_ivp 常微分方程初值问题需要提供 expr (关于 t, y)")
            t0, t1, y0 = float(params["t0"]), float(params["t1"]), float(params["y0"])
            if not all(math.isfinite(x) for x in (t0, t1, y0)):
                raise ValueError("初值条件与区间须为有限实数")

            def rhs(t: float, y_arr):
                r, _ = _safe_numeric_eval(expr, {"t": float(t), "y": float(y_arr[0])})
                return [float(r)]

            sol = integrate.solve_ivp(rhs, (t0, t1), [y0], method="RK45", rtol=1e-7, atol=1e-9)
            if not sol.success or len(sol.y[0]) == 0:
                raise ValueError("ODE 数值求解未收敛")
            val = float(sol.y[0][-1])
        else:
            raise ValueError(f"不支持的 scipy_stats 操作: {op}")

        if not math.isfinite(val):
            raise ValueError("统计/数值计算结果非有限实数")
        ans_val = _parse_prob_or_number(answer)
        probability = op == "normal_cdf" or (
            op in ("t_test_1samp", "t_test_2samp", "chi2_gof", "linregress")
            and target == "p_value"
        )
        if op == "normal_cdf" and val == 0:
            raise ValueError("正态分布概率低于浮点可表示范围，请改用对数概率或人工评阅")
        ok = (not probability or 0 <= ans_val <= 1) and math.isclose(
            ans_val, val, rel_tol=rel_tol
        )
        return dict(
            status="verified" if ok else "wrong",
            verifier=self.name,
            scipy_op=op,
            expected=repr(val).removesuffix(".0"),
            probability=probability,
            expected_val=val,
            rel_tol=rel_tol,
            answer_ok=ok,
            formula_ok=None,
            stem=None,
            proof=None,
        )


def grade_scipy_stats(checked_item: dict[str, Any], submitted: str) -> bool:
    from .verifiers import _parse_prob_or_number

    try:
        val = _parse_prob_or_number(submitted)
    except (ValueError, ArithmeticError):
        return False
    if checked_item.get("probability") and not 0 <= val <= 1:
        return False
    return math.isclose(val, float(checked_item["expected_val"]),
                        rel_tol=float(checked_item.get("rel_tol", 0.01)))


# =============================================================================
# 3. Isolated CS Code Test Verifier (Algorithms & Data Structures, Zero Deps)
# =============================================================================

_FORBIDDEN_CALLS = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "open",
        "__import__",
        "input",
        "breakpoint",
        "globals",
        "locals",
        "vars",
        "dir",
        "getattr",
        "setattr",
        "delattr",
        "hasattr",
        "memoryview",
        "type",
    }
)


def _validate_safe_python(source: str, func_name: str) -> None:
    if not source or len(source) > 3000:
        raise ValueError("代码长度须在 1–3000 字符之间")
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError as exc:
        raise ValueError(f"Python 代码语法错误: {exc.msg}") from exc
    nodes = list(ast.walk(tree))
    if len(nodes) > 400:
        raise ValueError("代码语法树节点超过上限 400")
    found_func = False
    for node in nodes:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            raise ValueError("代码沙箱禁止 import 语句")
        if isinstance(node, ast.FunctionDef) and node.name == func_name:
            found_func = True
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            raise ValueError("代码沙箱禁止访问下划线内部属性")
        if isinstance(node, ast.Name) and node.id.startswith("__"):
            raise ValueError("代码沙箱禁止访问双下划线标识符")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in _FORBIDDEN_CALLS:
                raise ValueError(f"代码沙箱禁止调用 {node.func.id}")
    if not found_func:
        raise ValueError(f"代码中未定义目标函数 {func_name}")


_SANDBOX_RUNNER = r"""
import io, json, sys
try:
    sys.set_int_max_str_digits(4300)
except Exception:
    pass
try:
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
except Exception:
    pass

payload = json.loads(sys.stdin.read())
source = payload["source"]
func_name = payload["func_name"]
cases = payload["test_cases"]

_real_stdout = sys.stdout
_sink = io.StringIO()

def _safe_print(*args, **kwargs):
    if _sink.tell() < 4096:
        _sink.write(" ".join(str(a)[:120] for a in args) + "\n")

safe_builtins = {
    k: __builtins__[k] if isinstance(__builtins__, dict) else getattr(__builtins__, k)
    for k in (
        "abs", "all", "any", "bool", "dict", "enumerate", "filter", "float",
        "frozenset", "int", "isinstance", "len", "list", "map", "max", "min",
        "ord", "chr", "pow", "range", "reversed", "round", "set", "slice",
        "sorted", "str", "sum", "tuple", "zip", "ValueError", "IndexError",
        "KeyError", "ZeroDivisionError",
    )
}
safe_builtins["print"] = _safe_print
ns = {"__builtins__": safe_builtins}
sys.stdout = _sink
try:
    exec(compile(source, "<submission>", "exec"), ns, ns)
    fn = ns[func_name]
    results = []
    for case in cases:
        got = fn(*case["args"])
        results.append({"passed": got == case["expected"], "got": got})
finally:
    sys.stdout = _real_stdout
_real_stdout.write(json.dumps({"ok": all(r["passed"] for r in results), "passed": sum(r["passed"] for r in results), "total": len(results)}) + "\n")
_real_stdout.flush()
"""


def _run_code_sandbox(
    source: str, func_name: str, test_cases: list[dict[str, Any]]
) -> dict[str, Any]:
    _validate_safe_python(source, func_name)
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,48}", func_name):
        raise ValueError("函数名不合法")
    if not 1 <= len(test_cases) <= 20:
        raise ValueError("测试用例数量须在 1–20 之间")
    payload = json.dumps(
        {"source": source, "func_name": func_name, "test_cases": test_cases},
        ensure_ascii=False,
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-X", "utf8", "-c", _SANDBOX_RUNNER],
            input=payload,
            capture_output=True,
            text=True,
            env={},
            encoding="utf-8",
            timeout=3.0,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("代码执行超时（限制 3 秒）") from exc
    if proc.returncode != 0:
        raise ValueError(f"代码运行失败: {(proc.stderr or '')[:240]}")
    return json.loads(proc.stdout)


class CodeTestVerifier:
    name = "code_test"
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
        func_name = str(spec.get("func_name") or "").strip()
        test_cases = spec.get("test_cases") or []
        if not func_name or not test_cases:
            raise ValueError("code_test 需要提供 func_name 与 test_cases")
        res = _run_code_sandbox(answer, func_name, list(test_cases))
        ok = bool(res["ok"])
        return dict(
            status="verified" if ok else "wrong",
            verifier=self.name,
            func_name=func_name,
            test_cases=list(test_cases),
            passed=res["passed"],
            total=res["total"],
            expected=f"{func_name} 通过 {res['total']}/{res['total']} 组用例",
            answer_ok=ok,
            formula_ok=None,
            stem=None,
            proof=None,
        )


def grade_code_test(checked_item: dict[str, Any], submitted: str) -> bool:
    try:
        res = _run_code_sandbox(
            submitted,
            str(checked_item["func_name"]),
            list(checked_item["test_cases"]),
        )
        return bool(res["ok"])
    except ValueError:
        return False


# =============================================================================
# 4. Chemistry Stoichiometry & Molar Mass Verifier (Exact SymPy Nullspace)
# =============================================================================

_ATOMIC_MASS: dict[str, float] = {
    "H": 1.008, "He": 4.0026, "Li": 6.94, "Be": 9.0122, "B": 10.81, "C": 12.011,
    "N": 14.007, "O": 15.999, "F": 18.998, "Ne": 20.180, "Na": 22.990, "Mg": 24.305,
    "Al": 26.982, "Si": 28.085, "P": 30.974, "S": 32.06, "Cl": 35.45, "Ar": 39.948,
    "K": 39.098, "Ca": 40.078, "Sc": 44.956, "Ti": 47.867, "V": 50.942, "Cr": 51.996,
    "Mn": 54.938, "Fe": 55.845, "Co": 58.933, "Ni": 58.693, "Cu": 63.546, "Zn": 65.38,
    "Ga": 69.723, "Ge": 72.630, "As": 74.922, "Se": 78.971, "Br": 79.904, "Kr": 83.798,
    "Rb": 85.468, "Sr": 87.62, "Ag": 107.868, "Cd": 112.414, "Sn": 118.710, "Sb": 121.760,
    "I": 126.904, "Xe": 131.293, "Cs": 132.905, "Ba": 137.327, "Pt": 195.084,
    "Au": 196.967, "Hg": 200.592, "Pb": 207.2, "Bi": 208.980, "U": 238.029,
}

_CHEM_TOK_RE = re.compile(r"([A-Z][a-z]?|\d+|[()\[\]])")


def _parse_formula(formula: str) -> dict[str, int]:
    """Parse a chemical formula (including hydrates like CuSO4·5H2O & nested groups)."""
    text = formula.strip().replace("*", "·").replace(".", "·")
    if not text or len(text) > 120:
        raise ValueError(f"化学式长度不合法: {formula}")
    total: dict[str, int] = {}
    for part in text.split("·"):
        part = part.strip()
        m_lead = re.match(r"^(\d+)(.+)$", part)
        mult = int(m_lead.group(1)) if m_lead else 1
        body = m_lead.group(2).strip() if m_lead else part
        pos = 0
        stack: list[dict[str, int]] = [{}]
        tokens: list[str] = []
        while pos < len(body):
            m = _CHEM_TOK_RE.match(body, pos)
            if not m:
                raise ValueError(f"化学式含非法字符: {body[pos:]}")
            tokens.append(m.group(1))
            pos = m.end()
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok in ("(", "["):
                stack.append({})
                i += 1
            elif tok in (")", "]"):
                if len(stack) < 2:
                    raise ValueError(f"化学式括号不匹配: {formula}")
                grp = stack.pop()
                count = 1
                if i + 1 < len(tokens) and tokens[i + 1].isdigit():
                    count = int(tokens[i + 1])
                    i += 1
                for el, c in grp.items():
                    stack[-1][el] = stack[-1].get(el, 0) + c * count
                i += 1
            elif tok[0].isupper():
                if tok not in _ATOMIC_MASS:
                    raise ValueError(f"未知化学元素: {tok}")
                count = 1
                if i + 1 < len(tokens) and tokens[i + 1].isdigit():
                    count = int(tokens[i + 1])
                    i += 1
                stack[-1][tok] = stack[-1].get(tok, 0) + count
                i += 1
            else:
                raise ValueError(f"化学式语法错误: {formula}")
        if len(stack) != 1:
            raise ValueError(f"化学式括号未闭合: {formula}")
        for el, c in stack[0].items():
            total[el] = total.get(el, 0) + c * mult
    if not total:
        raise ValueError(f"空化学式: {formula}")
    return total


def _balance_equation(equation: str) -> list[int]:
    """Compute exact smallest positive integer coefficients via SymPy rational nullspace."""
    import sympy as sp

    sides = re.split(r"\s*(?:->|→|⇌|==|=)\s*", equation.strip())
    if len(sides) != 2:
        raise ValueError("化学方程式须包含唯一的反应箭头 -> 或 =")
    left_sp = [s.strip() for s in sides[0].split("+") if s.strip()]
    right_sp = [s.strip() for s in sides[1].split("+") if s.strip()]
    if not left_sp or not right_sp or len(left_sp) + len(right_sp) > 16:
        raise ValueError("反应物或生成物数量无效")

    # Strip any leading integer coefficients on species before balancing
    def strip_coeff(s: str) -> str:
        return re.sub(r"^\d+\s*", "", s).strip()

    parsed_l = [_parse_formula(strip_coeff(s)) for s in left_sp]
    parsed_r = [_parse_formula(strip_coeff(s)) for s in right_sp]
    elements = sorted({el for d in (*parsed_l, *parsed_r) for el in d})

    rows = []
    for el in elements:
        row = [d.get(el, 0) for d in parsed_l] + [-d.get(el, 0) for d in parsed_r]
        rows.append(row)
    ns = sp.Matrix(rows).nullspace()
    if len(ns) != 1:
        raise ValueError("化学方程式无法唯一配平（请检查反应物与生成物）")
    vec = ns[0]
    lcm_den = sp.ilcm(*[sp.Rational(x).q for x in vec])
    ints = [int(sp.Rational(x) * lcm_den) for x in vec]
    if ints[0] < 0:
        ints = [-x for x in ints]
    if any(x <= 0 for x in ints):
        raise ValueError("配平系数存在非正数，请检查反应方向")
    g = math.gcd(*ints)
    return [x // g for x in ints]


def _parse_chem_coeffs(text: str, n_species: int) -> list[int]:
    s = text.strip()
    # Accept either "4, 3, 2" / "4 3 2" / "4:3:2" or full balanced equation "4 Fe + 3 O2 -> 2 Fe2O3"
    if re.search(r"->|→|⇌|=", s):
        sides = re.split(r"\s*(?:->|→|⇌|==|=)\s*", s)
        if len(sides) != 2:
            raise ValueError("配平方程式格式错误")
        terms = [t.strip() for side in sides for t in side.split("+") if t.strip()]
        if len(terms) != n_species:
            raise ValueError("配平项数与方程式不符")
        coeffs = []
        for t in terms:
            m = re.match(r"^(\d+)\s*[A-Z(\[]", t)
            coeffs.append(int(m.group(1)) if m else 1)
        return coeffs
    nums = re.findall(r"\d+", s)
    if len(nums) != n_species:
        raise ValueError(f"系数个数不符，需要 {n_species} 个正整数")
    return [int(x) for x in nums]


class ChemistryStoichVerifier:
    name = "chemistry_stoich"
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
        op = spec.get("chem_op")
        expr = str(spec.get("expr") or "").strip()
        if not expr:
            raise ValueError("chemistry_stoich 需要提供化学式或方程式 expr")

        if op == "balance":
            coeffs = _balance_equation(expr)
            given = _parse_chem_coeffs(answer, len(coeffs))
            ok = given == coeffs
            return dict(
                status="verified" if ok else "wrong",
                verifier=self.name,
                chem_op=op,
                expected=", ".join(str(c) for c in coeffs),
                expected_coeffs=coeffs,
                answer_ok=ok,
                formula_ok=None,
                stem=None,
                proof=None,
            )

        if op == "molar_mass":
            comp = _parse_formula(expr)
            mass = sum(_ATOMIC_MASS[el] * cnt for el, cnt in comp.items())
            rel_tol = float(spec.get("rel_tol", 0.01))
            cleaned = re.sub(r"\s*g\s*/\s*mol\s*$", "", answer.strip(), flags=re.IGNORECASE)
            try:
                ans_val = float(cleaned)
            except ValueError as exc:
                raise ValueError(f"摩尔质量答案须为数值（单位 g/mol）: {answer}") from exc
            ok = math.isclose(ans_val, mass, rel_tol=rel_tol, abs_tol=0.0)
            return dict(
                status="verified" if ok else "wrong",
                verifier=self.name,
                chem_op=op,
                expected=f"{mass!r} g/mol",
                expected_val=mass,
                rel_tol=rel_tol,
                answer_ok=ok,
                formula_ok=None,
                stem=None,
                proof=None,
            )

        raise ValueError(f"不支持的 chemistry_stoich 操作: {op}")


def grade_chemistry_stoich(checked_item: dict[str, Any], submitted: str) -> bool:
    op = checked_item.get("chem_op")
    if op == "balance":
        coeffs = list(checked_item["expected_coeffs"])
        try:
            return _parse_chem_coeffs(submitted, len(coeffs)) == coeffs
        except ValueError:
            return False
    if op == "molar_mass":
        cleaned = re.sub(r"\s*g\s*/\s*mol\s*$", "", submitted.strip(), flags=re.IGNORECASE)
        try:
            val = float(cleaned)
        except ValueError:
            return False
        return math.isclose(
            val,
            float(checked_item["expected_val"]),
            rel_tol=float(checked_item.get("rel_tol", 0.01)),
            abs_tol=0.0,
        )
    return False
