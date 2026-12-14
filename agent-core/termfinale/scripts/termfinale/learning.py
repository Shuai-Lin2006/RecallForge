"""Cold-start decisions from bounded observations and explicit prerequisites."""

from __future__ import annotations

from fractions import Fraction
from math import sqrt
from typing import Any

from .profile_model import Course, SkillCheck

Row = dict[str, Any]
MIN_SESSION = 5


def observations(batches: list[SkillCheck]) -> tuple[int, int, int]:
    """Only the latest answer to a given exercise counts in this window."""
    unique = {}
    k = n = submitted = 0
    for batch in batches:
        submitted += batch.total
        if batch.marks:
            unique.update(batch.marks)
        else:  # legacy and explicitly recorded aggregate diagnostics
            k += batch.correct
            n += batch.total
    return k + sum(unique.values()), n + len(unique), submitted


def wilson(k: int, n: int) -> list[float] | None:
    """95% score interval under independent Bernoulli sampling, in percent."""
    if not n:
        return None
    z = 1.96
    center = k + z * z / 2
    margin = z * sqrt(k * (1 - k / n) + z * z / 4)
    return [
        max(0.0, min(100.0, 100 * x / (n + z * z)))
        for x in (center - margin, center + margin)
    ]


def sequence(rows: list[Row], alerts: list[str], course: Course) -> list[Row]:
    """Visit each priority target's prerequisite closure first. Graph validated at intake."""
    index = {row["topic"]: row for row in rows}
    ordered = {}

    def visit(name):
        row = index[name]
        if name in ordered:
            return
        if row["priority"]:
            for parent in row["prerequisites"]:
                visit(parent)
                if not index[parent]["priority"] or index[parent]["blocked_by"]:
                    row["blocked_by"].append(parent)
            if row["blocked_by"]:
                reason = "先修范围待确认：" + "、".join(row["blocked_by"])
                row["reasons"].append(reason)
                alerts.append(f"{course.name} / {name}：{reason}")
        ordered[name] = row

    for row in sorted(rows, key=lambda x: (-x["priority"], -x["importance"])):
        visit(row["topic"])
    return list(ordered.values())


def activities(row: Row, course: Course) -> list[str]:
    """Explicit work to budget, never a prediction of exam probability."""
    if not row["priority"] or row["blocked_by"]:
        return []
    start = {
        "计算": "拆解例题并检查条件",
        "理论": "辨析定义与反例",
        "记忆": "按线索分组再遮盖复述",
    }[row["kind"]]
    steps = {
        "薄弱": [start, "独立模仿", "错因订正", "换条件复测"],
        "未知": ["无提示诊断", "按错因选例或变式"],
        "待巩固": ["主动回忆", "独立变式"],
        "稳固": ["延迟抽查"],
    }[row["mastery"]]
    if row["transfer_gap"]:
        steps = ["对照原例与新条件", "独立迁移复测"]
    if row["recheck"]:
        steps = ["核对错因", "换题复测"]
    if row["mastery"] != "稳固":
        if row["importance"] >= 2:
            steps.append(
                "限时按考纲自测" if course.exam != "开卷" else "限时定位并应用"
            )
        if (
            not row["transfer_gap"]
            and course.goal is not None
            and course.goal >= 90
            and row["practice_level"] == 3
        ):
            steps.append("跨情境迁移")
    return steps


def split(
    total: int, weights: list[Fraction], carry: list[Fraction] | None = None
) -> list[int]:
    """Largest remainder. Optional carry rotates rounding losses across days."""
    denominator = sum(weights, Fraction())
    if not denominator:
        return [0] * len(weights)
    exact = [total * w / denominator for w in weights]
    out = [int(n) for n in exact]
    residual = [x - floor for x, floor in zip(exact, out)]
    if carry is not None:
        residual = [a + b for a, b in zip(residual, carry)]
    order = sorted(
        (i for i, w in enumerate(weights) if w and exact[i] != out[i]),
        key=residual.__getitem__,
        reverse=True,
    )
    for i in order[: total - sum(out)]:
        out[i] += 1
        residual[i] -= 1
    if carry is not None:
        carry[:] = residual
    return out


def allocate(rows: list[Row], minutes: int) -> None:
    """Guarantee a first contact before distributing surplus by workload."""
    eligible = [r for r in rows if r["activities"]]
    selected = eligible[: max(1, minutes // MIN_SESSION)]
    if not selected:
        return
    base = min(MIN_SESSION, minutes)
    costs = []
    for row in selected:
        costs.append(Fraction(len(row["activities"]) * row["exercise_minutes"]))
    extras = split(minutes - base * len(selected), costs)
    for row, extra in zip(selected, extras):
        row["minutes"] = base + extra
        limit = {"稳固": 1, "薄弱": 6}.get(row["mastery"], 4)
        if row["minutes"] >= MIN_SESSION:
            row["questions"] = min(
                limit, max(1, row["minutes"] // row["exercise_minutes"])
            )


def distribute(rows: list[Row], slots: list[tuple[int, Row, int]]) -> None:
    """Front-load first contact, then spread remaining work across usable days."""
    remaining = [row["minutes"] for row in rows]
    for pos, (day, block, capacity) in enumerate(slots):
        days_left = len(slots) - pos
        amounts = [0] * len(rows)
        left = capacity
        # Unseen topics first, in dependency order. Avoid splitting small tasks
        # when a later day is available. Every visit follows the first exposure.
        order = sorted(
            range(len(rows)),
            key=lambda i: (
                bool(rows[i]["study_days"]),
                rows[i]["study_days"][-1:] or [0],
            ),
        )
        for i in order:
            n = remaining[i]
            if not n or left < MIN_SESSION:
                continue
            take = min(left, n, max(MIN_SESSION, (n + days_left - 1) // days_left))
            if n - take < MIN_SESSION and n <= left:
                take = n
            amounts[i] = take
            remaining[i] -= take
            left -= take
        # Use residual capacity on active topics first. With sub-five-minute
        # budgets this also permits a short recall instead of losing the slot.
        for i in sorted(order, key=lambda i: not amounts[i]):
            if not left:
                break
            take = min(left, remaining[i])
            amounts[i] += take
            remaining[i] -= take
            left -= take
        for i in order:
            if amounts[i]:
                row = rows[i]
                block["tasks"].append(
                    dict(
                        topic=row["topic"],
                        minutes=amounts[i],
                        activity="间隔回忆与复测"
                        if row["study_days"]
                        else row["method"],
                    )
                )
                row["study_days"].append(day)


def workload(course: Course, rows: list[Row], horizon: int) -> int:
    """One teaching pass, due recall events, and explicit exam practice, all in minutes."""
    total = 0
    for row in rows:
        if not row["activities"]:
            continue
        pace = 12 if (row["difficulty"] or 0) >= 3 else 8
        row["exercise_minutes"] = row["reported_minutes"] or (
            pace + 2 * (course.difficulty == "困难")
        )
        total += len(row["activities"]) * row["exercise_minutes"]
        total += sum(2 for card in row["memory"] if card["due_day"] <= horizon)
    return total + course.mock_minutes + course.debrief_minutes if total else 0


def course_shares(day, daily, courses, credit_cap, carry):
    """Protect nearer deadlines first. Only spare capacity follows credit preference."""
    active = [
        i for i, c in enumerate(courses) if c["workload_minutes"] and c["days"] >= day
    ]
    shares = [Fraction() for _ in courses]
    spare = Fraction(daily)
    for deadline in sorted({courses[i]["days"] for i in active}):
        cohort = [i for i in active if courses[i]["days"] == deadline]
        remaining = {
            i: max(0, courses[i]["workload_minutes"] - courses[i]["minutes"])
            for i in cohort
        }
        demand = sum(remaining.values())
        if not demand:
            continue
        protected = min(spare, Fraction(demand, deadline - day + 1))
        for i in cohort:
            shares[i] = protected * remaining[i] / demand
        spare -= protected
    if active and spare:
        preference = {
            i: min(Fraction(str(courses[i]["constraints"]["credits"] or 1)), credit_cap)
            for i in active
        }
        total = sum(preference.values())
        for i in active:
            shares[i] += spare * preference[i] / total
    return split(daily, shares, carry)


def consolidate_mocks(courses, summaries, calendar):
    """Repair split mock slots using only uncommitted study minutes.

    Existing mocks and due recalls stay on their original days. A swap moves
    equal minutes in opposite directions before both course deadlines.
    """
    missing = [
        (i, c.mock_minutes + c.debrief_minutes)
        for i, c in enumerate(courses)
        if c.mock_minutes and not summaries[i]["mock_minutes"]
    ]
    if not missing:
        return
    deadlines = [s["days"] for s in summaries]
    names = {c.name: i for i, c in enumerate(courses)}
    free = [[0] * len(courses) for _ in calendar]
    booked = [[[] for _ in courses] for _ in calendar]
    for d, day in enumerate(calendar):
        for block in day["blocks"]:
            i = names[block["course"]]
            booked[d][i] = block["tasks"]
            free[d][i] = block["minutes"] - sum(t["minutes"] for t in block["tasks"])

    # Earliest deadlines first. Within each repair, give courses with the
    # tightest deadlines first choice of replacement time.
    order = sorted(range(len(courses)), key=deadlines.__getitem__)
    for i, need in sorted(missing, key=lambda pair: (deadlines[pair[0]], -pair[1])):
        if sum(day[i] for day in free) < need:
            continue
        for target in sorted(range(deadlines[i]), key=lambda d: (-free[d][i], -d)):
            if sum(free[target]) < need:
                continue
            deficit = max(0, need - free[target][i])
            sources = [day[i] for day in free]
            sources[target] = 0
            swaps = []
            for j in order:
                if not deficit:
                    break
                if j == i or not free[target][j]:
                    continue
                available = free[target][j]
                # Leave early study days intact when later days can trade.
                for d in reversed(range(min(deadlines[i], deadlines[j]))):
                    take = min(deficit, available, sources[d])
                    if take:
                        swaps.append((d, j, take))
                        sources[d] -= take
                        available -= take
                        deficit -= take
                    if not available or not deficit:
                        break
            if deficit:
                continue  # Never commit a partial repair.
            for d, j, take in swaps:
                free[d][i] -= take
                free[d][j] += take
                free[target][j] -= take
                free[target][i] += take
            free[target][i] -= need
            c = courses[i]
            booked[target][i][:0] = mock_tasks(c)
            summaries[i].update(
                mock_minutes=c.mock_minutes, debrief_minutes=c.debrief_minutes
            )
            break

    for d, day in enumerate(calendar):
        day["blocks"] = [
            dict(
                course=c.name,
                minutes=free[d][i] + sum(t["minutes"] for t in tasks),
                tasks=tasks,
            )
            for i, (c, tasks) in enumerate(zip(courses, booked[d]))
            if free[d][i] or tasks
        ]


def mock_tasks(course: Course) -> list[Row]:
    tasks = [{"topic": "整卷模拟", "minutes": course.mock_minutes}]
    if course.debrief_minutes:
        tasks.append({"topic": "错题订正", "minutes": course.debrief_minutes})
    return tasks
