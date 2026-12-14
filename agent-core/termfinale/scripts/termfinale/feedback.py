"""Score submitted deterministic or key-checked items across all registered verifiers,
with deterministic Error-Cause Taxonomy diagnosis.

Never auto-grades omissions or free-text 'manual' items. Explicitly reports whether
each graded item was backed by an independent computation ('verified') or an
author-supplied objective key ('key_checked').
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from .assessment import coursepack_digest
from .contracts import ContentInput, ensure_course_pack
from .course_map import practice_order
from .engine import plan, update
from .profile_model import ItemContext, Request, SkillCheck
from .verifiers import grade_submission

_CAUSE_PRESCRIPTIONS: dict[str, tuple[str, str]] = {
    "review": ("待复核", "核对原题条件与等价答案，确认是否确实答错"),
    "calculation_slip": ("计算失误", "逐步复算并检查中间结果"),
    "missing_rubric_point": ("采分点遗漏", "对照评分细则补全缺失的步骤"),
    "sign_error": ("符号/正负号失误", "验算前先单独核对方向约定、移项变号与导数负号，避免会做却丢分"),
    "unit_mismatch": ("量纲/单位遗漏或换算错误", "列式时把单位带入演算，终值统一核对 SI/工程前缀（如 mA↔A、μF↔F）"),
    "magnitude_slip": ("数量级/倍率或小数点偏差", "检查系数 2/π/10^n 及百分比与小数互转，做量级估算复核"),
    "partial_multi_choice": ("多选漏选或错选干扰项", "逐项列出正误依据，先排除绝对化表述，再对照教材边界条件"),
    "syntax_or_format": ("表达/格式或符号规范有误", "对照标准格式（分录借贷对齐、化学式配平、有效数字）重写最终答案"),
    "concept_confusion": ("概念理解或核心步骤偏差", "回到讲义【题型方法】与【易错诊所】重做同类变式，先口述判定条件再下笔"),
}

_NUM_RE = re.compile(r"[-−+]?\d+(?:\.\d+)?(?:/\d+)?")


def _extract_first_float(text: str) -> float | None:
    m = _NUM_RE.search(text.replace("−", "-"))
    if not m:
        return None
    tok = m.group(0)
    try:
        if "/" in tok:
            a, b = tok.split("/", 1)
            return float(a) / float(b) if float(b) != 0 else None
        val = float(tok)
        if "%" in text:
            return val / 100.0
        return val
    except ValueError:
        return None


def diagnose_error_cause(item: dict[str, Any], submitted: str) -> dict[str, str]:
    """Deterministically classify why a student's wrong submission failed."""
    vname = str(item.get("verifier") or "")
    exp_str = str(item.get("expected") or "")
    sub = submitted.strip()

    if vname == "numeric_unit":
        try:
            from .quantities import parse_quantity

            val, dim = parse_quantity(sub)
            exp_si = float(item["expected_si"])
            if dim != item.get("expected_dim"):
                return _cause("unit_mismatch")
            if math.isclose(val, -exp_si, rel_tol=0.05):
                return _cause("sign_error")
            if exp_si != 0 and any(
                math.isclose(abs(val / exp_si), f, rel_tol=0.05)
                for f in (10.0, 100.0, 1000.0, 0.1, 0.01, 0.001)
            ):
                return _cause("unit_mismatch")
        except Exception:
            return _cause("unit_mismatch")

    if vname == "objective_key" and item.get("objective_kind") == "multi_choice":
        sub_set = set(re.findall(r"[A-Za-z]", sub.upper()))
        exp_set = set(re.findall(r"[A-Za-z]", exp_str.upper()))
        if sub_set & exp_set:
            return _cause("partial_multi_choice")

    sv = _extract_first_float(sub)
    ev = _extract_first_float(exp_str)
    if sv is not None and ev is not None and ev != 0:
        if math.isclose(sv, -ev, rel_tol=0.03):
            return _cause("sign_error")
        ratio = abs(sv / ev)
        if any(
            math.isclose(ratio, f, rel_tol=0.05)
            for f in (10.0, 100.0, 1000.0, 0.1, 0.01, 0.001, 2.0, 0.5)
        ):
            return _cause("magnitude_slip")

    if vname in ("organic_chem", "chemistry_stoich", "finance_accounting") and len(sub) <= 2:
        return _cause("syntax_or_format")

    return _cause("concept_confusion")


def _cause(code: str) -> dict[str, str]:
    label, advice = _CAUSE_PRESCRIPTIONS[code]
    return {"code": code, "label": label, "prescription": advice}


def session_answers(session, content, audit):
    """Accept only submissions. Never trust keys, correctness or ratings from the page."""
    pack = ensure_course_pack(content)
    if session.get("course") != pack.course or session.get("pack_sha256") != coursepack_digest(pack):
        raise ValueError("作答与当前课程包不一致，请使用导出网页时的原课程包判分")
    answers = session.get("answers")
    if not isinstance(answers, dict):
        raise ValueError("导出的学习记录缺少 answers 作答对象")
    selected = {}
    manual = []
    for key, value in answers.items():
        item = audit["checked"].get(key)
        if not item or item.get("slot") not in ("drill", "exam"):
            raise ValueError(f"学习记录中存在未知试题 {key}")
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{key} 的作答须为非空文本")
        if item.get("status") == "manual" or item.get("verifier") == "code_test":
            manual.append(key)
        else:
            selected[key] = value
    if not selected:
        raise ValueError("本次没有可自动判分的作答，主观题请对照评分细则人工核对")
    return selected, manual


def grade(
    req: Request, content: ContentInput, audit: dict, answers: dict[str, str],
    *, from_snapshot: bool = False,
):
    if not audit["ok"] or not answers:
        raise ValueError("需要通过校验的试题与有效作答")
    pack = ensure_course_pack(content)
    by_topic: dict[str, dict[str, bool]] = {}
    contexts = {}
    graded: dict[str, dict] = {}
    cause_counts: Counter[str] = Counter()
    cause_topics: dict[str, list[str]] = {}

    for key, value in answers.items():
        item = audit["checked"].get(key)
        slot = item.get("slot") if item else None
        is_gradable_key = slot in ("drill", "exam")
        if (
            not item
            or item["status"] not in ("verified", "key_checked")
            or not is_gradable_key
        ):
            raise ValueError("题号不存在或该题不可自动判分")
        if not isinstance(value, str) or not value.strip():
            raise ValueError("请跳过未作答的题，作答须为非空字符串")
        try:
            correct = grade_submission(item, value)
        except ValueError as exc:
            raise ValueError(f"{key} 作答无法判分，{exc}") from exc
        topic = item.get("topic")
        if not topic:
            topic = pack.topics[int(key.split("-")[0])].topic
        trusted = item["status"] == "verified"
        if trusted:
            seen = by_topic.setdefault(topic, {})
            digest = item["task_sha256"]
            if digest in seen and seen[digest] != correct:
                raise ValueError(
                    "同一批次同一运算出现相反结果，请分批提交以保留先后顺序"
                )
            seen[digest] = correct
            item_meta = audit["course_map"]["items"][key]
            contexts.setdefault(topic, {})[digest] = ItemContext(
                level=item_meta["level"],
                objective=item_meta["objective"],
                slot=slot,
                item_id=key,
            )
        err_cause = None if correct else diagnose_error_cause(item, value)
        if err_cause is not None:
            code = err_cause["code"]
            cause_counts[code] += 1
            cause_topics.setdefault(code, [])
            if topic not in cause_topics[code]:
                cause_topics[code].append(topic)
        graded[key] = dict(
            topic=topic,
            verifier=item.get("verifier", "sympy_calculus"),
            applied_to_plan=trusted,
            verification_status=item["status"],
            correct=correct,
            expected=item["expected"],
            error_cause=err_cause,
        )
    # A browser export is cumulative. Re-importing unchanged evidence must
    # not evict unrelated marks from the recent-batch window. Plain answer
    # maps still represent explicit new attempts, even with identical scores.
    unchanged = set()
    previous = {
        t.name: t.results[-1]
        for c in req.courses if c.name == pack.course
        for t in c.topics if t.results
    }
    for name, marks in by_topic.items():
        batch = SkillCheck(
            kind="练习",
            correct=sum(marks.values()),
            total=len(marks),
            marks=marks,
            context=contexts[name],
        )
        if from_snapshot and previous.get(name) == batch:
            unchanged.add(name)
            continue
        req = update(req, pack.course, name, batch)
    for result in graded.values():
        if result["topic"] in unchanged:
            result["applied_to_plan"] = False
    revised = plan(req)
    course = next(c for c in req.courses if c.name == pack.course)
    summary = next(c for c in revised["courses"] if c["course"] == pack.course)
    rows = {r["topic"]: r for r in summary["topics"] if r["priority"]}
    _, next_drill = practice_order(pack, rows, audit["checked"], course)

    error_taxonomy = [
        {
            "code": code,
            "label": _CAUSE_PRESCRIPTIONS[code][0],
            "count": cnt,
            "topics": cause_topics.get(code, []),
            "prescription": _CAUSE_PRESCRIPTIONS[code][1],
        }
        for code, cnt in cause_counts.most_common()
    ]
    return req, dict(
        items=graded,
        unchanged_topics=sorted(unchanged),
        plan=revised,
        next_drill=next_drill,
        error_taxonomy=error_taxonomy,
    )
