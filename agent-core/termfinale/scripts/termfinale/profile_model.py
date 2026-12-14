"""Validated JSON contract shared by text clients and future host adapters."""

from __future__ import annotations
from datetime import date
from graphlib import CycleError, TopologicalSorter
from typing import Annotated, Literal, Self
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

Text = Annotated[str, Field(min_length=1, max_length=160, pattern=r"^[^\x00-\x1f]+$")]
Score = Annotated[int, Field(ge=0, le=100)]
Days = Annotated[int, Field(ge=1, le=180)]
Kind = Literal["计算", "理论", "记忆"]
Level = Literal["零基础", "学过但遗忘", "基本掌握"]
Exam = Literal["闭卷", "开卷", "考查"]


class Record(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, str_strip_whitespace=True, allow_inf_nan=False
    )


Style = Literal["温柔陪伴型", "学术严谨型", "直观启发型", "考试强化型"]


class Student(Record):
    style: Style = "直观启发型"
    school: Text | None = None
    college: Text | None = None
    major: Text | None = None
    year: Text | None = None
    curriculum: Text | None = None
    term: Text | None = None
    daily_minutes: int | None = Field(default=None, ge=1, le=720)
    level: Level | None = None
    by_kind: dict[Kind, Score] = Field(default_factory=dict)


class Evidence(Record):
    signal: Literal["教师重点", "考纲", "历年题", "资料提示", "题型", "排除"]
    origin: Literal["用户陈述", "资料标注", "真题挖掘"]
    locator: Text


Objective = Literal["回忆", "应用", "迁移"]


class ItemContext(Record):
    level: int = Field(ge=1, le=3)
    objective: Objective | None = None
    slot: Literal["drill", "exam"]
    item_id: Text


class Recall(Record):
    at: AwareDatetime
    rating: Literal["Again", "Hard", "Good", "Easy"]


class MemoryCard(Record):
    id: Text
    reviews: list[Recall] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if any(a.at >= b.at for a, b in zip(self.reviews, self.reviews[1:])):
            raise ValueError("同一卡片复习时刻须严格递增")
        return self


class SkillCheck(Record):
    context: dict[str, ItemContext] = Field(default_factory=dict, max_length=120)
    kind: Literal["诊断", "练习", "回忆", "错题"]
    marks: dict[Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")], bool] = Field(
        default_factory=dict, max_length=120
    )
    correct: int = Field(ge=0, le=1000)
    total: int = Field(ge=1, le=1000)

    @model_validator(mode="after")
    def valid(self) -> Self:
        if not self.context.keys() <= self.marks.keys():
            raise ValueError("题目背景缺少对应作答")
        if self.marks and (
            len(self.marks) != self.total or sum(self.marks.values()) != self.correct
        ):
            raise ValueError("题目记录与汇总不一致")
        if self.correct > self.total:
            raise ValueError("答对数不可超过题量")
        return self


class Topic(Record):
    activity_minutes: int | None = Field(default=None, ge=1, le=180)
    exam_count: int | None = Field(default=None, ge=0, le=60)
    exam_levels: list[Literal[1, 2, 3]] = Field(
        default_factory=lambda: [1, 2, 3], min_length=1, max_length=3
    )
    cards: list[MemoryCard] = Field(default_factory=list, max_length=100)
    name: Text
    prerequisites: list[Text] = Field(default_factory=list, max_length=99)
    chapter: int | None = Field(default=None, ge=1, le=999)
    kind: Kind = "理论"

    @field_validator("kind", mode="before")
    @classmethod
    def normalize_kind(cls, v):
        if isinstance(v, str):
            s = v.strip()
            if s in ("证明", "推导", "概念", "综合", "案例", "论述", "辨析"):
                return "理论"
            if s in ("编程", "代码", "实验", "应用", "建模"):
                return "计算"
            if s in ("背诵", "常识", "识记"):
                return "记忆"
        return v
    self_rating: Score | None = None
    complexity: list[Literal["理解", "公式", "关联", "运算", "先修"]] = Field(
        default_factory=list, max_length=5
    )
    evidence: list[Evidence] = Field(default_factory=list, max_length=20)
    results: list[SkillCheck] = Field(default_factory=list, max_length=100)


class ExamSlot(Record):
    topic: Text
    level: int = Field(ge=1, le=3)
    points: int = Field(ge=1, le=100)
    objective: Objective


class Course(Record):
    blueprint: list[ExamSlot] = Field(default_factory=list, max_length=60)
    name: Text
    category: Text | None = None
    credits: float | None = Field(default=None, gt=0, le=40)
    difficulty: Literal["基础", "普通", "困难"] | None = None
    exam: Exam | None = None
    debrief_minutes: int = Field(default=0, ge=0, le=120)
    exam_points: int | None = Field(default=None, ge=1, le=6000)
    mock_minutes: int = Field(default=0, ge=0, le=240)
    exam_date: date | None = None
    days: Days | None = None
    goal: Score | None = None
    level: Level | None = None
    weak: list[Text] = Field(default_factory=list, max_length=100)
    topics: list[Topic] = Field(min_length=1, max_length=100)
    note: str = Field(
        default="", max_length=1000, pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f]*$"
    )

    @model_validator(mode="after")
    def valid(self) -> Self:
        if self.blueprint and self.exam_points is not None and sum(s.points for s in self.blueprint) != self.exam_points:
            raise ValueError("蓝图与指定总分不一致")
        if self.debrief_minutes and not self.mock_minutes:
            raise ValueError("订正时段需同时指定模拟考试时长")
        names = {t.name for t in self.topics}
        if len(names) != len(self.topics) or not set(self.weak) <= names:
            raise ValueError("考点不能重名，薄弱项须来自本课")
        if any(slot.topic not in names for slot in self.blueprint):
            raise ValueError("蓝图考点须来自本课")
        for topic in self.topics:
            if len({card.id for card in topic.cards}) != len(topic.cards):
                raise ValueError("考点内卡片标识须唯一")
        graph = {t.name: t.prerequisites for t in self.topics}
        for parents in graph.values():
            if len(set(parents)) != len(parents) or not set(parents) <= names:
                raise ValueError("先修项须在本课且不可重复")
        try:
            TopologicalSorter(graph).prepare()
        except CycleError as err:
            raise ValueError("先修关系成环：" + " → ".join(err.args[1])) from None
        return self


class Policy(Record):
    minutes: int = Field(default=60, ge=1, le=720)
    days: Days = 3
    weak_below: Score = 60
    strong_at: Score = 85
    minimum_checks: int = Field(default=3, ge=1, le=100)
    recent_batches: int = Field(default=10, ge=1, le=10)
    credit_cap: int = Field(default=6, ge=1, le=20)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.weak_below >= self.strong_at:
            raise ValueError("掌握阈值必须高于薄弱阈值")
        return self


class Request(Record):
    as_of: date | None = None
    student: Student = Field(default_factory=Student)
    courses: list[Course] = Field(min_length=1, max_length=12)
    policy: Policy = Field(default_factory=Policy)

    @model_validator(mode="after")
    def valid(self) -> Self:
        if len({c.name for c in self.courses}) != len(self.courses):
            raise ValueError("课程名必须唯一")
        for c in self.courses:
            for t in c.topics:
                for card in t.cards:
                    if not self.as_of or card.reviews[-1].at.date() > self.as_of:
                        raise ValueError(
                            "复习记录需要 as_of，最近复习当地日期不能晚于计划起始日"
                        )
            if c.exam_date:
                if self.as_of is None:
                    raise ValueError("有考试日期时请明确计划起始日 as_of")
                days = (c.exam_date - self.as_of).days
                if not 1 <= days <= 180 or c.days not in (None, days):
                    raise ValueError("考试日期须在起始日后 1–180 天，且与剩余天数一致")
        return self
