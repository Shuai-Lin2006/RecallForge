"""Exam design is independent of the student's current practice needs."""

from __future__ import annotations

import ast
import re
import hashlib
import json
from collections import Counter

from .engine import plan
from .profile_model import ExamSlot, Request


def coursepack_digest(pack) -> str:
    """Bind exported responses to the audited pack, independent of practice order."""
    raw = json.dumps(pack.model_dump(mode="json", exclude_defaults=True),
                     sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _assign(topics, levels, constraints):
    """Exact min-cost transportation with separable integer marginal costs."""
    import networkx as nx

    n = sum(levels)
    fixed = sum(t.exam_count or 0 for t in constraints.values())
    if fixed > n or any(
        t.exam_count and name not in topics for name, t in constraints.items()
    ):
        raise ValueError("指定考点题量超过总数或包含排除项")
    graph = nx.MultiDiGraph()
    graph.add_node("pool", demand=fixed - n)
    for level, count in enumerate(levels, 1):
        graph.add_node(level, demand=count)
    # Radix exceeds the total possible difference at each lower objective.
    radix = n * max(len(topics), n) + 1
    for rank, name in enumerate(topics):
        t = constraints[name]
        node = ("topic", name)
        graph.add_node(node, demand=-(t.exam_count or 0))
        if t.exam_count is None:
            for j in range(n - fixed):
                # Cost of an extra slot: missed breadth, concentration, evidence rank.
                graph.add_edge(
                    "pool",
                    node,
                    capacity=1,
                    weight=int(j > 0) * radix**3 + j * radix + rank,
                )
        limit = t.exam_count if t.exam_count is not None else n - fixed
        for level in sorted(set(t.exam_levels)):
            for j in range(min(levels[level - 1], limit)):
                graph.add_edge(node, level, capacity=1, weight=int(j > 0) * radix**2)
    try:
        flow = nx.min_cost_flow(graph)
    except nx.NetworkXUnfeasible as exc:
        raise ValueError("考点题量、允许难度与各级总题数无法同时满足") from exc
    assigned = {}
    for name in topics:
        counts = {
            level: sum(edges.values()) for level, edges in flow[("topic", name)].items()
        }
        assigned[name] = [
            level
            for j in range(max(counts.values(), default=0))
            for level, count in counts.items()
            if count > j
        ]
    return assigned


def check_constraints(exam, course, errors):
    counts = Counter(q.topic for q in exam)
    allowed = {t.name: t.exam_levels for t in course.topics}
    for t in course.topics:
        if t.exam_count is not None and counts[t.name] != t.exam_count:
            errors.append(f"{t.name} 实际题量与指定题量不一致")
    for q in exam:
        if q.topic in allowed and q.level not in allowed[q.topic]:
            errors.append(f"{q.topic} 试题超出允许难度")


def propose(request: Request, name: str, levels: list[int], points: int) -> dict:
    report = plan(request)
    course = next((c for c in report["courses"] if c["course"] == name), None)
    if not course or any("范围冲突" in a for a in report["alerts"]):
        raise ValueError("请确认课程名并先解决范围冲突")
    n = sum(levels)
    if (
        len(levels) != 3
        or min(levels) < 0
        or not 1 <= n <= 60
        or not n <= points <= n * 100
    ):
        raise ValueError("请提供三级非负题量，共 1–60 题，每题 1–100 分")
    rows = {r["topic"]: r for r in course["topics"] if r["priority"]}
    if not rows:
        raise ValueError("本课无可入卷考点")
    # Preserve input order on ties, even when practice priorities have changed.
    original = next(c for c in request.courses if c.name == name)
    if original.exam_points is not None and original.exam_points != points:
        raise ValueError("蓝图与指定总分不一致")
    topics = sorted(
        (t.name for t in original.topics if t.name in rows),
        key=lambda t: -rows[t]["importance"],
    )
    assigned = _assign(topics, levels, {t.name: t for t in original.topics})
    ordered = [
        (t, assigned[t][j]) for j in range(n) for t in topics if j < len(assigned[t])
    ]
    slots = [
        ExamSlot(
            topic=t,
            level=level,
            points=points // n + int(i < points % n),
            objective=("回忆", "应用", "迁移")[level - 1],
        ).model_dump()
        for i, (t, level) in enumerate(ordered)
    ]
    return dict(
        course=name,
        proposal_only=True,
        blueprint=slots,
        uncovered=[t for t in topics if not assigned[t]],
        optimizer="networkx.min_cost_flow",
        evidence={t: rows[t]["signals"] for t in topics},
        alerts=report["alerts"],
    )


def compare(exam, targets, errors: list[str]) -> dict:
    """Compare multisets so that rearranging sections never changes compliance."""
    expected = Counter((s.topic, s.level, s.points, s.objective) for s in targets)
    actual = Counter((q.topic, q.level, q.points, q.objective) for q in exam)
    if expected and expected != actual:
        errors.append("试卷与蓝图不一致，请核对考点、难度、分值及认知目标")

    def describe(counter):
        return [
            dict(topic=t, level=level, points=p, objective=o, count=n)
            for (t, level, p, o), n in counter.items()
        ]

    return dict(
        enforced=bool(expected),
        actual=describe(actual),
        missing=describe(expected - actual),
        unexpected=describe(actual - expected) if expected else [],
        total_points=sum(q.points for q in exam),
        types=dict(Counter(q.question_type for q in exam)),
    )


_INPUTS = {
    "sympy_calculus": ("op", "expr", "at", "y"),
    "sympy_algebra": ("lhs",),
    "sympy_linalg": ("linalg_op", "matrix", "rhs_vector"),
    "stats_prob": ("stats_op", "data", "weights", "params"),
    "scipy_stats": ("scipy_op", "data", "data2", "weights", "params", "target", "expr"),
    "logic_smt": ("logic_op", "expr", "lhs", "rhs"),
    "code_test": ("func_name", "test_cases"),
    "chemistry_stoich": ("chem_op", "expr"),
    "organic_chem": ("chem_op", "smiles", "smiles_b", "smarts"),
    "finance_accounting": ("fin_op", "data", "params", "target", "journal_entries"),
    "numeric_unit": ("formula_expr", "vars", "expected_unit"),
    "boolean_bitwise": ("expr", "vars", "mask_bits"),
}


def task_digest(spec: dict) -> str | None:
    """Fingerprint solver inputs, excluding answers, rubric, item IDs and prose."""
    name = spec["verifier"]
    if name not in _INPUTS:
        return None
    inputs = {k: spec.get(k) for k in _INPUTS[name]}
    if name == "finance_accounting" and spec.get("expected_unit"):
        inputs["expected_unit"] = spec["expected_unit"]
    if name == "scipy_stats" and spec.get("scipy_op") in ("quad", "ode_ivp"):
        inputs["expr"] = spec.get("expr") or spec.get("formula_expr")
    if name == "numeric_unit":
        for field in ("var_units", "circuit", "netlist"):
            if spec.get(field):
                inputs[field] = spec[field]
    for k in ("lhs", "formula_expr", "expr"):
        if k in inputs:
            inputs[k] = "".join(str(inputs[k] or spec.get("expr")).split()).replace(
                "−", "-"
            )
    raw = json.dumps([name, inputs], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def bind_prompt(prompt: str, spec: dict | None) -> str:
    """Optional numeric substitution, never a templating or expression language."""
    if spec and spec.get("circuit"):
        from .circuits import stem

        if prompt != "{{circuit}}":
            raise ValueError("电路题题面须使用 {{circuit}}")
        return stem(spec)
    if "{{" not in prompt:
        return prompt
    if not spec or spec.get("verifier") not in ("numeric_unit", "boolean_bitwise"):
        raise ValueError("题面参数仅支持数值与位运算题")
    values = spec.get("vars", {})
    expression = (
        spec.get("formula_expr") if spec["verifier"] == "numeric_unit" else None
    )
    expression = expression or spec.get("expr") or ""
    placeholders = re.compile(r"\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}")
    if not values or set(placeholders.findall(prompt)) != set(values):
        raise ValueError("题面参数与 vars 不一致")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError:
        raise ValueError("题面计算式语法错误") from None
    functions = {node.func for node in ast.walk(tree) if isinstance(node, ast.Call)}
    operands = {
        node.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and node not in functions
    }
    if not set(values) <= operands:
        raise ValueError("题面参数未参与计算")
    result = placeholders.sub(lambda m: str(values[m[1]]), prompt)
    if "{{" in result:
        raise ValueError("题面参数格式错误")
    return result
