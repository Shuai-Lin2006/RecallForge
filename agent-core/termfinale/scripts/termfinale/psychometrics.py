"""Uncalibrated 2PL-inspired ranking with heuristic prerequisite adjustments.

Zero external dependencies — pure closed-form math for high-efficiency diagnostic
adaptation across any university discipline.
"""

from __future__ import annotations

import math
from collections import deque
from typing import Any

from .profile_model import Course, Request, Topic

_LEVEL_DIFFICULTY = {1: -0.9, 2: 0.0, 3: 0.9}
_LEVEL_DISCRIMINATION = {1: 1.25, 2: 1.4, 3: 1.55}


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def _logit(p: float) -> float:
    p = min(max(p, 1e-4), 1.0 - 1e-4)
    return math.log(p / (1.0 - p))


def estimate_topic_irt(
    t: Topic,
    course: Course,
    req: Request,
) -> dict[str, Any]:
    """Estimate MAP ability theta in [-3, 3] and posterior SE using 2PL IRT."""
    p = req.policy
    batch = t.results[-p.recent_batches :]

    # Latest outcome per unique question key (preserving TermFinale's latest-answer-only rule)
    latest: dict[str, tuple[bool, int, bool]] = {}
    for b in batch:
        for key, mark in b.marks.items():
            ctx = b.context.get(key)
            lvl = ctx.level if (ctx and ctx.level in (1, 2, 3)) else 2
            is_transfer = bool(ctx and ctx.objective == "迁移")
            latest[key] = (bool(mark), lvl, is_transfer)

    # Prior mean mu0 informed by declared self-rating or baseline level
    mu0 = 0.0
    sigma0 = 1.25
    if t.name in course.weak:
        mu0 = -0.85
        sigma0 = 1.05
    elif t.self_rating is not None:
        mu0 = _logit(min(max(t.self_rating / 100.0, 0.08), 0.92)) * 0.65
        sigma0 = 1.1
    elif t.kind in req.student.by_kind:
        mu0 = _logit(min(max(req.student.by_kind[t.kind] / 100.0, 0.08), 0.92)) * 0.55
        sigma0 = 1.15
    elif (course.level or req.student.level) == "零基础":
        mu0 = -0.95
        sigma0 = 1.05

    # At most six distinct response curves (level × transfer). Grouping keeps
    # the bounded solve independent of history size after latest-answer dedup.
    counts: dict[tuple[float, float], tuple[int, int]] = {}
    for mark, lvl, is_transfer in latest.values():
        a = _LEVEL_DISCRIMINATION[lvl] + (0.2 if is_transfer else 0.0)
        b = _LEVEL_DIFFICULTY[lvl] + (0.35 if is_transfer else 0.0)
        hits, total = counts.get((a, b), (0, 0))
        counts[a, b] = hits + int(mark), total + 1

    inv_var0 = 1.0 / (sigma0 * sigma0)
    theta = mu0
    if counts:
        # The log posterior is strictly concave. Its decreasing derivative
        # brackets the MAP, including optima outside the allowed interval.
        # A clipped Newton step can bounce between the two endpoints.
        lo, hi = -3.0, 3.0
        for _ in range(36):
            theta = (lo + hi) / 2
            gradient = (mu0 - theta) * inv_var0 + math.fsum(
                a * (hits - total * _sigmoid(a * (theta - b)))
                for (a, b), (hits, total) in counts.items()
            )
            if gradient > 0:
                lo = theta
            else:
                hi = theta
        theta = (lo + hi) / 2

    def information(a: float, b: float) -> float:
        prob = _sigmoid(a * (theta - b))
        return a * a * prob * (1.0 - prob)

    fisher_obs = math.fsum(
        total * information(a, b) for (a, b), (_, total) in counts.items()
    )
    post_se = 1.0 / math.sqrt(inv_var0 + fisher_obs)

    # Discrimination differs by level. Nearest difficulty need not maximize information.
    gain = {
        lv: information(_LEVEL_DISCRIMINATION[lv], b)
        for lv, b in _LEVEL_DIFFICULTY.items()
    }
    best_level = max(gain, key=gain.__getitem__)
    next_info = gain[best_level]

    return {
        "theta": round(theta, 3),
        "se": round(post_se, 3),
        "mastery_prob": round(_sigmoid(theta), 4),
        "observed_n": len(latest),
        "optimal_level": best_level,
        "next_fisher_info": round(next_info, 4),
    }


def _dag_order(names: list[str], prereqs: dict[str, list[str]]) -> tuple[list[str], dict[str, list[str]]]:
    """Return topological order (best-effort if cyclic) and children adjacency map."""
    name_set = set(names)
    children: dict[str, list[str]] = {n: [] for n in names}
    indeg: dict[str, int] = {n: 0 for n in names}
    for n in names:
        for p in prereqs.get(n, []):
            if p in name_set and p != n:
                children[p].append(n)
                indeg[n] += 1
    q = deque(n for n in names if indeg[n] == 0)
    order: list[str] = []
    while q:
        u = q.popleft()
        order.append(u)
        for v in children[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    for n in names:
        if n not in order:
            order.append(n)
    return order, children


def _downstream_counts(names: list[str], children: dict[str, list[str]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for start in names:
        seen: set[str] = set()
        stack = list(children.get(start, []))
        while stack:
            cur = stack.pop()
            if cur in seen or cur == start:
                continue
            seen.add(cur)
            stack.extend(children.get(cur, []))
        counts[start] = len(seen)
    return counts


def enrich_rows_with_psychometrics(
    rows: list[dict[str, Any]],
    course: Course,
    req: Request,
) -> list[dict[str, Any]]:
    """Attach 2PL IRT estimates, DAG Bayesian mastery propagation, and adaptive diagnostic ranking.

    Modifies rows in place with strictly additive fields so all legacy keys and contracts
    stay 100% backward-compatible.
    """
    topic_map = {t.name: t for t in course.topics}
    # A paused branch must not boost other topics or recommend a blocked task.
    names = [r["topic"] for r in rows if r["priority"] and not r["blocked_by"]]
    active = set(names)
    prereqs = {
        r["topic"]: [p for p in r["prerequisites"] if p in active]
        for r in rows
        if r["topic"] in active
    }
    order, children = _dag_order(names, prereqs)
    downstream = _downstream_counts(names, children)

    raw_irt: dict[str, dict[str, Any]] = {}
    for r in rows:
        t = topic_map.get(r["topic"])
        if t is not None:
            raw_irt[r["topic"]] = estimate_topic_irt(t, course, req)
        else:
            raw_irt[r["topic"]] = {
                "theta": 0.0,
                "se": 1.25,
                "mastery_prob": 0.5,
                "observed_n": 0,
                "optimal_level": 2,
                "next_fisher_info": 0.49,
            }

    post_prob = {n: est["mastery_prob"] for n, est in raw_irt.items()}
    inferred_from_downstream: dict[str, list[str]] = {n: [] for n in raw_irt}
    root_causes: dict[str, list[str]] = {n: [] for n in raw_irt}

    # Pass 1 (Upward credit propagation): strong observed downstream mastery softly raises
    # untested prerequisite posterior probability (Bayesian evidence from composite success).
    for u in reversed(order):
        if raw_irt[u]["observed_n"] > 0:
            continue
        strong_kids = [
            v
            for v in children[u]
            if raw_irt[v]["observed_n"] > 0 and post_prob[v] >= 0.68
        ]
        if strong_kids:
            kid_avg = sum(post_prob[v] for v in strong_kids) / len(strong_kids)
            # Soft noisy-AND upward update bounded at 0.82 until directly verified
            post_prob[u] = round(min(0.82, 0.45 * post_prob[u] + 0.55 * kid_avg), 4)
            inferred_from_downstream[u] = strong_kids

    # Pass 2 (Downward bottleneck propagation): weak prerequisites cap downstream posterior
    # and identify root-cause prerequisite blockers.
    row_by_name = {r["topic"]: r for r in rows}
    for v in order:
        weak_parents: list[str] = []
        for p in prereqs.get(v, []):
            if p not in post_prob:
                continue
            p_row = row_by_name.get(p, {})
            if post_prob[p] < 0.45 or p_row.get("mastery") == "薄弱":
                weak_parents.append(p)
        if weak_parents:
            # Transitive root causes (prefer deepest weak ancestors)
            roots: list[str] = []
            for p in weak_parents:
                if root_causes[p]:
                    roots.extend(root_causes[p])
                else:
                    roots.append(p)
            root_causes[v] = list(dict.fromkeys(roots))
            min_parent = min(post_prob[p] for p in weak_parents)
            # If v itself wasn't proven strong by >=2 checks, pull its posterior toward parent bottleneck
            if raw_irt[v]["observed_n"] < 2:
                post_prob[v] = round(min(post_prob[v], 0.5 * post_prob[v] + 0.5 * min_parent), 4)

    # Pass 3 (Adaptive CAT Diagnostic Priority): Fisher Info * Posterior Uncertainty * Topological Leverage * Importance
    diagnostics: list[dict[str, Any]] = []
    for r in rows:
        name = r["topic"]
        est = raw_irt[name]
        imp_factor = 1.0 + 0.35 * int(r.get("importance") or 0)
        topo_factor = 1.0 + 0.30 * downstream.get(name, 0)
        # Penalize diagnostic gain if blocked by weak prerequisite (diagnose root cause first!)
        blocker_penalty = 0.45 if root_causes[name] else 1.0
        diag_score = (
            est["next_fisher_info"]
            * est["se"]
            * imp_factor
            * topo_factor
            * blocker_penalty
        )
        # Exclude out-of-scope topics from diagnostic queue
        if name not in active:
            diag_score = 0.0
        r["diagnostic_basis"] = "uncalibrated" if est["observed_n"] else "no_direct_marks"
        r["diagnostic_observations"] = est["observed_n"]
        r["irt_theta"] = est["theta"]
        r["irt_se"] = est["se"]
        r["diagnostic_index"] = round(post_prob[name], 4)
        r["optimal_diagnostic_level"] = est["optimal_level"]
        r["downstream_reach"] = downstream.get(name, 0)
        r["root_cause_prereqs"] = root_causes[name]
        r["inferred_from_downstream"] = inferred_from_downstream[name]
        r["diagnostic_gain"] = round(diag_score, 4)
        if diag_score > 0:
            diagnostics.append(
                {
                    "topic": name,
                    "diagnostic_basis": r["diagnostic_basis"],
                    "diagnostic_observations": est["observed_n"],
                    "diagnostic_gain": round(diag_score, 4),
                    "recommended_level": est["optimal_level"],
                    "diagnostic_index": round(post_prob[name], 4),
                    "irt_se": est["se"],
                    "downstream_reach": downstream.get(name, 0),
                    "root_cause_prereqs": root_causes[name],
                }
            )

    diagnostics.sort(key=lambda d: (-d["diagnostic_gain"], d["diagnostic_index"], d["topic"]))
    return diagnostics
