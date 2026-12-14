"""Ordinal priorities, bounded allocation and diagnostic updates."""

from __future__ import annotations
from fractions import Fraction
from typing import Any
from .profile_model import Course, Request, SkillCheck, Topic
from .learning import (
    activities,
    allocate,
    distribute,
    observations,
    sequence,
    course_shares,
    consolidate_mocks,
    mock_tasks,
    workload,
    wilson,
)
from .memory import forecast, reserve_reviews
from .intake import interpret, questions
from .psychometrics import enrich_rows_with_psychometrics

Row = dict[str, Any]


def assess(r: Request, c: Course, t: Topic) -> Row:
    p = r.policy
    signals = {e.signal for e in t.evidence}
    importance = max(
        [
            {
                "教师重点": 3,
                "考纲": 2,
                "历年题": 2,
                "题型": 1,
                "资料提示": 1,
                "排除": 0,
            }[s]
            for s in signals
        ]
        or [0]
    )
    factors = set(t.complexity)
    difficulty = len(factors) if factors else None
    reasons = [f"{e.origin} · {e.signal} · {e.locator}" for e in t.evidence]
    if not signals:
        reasons.append("考试重点未知，按一般候选处理")
    if factors:
        reasons.append("难度因素：" + "/".join(sorted(factors)))
    batch = t.results[-p.recent_batches :]
    k, n, submitted = observations(batch)
    details = {
        key: (mark, b.context.get(key)) for b in batch for key, mark in b.marks.items()
    }
    transfer = [
        mark for mark, ctx in details.values() if ctx and ctx.objective == "迁移"
    ]
    by_level = {}
    for level_id in (1, 2, 3):
        answers = [
            mark for mark, ctx in details.values() if ctx and ctx.level == level_id
        ]
        by_level[str(level_id)] = [sum(answers), len(answers)]
    interval = wilson(k, n)
    rating: float | None = None
    state = "未知"
    level = c.level or r.student.level
    if n:
        rating = k * 100 / n
        state = (
            "薄弱"
            if rating < p.weak_below and (n >= p.minimum_checks or t.name in c.weak)
            else "稳固"
            if rating >= p.strong_at
            and n >= p.minimum_checks
            and interval
            and interval[0] >= p.weak_below
            else "待巩固"
        )
        reasons.append(f"最近{len(batch)}批作答 {k}/{n}，优先于自评")
        if submitted > n:
            reasons.append(f"同题重复 {submitted - n} 次，仅计最后一次")
        if n < p.minimum_checks:
            reasons.append("样本少，暂不判稳固")
            if rating < p.weak_below and state != "薄弱":
                state = "未知"
                reasons.append("错答证据不足，换题诊断")
        elif rating >= p.strong_at and state != "稳固":
            reasons.append("作答区间下界仍在薄弱区，需换题复测")
    elif t.name in c.weak:
        state = "薄弱"
        reasons.append("自述薄弱")
    elif t.self_rating is not None or t.kind in r.student.by_kind:
        rating = (
            t.self_rating if t.self_rating is not None else r.student.by_kind[t.kind]
        )
        state = "薄弱" if rating < p.weak_below else "待巩固"
        reasons.append(f"自评 {rating}，未实测")
    elif level:
        state = "薄弱" if level == "零基础" else "待巩固"
        reasons.append("起点自评：" + level)
    else:
        reasons.append("掌握程度未知，先试一题")
    recheck = n > 0 and state == "未知"
    if "排除" in signals:
        tier = 0
        reasons.append("范围冲突，暂停并请核实" if len(signals) > 1 else "不在范围内")
    elif state == "稳固":
        tier = 1
    elif importance >= 2 and state == "薄弱":
        tier = 4
    elif importance >= 2 or state == "薄弱" or recheck:
        tier = 3
    else:
        tier = 2
    high_goal = c.goal is not None and c.goal >= 90
    demand = 1 if state in ("薄弱", "未知") else 3 if high_goal else 2
    transfer_gap = bool(transfer and not all(transfer) and state in ("待巩固", "稳固"))
    if transfer_gap and tier:
        demand = 3
        tier = max(tier, 2) if tier else 0
        reasons.append("迁移题有错答，安排不同情境的复测")
    action = {
        "薄弱": "补先修，拆步骤演算" if t.kind == "计算" else "先讲概念与反例，再复述",
        "未知": "先诊断，答错再讲",
        "待巩固": "先回忆，再做变式",
        "稳固": "抽查一道迁移题",
    }[state]
    if transfer_gap:
        action = "对比原例与迁移题的适用条件，再独立换题"
    if recheck:
        missed_levels = {ctx.level for ok, ctx in details.values() if not ok and ctx}
        if len(missed_levels) == 1:
            demand = next(iter(missed_levels))
            action = "定位上次失误，换一道同难度题复测"
        else:
            action = "定位上次失误，换一道题复测"
    if c.exam == "开卷":
        action += "，标来源索引"
    elif c.exam == "闭卷":
        action += "，合上资料作答"
    elif c.exam == "考查":
        action += "，用案例说明"
    if not tier:
        action = "暂停"
    return dict(
        topic=t.name,
        kind=t.kind,
        reported_minutes=t.activity_minutes,
        prerequisites=t.prerequisites,
        blocked_by=[],
        study_days=[],
        wilson95=interval,
        signals=[e.model_dump() for e in t.evidence],
        importance=importance,
        difficulty=difficulty,
        mastery=state,
        observed=[k, n],
        by_level=by_level,
        transfer_observed=[sum(transfer), len(transfer)],
        transfer_gap=transfer_gap,
        memory=[forecast(card, r.as_of) for card in t.cards] if r.as_of else [],
        review_minutes=0,
        recheck=recheck,
        priority=tier,
        practice_level=demand if tier else None,
        method=action,
        depth={
            "薄弱": "逐步推导",
            "未知": "先诊断",
            "待巩固": "方法与变式",
            "稳固": "抽查迁移",
        }[state]
        if tier
        else "暂停",
        reasons=reasons,
        minutes=0,
        questions=0,
    )


def horizon(req: Request, c: Course) -> int:
    if c.exam_date and req.as_of:
        return (c.exam_date - req.as_of).days
    return c.days or req.policy.days


def plan(request: Request) -> Row:
    r, alerts, changes = interpret(request)
    daily = r.student.daily_minutes or r.policy.minutes
    due = [horizon(r, c) for c in r.courses]
    courses: list[Row] = []
    for c, d in zip(r.courses, due):
        rows = [assess(r, c, t) for t in c.topics]
        rows = sequence(rows, alerts, c)
        adaptive_diagnostics = enrich_rows_with_psychometrics(rows, c, r)
        for row in rows:
            row["activities"] = activities(row, c)
        estimate = workload(c, rows, d)
        if not estimate:
            alerts.append(c.name + "：没有可安排的考点")
        for row in rows:
            if "范围冲突" in row["reasons"][-1]:
                alerts.append(
                    c.name + " / " + row["topic"] + "：范围冲突，请确认是否在范围内"
                )
        goal_band = (
            ("高分冲刺" if c.goal >= 90 else "及格保底" if c.goal <= 65 else "稳健达标")
            if c.goal is not None
            else None
        )
        courses.append(
            dict(
                course=c.name,
                workload_minutes=estimate,
                days=d,
                minutes=0,
                mock_minutes=0,
                debrief_minutes=0,
                topics=rows,
                adaptive_diagnostics=adaptive_diagnostics,
                constraints={
                    "credits": c.credits,
                    "category": c.category,
                    "difficulty": c.difficulty,
                    "goal": c.goal,
                    "goal_band": goal_band,
                    "level": c.level or r.student.level,
                    "exam": c.exam,
                    "budget_days_source": "用户" if c.days or c.exam_date else "默认",
                },
            )
        )
    calendar: list[Row] = []
    carry = [Fraction()] * len(r.courses)
    # Establish per-course totals before any equal-minute exchanges.
    for day in range(1, max(due) + 1):
        minutes = course_shares(day, daily, courses, r.policy.credit_cap, carry)
        blocks: list[Row] = []
        for summary, budget in zip(courses, minutes):
            if budget:
                summary["minutes"] += budget
                blocks.append({"course": summary["course"], "minutes": budget})
        calendar.append({"day": day, "blocks": blocks, "free": daily - sum(minutes)})
    for course, summary in zip(r.courses, courses):
        rows = summary["topics"]
        # Apportion once over the course budget, avoiding repeated daily rounding.
        reserved = None
        if course.mock_minutes:
            reserved = next(
                (
                    b
                    for day in reversed(calendar)
                    for b in day["blocks"]
                    if b["course"] == course.name
                    and b["minutes"] >= course.mock_minutes + course.debrief_minutes
                ),
                None,
            )
            if reserved is not None:
                summary["mock_minutes"] = course.mock_minutes
                summary["debrief_minutes"] = course.debrief_minutes
        slots = []
        for slot in calendar:
            for block in slot["blocks"]:
                if block["course"] != course.name:
                    continue
                left = block["minutes"]
                block["tasks"] = []
                if reserved is not None and block is reserved:
                    block["tasks"].extend(mock_tasks(course))
                    left -= course.mock_minutes + course.debrief_minutes
                if left:
                    slots.append((slot["day"], block, left))
        reserve_reviews(rows, slots, summary["days"], alerts, course.name)

    consolidate_mocks(r.courses, courses, calendar)
    for course, summary in zip(r.courses, courses):
        rows = summary["topics"]
        if course.mock_minutes and not summary["mock_minutes"]:
            alerts.append(course.name + "：当前分配未找到足够长的连续时段，未安排模拟卷")
        slots = []
        for day in calendar:
            for block in day["blocks"]:
                if block["course"] == course.name:
                    left = block["minutes"] - sum(t["minutes"] for t in block["tasks"])
                    if left:
                        slots.append((day["day"], block, left))
        summary["shortfall_minutes"] = max(
            0, summary["workload_minutes"] - summary["minutes"]
        )
        if summary["shortfall_minutes"]:
            alerts.append(
                f"{course.name}：按当前活动时长估算，完整一轮还差 {summary['shortfall_minutes']} 分钟"
            )
        allocate(rows, sum(capacity for _, _, capacity in slots))
        distribute(rows, slots)
        for row in rows:
            row["study_minutes"] = row["minutes"]
            row["minutes"] += row["review_minutes"]
            if not row["study_minutes"] and row["activities"]:
                alerts.append(f"{course.name} / {row['topic']}：时间不足，未排专项学习")
    return dict(
        schema_version=1,
        teaching={
            "style": r.student.style,
            "guidance": {
                "温柔陪伴型": "先给小步骤，指出可纠正的一处错误",
                "学术严谨型": "先列条件和定义，再逐式推导",
                "直观启发型": "先看变化关系，再解释符号",
                "考试强化型": "先列得分步骤，再提示失分位置",
            }[r.student.style],
        },
        student_context={
            "school": r.student.school,
            "college": r.student.college,
            "major": r.student.major,
            "year": r.student.year,
            "curriculum": r.student.curriculum,
            "term": r.student.term,
            "level": r.student.level,
            "school_used_for_exam_probability": False,
        },
        assumptions=questions(r),
        alerts=alerts,
        parsed=changes,
        daily_minutes=daily,
        total_minutes=sum(c["minutes"] for c in courses),
        courses=courses,
        calendar=calendar,
        normalized=r.model_dump(mode="json"),
    )


def update(req: Request, course: str, topic: str, check: SkillCheck) -> Request:
    snapshot = req.model_copy(deep=True)
    for c in snapshot.courses:
        for t in c.topics:
            if (c.name, t.name) == (course, topic):
                t.results = (t.results + [check])[-100:]
                return snapshot
    raise ValueError("请使用当前课程中存在的考点")
