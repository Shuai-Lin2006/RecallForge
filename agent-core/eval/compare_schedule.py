"""Small, reproducible schedule-policy comparison for RC2.

No model calls.  Compares the planner's actual allocation with two simple
baselines on identical course/profile inputs:
  * uniform: split study minutes equally across in-scope topics
  * weak-first: fill weak/high-priority topics first, then split the remainder

The script reports allocation shares and deadline/mock feasibility indicators;
it does not claim learning improvement.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from termfinale.engine import plan
from termfinale.profile_model import Request


def metrics(req: Request) -> dict:
    report = plan(req)
    course = report["courses"][0]
    topics = [t for t in course["topics"] if t["priority"] > 0]
    study = sum(t["minutes"] for t in topics)
    n = len(topics) or 1
    weak = [t for t in topics if t["mastery"] == "薄弱"]
    high = [t for t in topics if t["priority"] >= 4]

    def share(rows, total):
        got = sum(t["minutes"] for t in rows)
        return round(got / total, 4) if total else 0.0

    # Uniform: ignore priority; every in-scope topic gets the same share.
    uniform = {t["topic"]: round(study / n, 2) for t in topics}
    # Weak/high-priority first, then equal share of what remains.
    first = weak or high or topics[:1]
    first_ids = {t["topic"] for t in first}
    rest = [t for t in topics if t["topic"] not in first_ids]
    first_each = round(study / len(first), 2) if first else 0.0
    # weak-first is deliberately extreme: the first group consumes the budget.
    rest_each = 0.0
    weak_first = {t["topic"]: (first_each if t["topic"] in first_ids else rest_each) for t in topics}

    return {
        "course": course["course"],
        "topics": len(topics),
        "study_minutes": study,
        "mock_minutes": course.get("mock_minutes", 0),
        "mock_scheduled": any(
            task.get("topic") == "整卷模拟"
            for day in report["calendar"]
            for block in day["blocks"]
            for task in block.get("tasks", [])
        ),
        "shortfall_minutes": course.get("shortfall_minutes", 0),
        "baseline_weak_share": share(weak, study),
        "uniform_weak_share": round(sum(uniform[t["topic"]] for t in weak) / study, 4) if study else 0.0,
        "weak_first_weak_share": round(sum(weak_first[t["topic"]] for t in weak) / study, 4) if study else 0.0,
        "baseline_high_priority_share": share(high, study),
        "uniform_high_priority_share": round(sum(uniform[t["topic"]] for t in high) / study, 4) if study else 0.0,
        "weak_first_high_priority_share": round(sum(weak_first[t["topic"]] for t in high) / study, 4) if study else 0.0,
        "baseline_allocation": {t["topic"]: t["minutes"] for t in topics},
        "uniform_allocation": uniform,
        "weak_first_allocation": weak_first,
    }


def main() -> int:
    paths = sys.argv[1:]
    if not paths:
        print("usage: compare_schedule.py profile.json [profile.json ...]", file=sys.stderr)
        return 2
    out = []
    for p in paths:
        req = Request.model_validate_json(Path(p).read_bytes())
        out.append(metrics(req))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
