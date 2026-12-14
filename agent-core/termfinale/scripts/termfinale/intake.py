"""Conservative Chinese input adapter. Keep unknown clauses visible."""

import re
from typing import Any, cast
from .profile_model import Evidence, Request, Style

DIGITS = "零一二三四五六七八九"


def number(s: str) -> int:
    if s.isascii():
        return int(s)
    if s == "两":
        return 2
    if "十" in s:
        a, b = s.split("十", 1)
        return 10 * (DIGITS.index(a) if a else 1) + (DIGITS.index(b) if b else 0)
    return DIGITS.index(s)


NUM = (
    r"([0-9]{1,3}|[一二三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九])"
)


def review_intent(text: str, req: Request) -> str:
    """Recognize a narrow exam request only when an existing course agrees."""
    m = re.fullmatch(
        r"(?:我想|我要|帮我)?(?:准备|复习|备考)(.{1,160}?)(?:的?期末(?:考试)?)?[。！!]?",
        text.strip(),
    )
    if m:
        found = [
            c.name
            for c in req.courses
            if m[1] in (c.name, c.name.removesuffix(" · 演示目录"))
        ]
        if len(found) == 1:
            return found[0]
    raise ValueError("没有唯一匹配的课程，请核实课程配置和复习意图")


def interpret(req: Request) -> tuple[Request, list[str], list[str]]:
    draft = req.model_copy(deep=True)
    notices: list[str] = []
    changes: list[str] = []
    for c in draft.courses:
        for clause in re.split(r"[，。；,\n！!;]", c.note):
            clause = clause.strip()
            if not clause:
                continue

            def record(obj: Any, field: str, value: Any) -> None:
                old = getattr(obj, field)
                if old is not None and old != value:
                    notices.append(
                        f"{c.name}：{clause} 与已填 {field}={old} 冲突，暂保留已填值，请确认"
                    )
                else:
                    setattr(obj, field, value)
                    changes.append(f"{c.name}：{clause} → {field}={value}")

            if clause in ("温柔陪伴型", "学术严谨型", "直观启发型", "考试强化型"):
                if (
                    "style" in draft.student.model_fields_set
                    and draft.student.style != clause
                ):
                    notices.append("讲解风格冲突，保留结构化选择")
                else:
                    draft.student.style = cast(Style, clause)
                    changes.append("讲解风格 → " + clause)
            elif m := re.fullmatch(
                r"(?:只剩下?|剩下?|只有|还有|距离考试还有|还剩)?"
                + NUM
                + "天(?:时间|后考试)?",
                clause,
            ):
                if (
                    c.exam_date
                    and draft.as_of
                    and number(m[1]) != (c.exam_date - draft.as_of).days
                ):
                    notices.append(
                        f"{c.name}：{clause} 与考试日期冲突，暂保留考试日期，请确认"
                    )
                else:
                    record(c, "days", number(m[1]))
            elif m := re.fullmatch(
                r"(?:每天|每日)(?:能|可|复习|可复习)?" + NUM + "(分钟|小时)", clause
            ):
                record(
                    draft.student,
                    "daily_minutes",
                    number(m[1]) * (60 if m[2] == "小时" else 1),
                )
            elif m := re.fullmatch(
                r"(?:目标|想考|希望考)([0-9]{1,3})分?(?:以上)?", clause
            ):
                record(c, "goal", int(m[1]))
            elif m := re.fullmatch(
                r"(?:模拟卷|整卷模拟|模拟考试)\s*([0-9]{1,3})\s*分钟", clause
            ):
                if not c.mock_minutes:
                    c.mock_minutes = int(m[1])
                    changes.append(f"{c.name}：模拟卷预留 {m[1]} 分钟")
                else:
                    record(c, "mock_minutes", int(m[1]))
            elif clause in ("开卷", "闭卷", "考查", "开卷考试", "闭卷考试"):
                record(c, "exam", clause[:2])
            elif clause in (
                "我平时没怎么听课",
                "没听过课",
                "零基础",
                "从零开始",
                "学过但遗忘",
                "基本掌握",
            ):
                record(
                    c,
                    "level",
                    clause if clause in ("学过但遗忘", "基本掌握") else "零基础",
                )
            elif m := re.fullmatch(
                r"(?:老师|教师)(?:重点强调了?|强调了?|重点是)第"
                + NUM
                + r"章(?:是重点)?",
                clause,
            ):
                hits = [t for t in c.topics if t.chapter == number(m[1])]
                if not hits:
                    notices.append(f"{c.name}：找不到对应章节，请确认 {clause}")
                for t in hits:
                    t.evidence.append(
                        Evidence(signal="教师重点", origin="用户陈述", locator=clause)
                    )
                    changes.append(f"{c.name}：{clause} → {t.name}（转述，未核实）")
            elif m := re.fullmatch(
                r"(计算|理论|记忆)题(?:比较多|偏多|很多|为主)", clause
            ):
                matches = [t for t in c.topics if t.kind == m[1]]
                if not matches:
                    notices.append(f"{c.name}：{clause}，尚未匹配考点")
                for topic in matches:
                    topic.evidence.append(
                        Evidence(signal="题型", origin="用户陈述", locator=clause)
                    )
                changes.append(f"{c.name}：{clause} → 题型偏好（转述）")
            elif any(
                clause in (t.name + "薄弱", "不懂" + t.name, "我不擅长" + t.name)
                for t in c.topics
            ):
                for t in c.topics:
                    if (
                        clause
                        in (t.name + "薄弱", "不懂" + t.name, "我不擅长" + t.name)
                        and t.name not in c.weak
                    ):
                        c.weak.append(t.name)
                        changes.append(f"{c.name}：{t.name} 自述薄弱")
            else:
                notices.append(f"{c.name}：未自动采用「{clause}」")
        c.note = ""
    checked = Request.model_validate(draft.model_dump())
    return checked, notices, changes


def questions(r: Request) -> list[str]:
    qs = []
    if not r.student.daily_minutes:
        qs.append("每天可用几分钟？30 / 60 / 120 / 自定")
    for c in r.courses:
        if c.days is None and c.exam_date is None:
            qs.append(f"{c.name} 还剩几天？1 / 3 / 7 / 自定")
        if (
            not c.level
            and not r.student.level
            and any(
                not t.results
                and t.self_rating is None
                and t.kind not in r.student.by_kind
                and t.name not in c.weak
                for t in c.topics
            )
        ):
            qs.append(f"{c.name} 当前基础？零基础 / 学过但遗忘 / 基本掌握")
    return qs
