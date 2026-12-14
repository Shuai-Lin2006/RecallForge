"""Batch loopback importer for review_session.json exported from study_app.html (`tf sync`).

Applies FSRS 4-button flashcard reviews to a validated copy of the student's profile, aggregates wrong-item error causes, and returns the updated
adaptive study plan and diagnostic queue in one command.
"""

from __future__ import annotations

import datetime
from collections import Counter
from typing import Any

from .engine import plan
from .feedback import _CAUSE_PRESCRIPTIONS
from .profile_model import Recall, Request

_RATING_MAP = {
    1: "Again",
    2: "Hard",
    3: "Good",
    4: "Easy",
    "1": "Again",
    "2": "Hard",
    "3": "Good",
    "4": "Easy",
    "again": "Again",
    "hard": "Hard",
    "good": "Good",
    "easy": "Easy",
}


def _parse_iso_dt(val: str | None) -> datetime.datetime:
    if not val:
        raise ValueError("每次复习须提供带时区的 at 时间")
    text = str(val).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(text)
    if dt.tzinfo is None:
        raise ValueError("复习时刻必须带时区")
    return dt


def sync_review_session(
    req: Request,
    session: dict[str, Any],
) -> tuple[Request, dict[str, Any]]:
    """Apply a study_app.html review_session.json onto a student profile."""
    if not isinstance(session, dict):
        raise ValueError("会话须为 JSON 对象")
    for field in ("fsrs_reviews", "wrong_items"):
        rows = session.get(field, [])
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError(f"{field} 须为记录列表")
    course_name = str(session.get("course") or "").strip()
    if not course_name:
        raise ValueError("review_session.json 缺少 course 课程名")
    course = next((c for c in req.courses if c.name == course_name), None)
    if course is None:
        raise ValueError(f"profile 中未找到课程：{course_name}")
    # Build a private draft. Re-validating the entire profile after each event
    # made cumulative exports increasingly expensive for large courses.
    draft = req.model_dump()
    target = next(c for c in draft["courses"] if c["name"] == course_name)
    topics = {t["name"]: t for t in target["topics"]}
    cards = {
        (name, card["id"]): card
        for name, topic in topics.items()
        for card in topic["cards"]
    }
    known = {
        key: {review["at"]: review["rating"] for review in card["reviews"]}
        for key, card in cards.items()
    }
    applied_reviews = 0
    skipped_reviews: list[dict[str, Any]] = []

    events = sorted(
        (
            (_parse_iso_dt(row.get("at")), row)
            for row in session.get("fsrs_reviews", [])
        ),
        key=lambda pair: pair[0],
    )
    for at_dt, entry in events:
        if not isinstance(entry.get("topic", ""), str) or not isinstance(
            entry.get("card", ""), str
        ):
            raise ValueError("考点与卡片标识须为文本")
        topic = entry.get("topic", "").strip()
        card = entry.get("card", "").strip()
        raw_rating = entry.get("rating")
        if type(raw_rating) not in (str, int):
            raise ValueError("评级须为 1–4 或 Again/Hard/Good/Easy")
        rating = _RATING_MAP.get(
            raw_rating.lower() if isinstance(raw_rating, str) else raw_rating
        )
        if topic not in topics or not card or rating is None:
            skipped_reviews.append(
                {"card": card, "topic": topic, "reason": "无效考点、卡片标识或评级"}
            )
            continue
        key = topic, card
        previous = known.setdefault(key, {}).get(at_dt)
        if previous is not None:
            if previous != rating:
                raise ValueError(
                    f"{topic} / {card} 在 {at_dt.isoformat()} 有冲突评级，请核对记录"
                )
            skipped_reviews.append(
                dict(card=card, topic=topic, reason="已同步", at=at_dt.isoformat())
            )
            continue
        current = cards.get(key)
        if current and at_dt < current["reviews"][-1]["at"]:
            skipped_reviews.append(
                dict(
                    card=card,
                    topic=topic,
                    at=at_dt.isoformat(),
                    reason="未导入的历史记录，时间早于最近评级，请核对",
                )
            )
            continue
        if req.as_of is not None and at_dt.date() > req.as_of:
            raise ValueError("复习日期晚于 as_of，请先核实剩余天数和考试日期并更新画像")
        if current is None:
            current = dict(id=card, reviews=[])
            topics[topic]["cards"].append(current)
            cards[key] = current
        current["reviews"].append(Recall(rating=rating, at=at_dt).model_dump())
        known[key][at_dt] = rating
        if draft["as_of"] is None or at_dt.date() > draft["as_of"]:
            draft["as_of"] = at_dt.date()
        applied_reviews += 1

    updated = Request.model_validate(draft)
    cause_counts: Counter[str] = Counter()
    cause_topics: dict[str, list[str]] = {}
    wrong_items = session.get("wrong_items") or []
    for w in wrong_items:
        code = str(w.get("cause") or "review")
        topic = str(w.get("topic") or "")
        cause_counts[code] += 1
        cause_topics.setdefault(code, [])
        if topic and topic not in cause_topics[code]:
            cause_topics[code].append(topic)

    error_taxonomy = [
        {
            "code": code,
            "label": _CAUSE_PRESCRIPTIONS.get(code, (code, "对照解析重点订正"))[0],
            "count": cnt,
            "topics": cause_topics.get(code, []),
            "prescription": _CAUSE_PRESCRIPTIONS.get(
                code, (code, "对照解析与必备采分要点重做同类题")
            )[1],
        }
        for code, cnt in cause_counts.most_common()
    ]

    revised_plan = plan(updated)
    return updated, {
        "ok": True,
        "course": course_name,
        "applied_reviews": applied_reviews,
        "skipped_reviews": skipped_reviews,
        "wrong_items_count": len(wrong_items),
        "error_taxonomy": error_taxonomy,
        "plan": revised_plan,
    }
