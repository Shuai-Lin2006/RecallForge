"""Explicit student recall logs, replayed by py-fsrs. Never infer a rating from a grade."""

from __future__ import annotations

from collections import deque
from datetime import date, datetime, time, timezone
from functools import lru_cache

from .profile_model import MemoryCard, Recall, Request


@lru_cache(maxsize=1)
def _scheduler():
    from fsrs import Scheduler

    return Scheduler(enable_fuzzing=False)


def record_review(
    request: Request, course: str, topic: str, card_id: str, event: Recall
) -> Request:
    data = request.model_dump()
    for c in data["courses"]:
        if c["name"] != course:
            continue
        for t in c["topics"]:
            if t["name"] != topic:
                continue
            card = next((v for v in t["cards"] if v["id"] == card_id), None)
            if card is None:
                card = dict(id=card_id, reviews=[])
                t["cards"].append(card)
            card["reviews"].append(event.model_dump())
            return Request.model_validate(data)
    raise ValueError("复习记录须指向本课已有考点")


def forecast(history: MemoryCard, start: date) -> dict:
    from fsrs import Card, Rating

    scheduler = _scheduler()
    # A local replay never mixes cards, and a fixed internal ID avoids clock-derived IDs.
    card = Card(card_id=1, due=history.reviews[0].at.astimezone(timezone.utc))
    for event in history.reviews:
        card, _ = scheduler.review_card(
            card,
            Rating[event.rating],
            review_datetime=event.at.astimezone(timezone.utc),
        )
    latest = history.reviews[-1].at
    local_due = card.due.astimezone(latest.tzinfo)
    ref = max(latest, datetime.combine(start, time.min, tzinfo=latest.tzinfo))
    return dict(
        card=history.id,
        reviews=len(history.reviews),
        due=local_due.isoformat(),
        due_day=(local_due.date() - start).days + 1,
        evaluated_at=ref.isoformat(),
        retrievability=scheduler.get_card_retrievability(
            card, current_datetime=ref.astimezone(timezone.utc)
        ),
        stability=round(float(card.stability), 4) if card.stability is not None else None,
        difficulty=round(float(card.difficulty), 4) if card.difficulty is not None else None,
        state=card.state.name if hasattr(card.state, "name") else str(card.state),
        scheduled_day=None,
    )


def reserve_reviews(rows, slots, horizon, alerts, name):
    """Budget one pending event per card. No simulated future student outcomes."""
    pending = []
    for row in rows:
        for event in row["memory"]:
            if not row["activities"]:
                event["status"] = "blocked"
            elif event["due_day"] > horizon:
                event["status"] = "after_exam"
            else:
                pending.append((event, row))
    # All overdue & Day-1 cards compete by lowest retrievability first (highest forgetting risk);
    # future due cards remain ordered chronologically by due_day, then lowest retrievability.
    pending.sort(
        key=lambda pair: (
            max(1, pair[0]["due_day"]),
            pair[0]["retrievability"],
            pair[0]["due_day"],
        )
    )
    queue = deque(pending)
    for day, block, minutes in slots:
        while queue and minutes >= 2 and queue[0][0]["due_day"] <= day:
            event, row = queue.popleft()
            event.update(status="scheduled", scheduled_day=day)
            block["tasks"].append(
                dict(
                    topic=row["topic"],
                    card=event["card"],
                    activity="无提示回忆后自行评级",
                    due=event["due"],
                    minutes=2,
                )
            )
            row["review_minutes"] += 2
            minutes -= 2
    for event, row in queue:
        event["status"] = "no_capacity"
        alerts.append(
            f"{name} / {row['topic']}：到期卡片 {event['card']} 无可用复习时段"
        )
