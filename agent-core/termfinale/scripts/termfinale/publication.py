"""Model-agnostic semantic publication IR and deterministic layout compiler (G1.2 v2.0).

Compiles BOTH legacy G1/G1.1 Draft and G1.2 universal CoursePack into a single
canonical PublicationDocument with unified visual asset bindings, discipline-agnostic
teaching blocks (code, experiments, case studies, comparisons, tables, figures, formulas),
independent drills/exam questions, and deterministic answer-space allocation.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Annotated, Any, Literal, Union
from pydantic import Field
from .contracts import (
    AssessmentItem,
    ContentInput,
    CoursePack,
    Draft,
    TopicModule,
    ensure_course_pack,
)
from .diagrams import compile_diagram
from .visuals import reviewed_refs, supplemental_scene
from .math_format import to_typst_math
from .profile_model import Record, Text

SCHEMA_VERSION = "2.1.0"

_RUBRIC_PTS_RE = re.compile(r"[（(]\s*([0-9]{1,3})\s*分\s*[）)]")
_WS_RE = re.compile(r"[ \t]+")
_SEC_PREFIX_RE = re.compile(r"^(?:[一二三四五六七八九十百]+|[0-9]+)[、.．]\s*")
_OPT_PREFIX_RE = re.compile(r"^[A-Fa-f][.、．:：)]\s*")


def _clean_section_title(s: str) -> str:
    cleaned = _SEC_PREFIX_RE.sub("", _norm_text(s))
    return cleaned or _norm_text(s)


def _clean_option_text(s: str) -> str:
    cleaned = _OPT_PREFIX_RE.sub("", _norm_text(s))
    return cleaned or _norm_text(s)


def _norm_text(s: str) -> str:
    return _WS_RE.sub(" ", s.strip())


def resolve_question_type(
    qtype: str,
    verif_spec: dict | None = None,
    prompt: str = "",
    step_count: int = 2,
    options_count: int = 0,
) -> Literal[
    "choice",
    "multi_choice",
    "true_false",
    "fill",
    "short",
    "calculation",
    "proof",
    "code",
    "case",
    "essay",
]:
    if qtype != "auto":
        return qtype  # type: ignore[return-value]
    if options_count >= 2:
        if verif_spec and verif_spec.get("kind") == "multi_choice":
            return "multi_choice"
        return "choice"
    if verif_spec:
        vname = verif_spec.get("verifier")
        if vname == "objective_key":
            k = verif_spec.get("kind", "fill")
            return k if k in ("choice", "multi_choice", "true_false") else "fill"
        if vname in (
            "sympy_calculus",
            "sympy_algebra",
            "sympy_linalg",
            "numeric_unit",
            "stats_prob",
            "scipy_stats",
            "chemistry_stoich",
            "organic_chem",
            "finance_accounting",
        ):
            op = verif_spec.get("op")
            return "short" if op == "value" else "calculation"
        if vname in ("boolean_bitwise", "logic_smt"):
            return "calculation"
        if vname == "code_test":
            return "code"
    if any(k in prompt for k in ("证明", "推导", "验证恒等")):
        return "proof"
    if any(k in prompt for k in ("编写代码", "写出函数", "程序输出", "代码")):
        return "code"
    if len(prompt) >= 45 or step_count >= 3:
        return "essay"
    return "short"


def compute_answer_layout(
    qtype: str,
    op: str,
    points: int,
    level: int,
    step_count: int,
    *,
    has_figure: bool = False,
) -> tuple[
    int, Literal["blank_math", "lined_essay", "inline_short", "choice_inline"], int
]:
    """Deterministically allocate exam answer space (mm), style, and line count."""
    if qtype in ("choice", "multi_choice", "true_false"):
        return 10, "choice_inline", 0
    if qtype == "fill":
        return 14, "inline_short", 1
    if qtype == "short":
        space = max(24, min(48, 18 + points * 2 + (level - 1) * 5))
        if has_figure:
            space = max(22, space - 8)
        lines = max(2, min(5, round(space / 9)))
        return space, "lined_essay", lines
    if qtype in ("essay", "case"):
        space = max(42, min(102, 26 + points * 2 + (level - 1) * 7 + step_count * 4))
        if has_figure:
            space = max(34, min(68, space - 20))
            lines = max(3, min(6, round(space / 11.0)))
        else:
            lines = max(4, min(10, round(space / 9.5)))
        return space, "lined_essay", lines
    if qtype == "code":
        space = max(
            42, min(92, 28 + int(points * 1.5) + (level - 1) * 6 + step_count * 4)
        )
        if has_figure:
            space = max(34, space - 12)
        return space, "blank_math", 0
    # calculation or proof: open blank workspace for derivations & stacked fractions
    base = 24 if qtype == "calculation" else 34
    space = base + int(points * 1.15) + (level - 1) * 6 + max(0, step_count - 2) * 3
    if op == "implicit":
        space += 6
    if has_figure:
        space = max(32, space - 14)
    space = max(34, min(104, space))
    return space, "blank_math", 0


def parse_rubric_steps(steps: list[str]) -> list["RubricStep"]:
    parsed: list[RubricStep] = []
    for idx, raw in enumerate(steps, 1):
        matches = _RUBRIC_PTS_RE.findall(raw)
        pts = sum(int(x) for x in matches) if matches else None
        clean = _norm_text(_RUBRIC_PTS_RE.sub("", raw))
        parsed.append(RubricStep(step=idx, text=clean, points=pts))
    return parsed


# --- Unified Semantic Publication Blocks ---


class ParagraphBlock(Record):
    kind: Literal["paragraph"] = "paragraph"
    text: str


class DefinitionBlock(Record):
    kind: Literal["definition"] = "definition"
    number: str
    title: str
    body: str


class TheoremBlock(Record):
    kind: Literal["theorem"] = "theorem"
    variant: Literal[
        "theorem", "rule", "corollary", "principle", "remark", "pitfall", "summary"
    ] = "rule"
    number: str
    title: str
    body: str


class FormulaBlock(Record):
    kind: Literal["formula"] = "formula"
    number: str
    expr_id: str | None = None
    display_text: str | None = None
    label: str
    caption: str | None = None
    explanation: str | None = None
    asset_id: str | None = None
    file: str = ""


class TableBlock(Record):
    kind: Literal["table"] = "table"
    number: str
    caption: str
    headers: list[str]
    rows: list[list[str]]


class FigureBlock(Record):
    kind: Literal["figure"] = "figure"
    number: str
    asset_id: str | None = None
    file: str = ""
    caption: str
    location: str
    alt: str
    note: str | None = None
    scene: dict[str, Any] | None = None


class CodeBlock(Record):
    kind: Literal["code"] = "code"
    number: str
    language: str
    title: str
    source: str
    explanation: str | None = None


class ExperimentPubBlock(Record):
    kind: Literal["experiment"] = "experiment"
    number: str
    title: str
    objective: str
    setup: str | None = None
    procedure: list[str]
    observation: str | None = None
    conclusion: str


class CaseStudyPubBlock(Record):
    kind: Literal["case_study"] = "case_study"
    number: str
    title: str
    context: str
    analysis: str
    takeaway: str


class PatternPubBlock(Record):
    kind: Literal["pattern"] = "pattern"
    number: str
    title: str
    cue: str
    steps: list[str]
    guard: str | None = None


class ErrorClinicPubBlock(Record):
    kind: Literal["error_clinic"] = "error_clinic"
    number: str
    title: str
    wrong: str
    why: str
    right: str


class CitationBlock(Record):
    kind: Literal["citation"] = "citation"
    index: int
    unit: str
    file: str
    location: str
    quote: str
    visual_note: str | None = None


class RubricStep(Record):
    step: int
    text: str
    points: int | None = None


class AnswerBlock(Record):
    kind: Literal["answer"] = "answer"
    value: str
    is_open: bool = False
    verifier: str = "manual_rubric"
    verification_status: Literal["verified", "key_checked", "manual"] = "manual"
    rubric: list[RubricStep] = Field(default_factory=list)
    rubric_note: str | None = None


class ExplanationBlock(Record):
    kind: Literal["explanation"] = "explanation"
    problem_id: str
    has_proof: bool = False
    steps: list[str]
    trap: str | None = None


class ExampleBlock(Record):
    kind: Literal["example"] = "example"
    number: str
    title: str | None = None
    eq_number: str | None = None
    level: int
    question_type: str
    problem_id: str
    op: str
    prompt: str
    has_stem: bool
    has_proof: bool
    figures: list[FigureBlock] = Field(default_factory=list)
    answer: AnswerBlock
    explanation: ExplanationBlock


class ExerciseBlock(Record):
    kind: Literal["exercise"] = "exercise"
    slot: Literal["drill", "exam"]
    number: int
    section_title: str
    topic: str
    points: int
    level: int
    question_type: str
    answer_space_mm: int
    answer_style: Literal["blank_math", "lined_essay", "inline_short", "choice_inline"]
    answer_lines: int
    problem_id: str
    op: str
    prompt: str
    options: list[str] = Field(default_factory=list)
    figures: list[FigureBlock] = Field(default_factory=list)
    has_stem: bool
    has_proof: bool
    answer: AnswerBlock
    explanation: ExplanationBlock
    citations: list[CitationBlock] = Field(default_factory=list)
    trap: str


ContentBlock = Annotated[
    Union[
        ParagraphBlock,
        DefinitionBlock,
        TheoremBlock,
        FormulaBlock,
        TableBlock,
        FigureBlock,
        CodeBlock,
        ExperimentPubBlock,
        CaseStudyPubBlock,
        PatternPubBlock,
        ErrorClinicPubBlock,
        ExampleBlock,
        ExerciseBlock,
        CitationBlock,
        AnswerBlock,
        ExplanationBlock,
    ],
    Field(discriminator="kind"),
]


class Section(Record):
    number: str
    title: str
    topic: str
    mastery: str
    minutes: int
    method: str
    trap: str
    authored_summary: str | None = None
    key_points: list[str] = Field(default_factory=list)
    pitfalls: list[str] = Field(default_factory=list)
    rule_summary: str
    intuition_summary: str
    blocks: list[ContentBlock]
    citations: list[CitationBlock] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class Chapter(Record):
    number: int
    title: str
    sections: list[Section]


class ExamSection(Record):
    index: int
    title: str
    question_count: int
    total_points: int
    questions: list[ExerciseBlock]


class PlanTopicSummary(Record):
    topic: str
    mastery: str
    minutes: int
    priority: int
    method: str
    root_cause_prereqs: list[str] = Field(default_factory=list)
    recommended_level: int | None = None


class ScheduleDay(Record):
    day: int
    tasks: list[dict]


class SourceRecord(Record):
    name: str
    sha256: str


class PublicationMeta(Record):
    schema_version: str = SCHEMA_VERSION
    discipline: str = "general"
    course: Text
    title: Text
    subtitle: str | None = None
    semester: str | None = None
    school_label: Text
    duration: int
    total_points: int
    exam_format: str
    exam_seal: bool = False
    days: int
    budget_minutes: int
    mock_minutes: int
    debrief_minutes: int
    teaching_style: str = "直观启发型"
    teaching_guidance: str | None = None
    goal: int | None = None
    goal_band: str | None = None
    difficulty: str | None = None
    student_major: str | None = None
    student_school: str | None = None
    student_level: str | None = None
    verified_count: int = 0
    key_checked_count: int = 0
    manual_count: int = 0
    instructions: list[str]
    attribution: str
    references: list[str]


class PublicationDocument(Record):
    meta: PublicationMeta
    plan_topics: list[PlanTopicSummary]
    schedule: list[ScheduleDay]
    chapters: list[Chapter]
    exam_sections: list[ExamSection]
    drills: list[ExerciseBlock]
    citations: list[CitationBlock]
    sources: list[SourceRecord]

    def canonical_json(self) -> str:
        return json.dumps(
            self.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )

    def fingerprint(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()


def compile_publication(
    content: ContentInput,
    report: dict,
    figure_map: dict[tuple[int, int], str] | None = None,
    asset_files: dict[str, str] | None = None,
) -> PublicationDocument:
    """Deterministically compile Draft or CoursePack + audit report into PublicationDocument."""
    is_legacy = isinstance(content, Draft)
    pack: CoursePack = ensure_course_pack(content)
    figure_map = figure_map or {}
    asset_files = asset_files or {}

    units = {u["id"]: u for u in report["ledger"]["units"]}
    assets_meta = {a["id"]: a for a in report["ledger"].get("assets", [])}
    plan_course = report["course"]
    plan_by_topic = {t["topic"]: t for t in plan_course["topics"]}

    cite_registry: dict[tuple[str, str], CitationBlock] = {}
    all_citations: list[CitationBlock] = []

    def register_cite(
        unit_id: str,
        quote: str | None,
        visual_note: str | None,
        asset_id: str | None = None,
    ) -> CitationBlock:
        q_text = _norm_text(quote) if quote else f"图像资产 {asset_id or unit_id}"
        key = (unit_id, q_text)
        if key in cite_registry:
            return cite_registry[key]
        u = units[unit_id]
        block = CitationBlock(
            index=len(all_citations) + 1,
            unit=unit_id,
            file=u["file"],
            location=u["location"],
            quote=q_text,
            visual_note=_norm_text(visual_note) if visual_note else None,
        )
        cite_registry[key] = block
        all_citations.append(block)
        return block

    generic_alt_re = re.compile(
        r"^(?:Picture|Image|Graphic|Shape)\s*\d+$", re.IGNORECASE
    )
    asset_captions: dict[str, str] = {}
    for tm in pack.topics:
        for blk in tm.blocks:
            if blk.kind == "figure" and blk.caption:
                asset_captions[blk.asset_id] = _norm_text(blk.caption)

    def build_figure_for_asset(
        asset_id: str,
        num_label: str,
        caption: str | None = None,
        note: str | None = None,
    ) -> FigureBlock | None:
        fname = asset_files.get(asset_id)
        if not fname:
            return None
        meta = assets_meta.get(asset_id, {})
        loc = (
            f"{meta.get('source_file', '')} / {meta.get('source_location', '')}".strip(
                " /"
            )
        )
        raw_hint = str(meta.get("alt_hint") or "").strip()
        clean_hint = "" if generic_alt_re.match(raw_hint) else raw_hint
        cap = (
            _norm_text(caption)
            if caption
            else asset_captions.get(asset_id)
            or clean_hint
            or f"课程原图（{meta.get('source_file', '')}，{meta.get('source_location', '')}）"
        )
        return FigureBlock(
            number=num_label,
            asset_id=asset_id,
            file=fname,
            caption=cap,
            location=loc,
            alt=cap,
            note=_norm_text(note) if note else None,
        )

    def generated_figure(diagram, number):
        return FigureBlock(
            number=number,
            file=diagram["file"],
            caption=diagram["caption"],
            location="RDKit" if diagram.get("origin") == "rdkit" else "Schemdraw",
            alt=diagram["caption"],
            note=diagram.get("note"),
        )

    def vector_figure(scene, number, note=None):
        return FigureBlock(
            number=number,
            file="",
            caption=_norm_text(scene["caption"]),
            location="TypstVector",
            alt=_norm_text(scene["alt"]),
            note=_norm_text(note) if note else None,
            scene=scene,
        )

    # Group topics into chapters preserving order
    chapter_order: list[str] = []
    chapter_topics: dict[str, list[tuple[int, TopicModule]]] = {}
    default_chapter = _norm_text(pack.title)
    for idx, tm in enumerate(pack.topics):
        ch_title = _norm_text(tm.chapter) if tm.chapter else default_chapter
        if ch_title not in chapter_topics:
            chapter_order.append(ch_title)
            chapter_topics[ch_title] = []
        chapter_topics[ch_title].append((idx, tm))

    chapters: list[Chapter] = []
    topic_cites_map: dict[str, list[CitationBlock]] = {}
    topic_trap_map: dict[str, str] = {}

    for ch_num, ch_title in enumerate(chapter_order, 1):
        sections: list[Section] = []
        def_seq = thm_seq = ex_seq = fig_seq = tbl_seq = eq_seq = code_seq = exp_seq = (
            case_seq
        ) = pat_seq = err_seq = 0

        for sec_idx, (t_idx, tm) in enumerate(chapter_topics[ch_title], 1):
            sec_num = f"{ch_num}.{sec_idx}"
            prow = plan_by_topic[tm.topic]
            blocks: list[ContentBlock] = []
            sec_cites: list[CitationBlock] = []
            crop_figs: list[FigureBlock] = []

            for ref_idx, ref in enumerate(tm.refs):
                cb = register_cite(ref.unit, ref.quote, ref.visual_note, ref.asset_id)
                sec_cites.append(cb)
                fig_file = figure_map.get((t_idx, ref_idx))
                if fig_file:
                    fig_seq += 1
                    u = units[ref.unit]
                    caption = (
                        _norm_text(ref.caption)
                        if ref.caption
                        else f"{tm.topic}原文摘录（{u['file']}，{u['location']}）"
                    )
                    crop_figs.append(
                        FigureBlock(
                            number=f"{ch_num}.{fig_seq}",
                            file=fig_file,
                            caption=caption,
                            location=f"{u['file']} / {u['location']}",
                            alt=_norm_text(ref.quote or caption),
                            note=_norm_text(ref.visual_note)
                            if ref.visual_note
                            else None,
                        )
                    )
            for ref in reviewed_refs(tm):
                fig_seq += 1
                fb = build_figure_for_asset(ref.asset_id, f"{ch_num}.{fig_seq}", ref.caption, ref.visual_note)
                if fb is None:
                    raise ValueError(f"缺少已选原图 {ref.asset_id}")
                crop_figs.append(fb)
            automatic = report.get("lecture_circuits", {}).get(f"{t_idx}:auto")
            if automatic:
                fig_seq += 1
                crop_figs.append(generated_figure(automatic, f"{ch_num}.{fig_seq}"))
            elif seq := supplemental_scene(tm):
                fig_seq += 1
                crop_figs.append(vector_figure(seq, f"{ch_num}.{fig_seq}"))
            topic_cites_map[tm.topic] = sec_cites

            # Track cram summary helpers from flexible blocks
            rule_summary_parts: list[str] = list(tm.key_points)
            intuition_summary = _norm_text(tm.summary) if tm.summary else ""
            pitfalls: list[str] = list(tm.pitfalls)

            if tm.scaffold and prow["mastery"] == "薄弱":
                blocks.append(ParagraphBlock(text=_norm_text(tm.scaffold)))
            inserted_crops = False
            local_ex_idx = 0
            for bi, blk in enumerate(tm.blocks):
                if blk.kind == "paragraph":
                    txt = _norm_text(blk.text)
                    if not intuition_summary:
                        intuition_summary = txt
                    blocks.append(ParagraphBlock(text=txt))
                elif blk.kind == "concept":
                    if blk.role == "definition":
                        def_seq += 1
                        blocks.append(
                            DefinitionBlock(
                                number=f"{ch_num}.{def_seq}",
                                title=_norm_text(blk.title),
                                body=_norm_text(blk.body),
                            )
                        )
                        if not rule_summary_parts:
                            rule_summary_parts.append(
                                _norm_text(f"{blk.title}：{blk.body}")
                            )
                    else:
                        thm_seq += 1
                        blocks.append(
                            TheoremBlock(
                                variant=blk.role,
                                number=f"{ch_num}.{thm_seq}",
                                title=_norm_text(blk.title),
                                body=_norm_text(blk.body),
                            )
                        )
                        if (
                            blk.role in ("theorem", "rule", "principle", "summary")
                            and not rule_summary_parts
                        ):
                            rule_summary_parts.append(_norm_text(blk.body))
                        if blk.role == "pitfall":
                            pitfalls.append(_norm_text(blk.body))
                elif blk.kind == "formula":
                    eq_seq += 1
                    eq_label = f"eq-{ch_num}-{eq_seq}"
                    norm_expr = _norm_text(blk.expression)
                    converted = to_typst_math(
                        norm_expr, allow_atom=True, display_style=True
                    )
                    fallback_id = blk.asset_id
                    if converted is None and not fallback_id and blk.source_unit:
                        source_unit = units.get(blk.source_unit)
                        if source_unit is not None:
                            fallback_id = source_unit.asset_id if hasattr(source_unit, "asset_id") else source_unit.get("asset_id")
                    fallback_file = ""
                    if converted is None and fallback_id:
                        fallback_file = asset_files.get(fallback_id, "")
                    blocks.append(
                        FormulaBlock(
                            number=f"{ch_num}.{eq_seq}",
                            expr_id=eq_label if converted else None,
                            display_text=norm_expr,
                            label=eq_label,
                            caption=_norm_text(blk.title) if blk.title else None,
                            explanation=_norm_text(blk.explanation)
                            if blk.explanation
                            else None,
                            asset_id=fallback_id if fallback_file else None,
                            file=fallback_file,
                        )
                    )
                    if not rule_summary_parts:
                        rule_summary_parts.append(norm_expr)
                elif blk.kind == "table":
                    tbl_seq += 1
                    blocks.append(
                        TableBlock(
                            number=f"{ch_num}.{tbl_seq}",
                            caption=_norm_text(blk.caption),
                            headers=[_norm_text(h) for h in blk.headers],
                            rows=[[_norm_text(c) for c in row] for row in blk.rows],
                        )
                    )
                    if blk.plot:
                        from .engineering import table_scene
                        fig_seq += 1
                        blocks.append(vector_figure(table_scene(blk), f"{ch_num}.{fig_seq}"))
                elif blk.kind == "comparison":
                    tbl_seq += 1
                    blocks.append(
                        TableBlock(
                            number=f"{ch_num}.{tbl_seq}",
                            caption=_norm_text(blk.title),
                            headers=[_norm_text(h) for h in blk.headers],
                            rows=[[_norm_text(c) for c in row] for row in blk.rows],
                        )
                    )
                    if blk.headers:
                        rule_summary_parts.append(
                            f"{blk.title}（{' / '.join(blk.headers[:4])}）"
                        )
                elif blk.kind == "figure":
                    fig_seq += 1
                    fb = build_figure_for_asset(
                        blk.asset_id, f"{ch_num}.{fig_seq}", blk.caption, blk.note
                    )
                    if fb:
                        blocks.append(fb)
                elif blk.kind in ("circuit", "analog"):
                    fig_seq += 1
                    diagram = report["lecture_circuits"][f"{t_idx}:{bi}"]
                    blocks.append(generated_figure(diagram, f"{ch_num}.{fig_seq}"))
                elif blk.kind == "diagram":
                    fig_seq += 1
                    scene = compile_diagram(blk.spec.model_dump())
                    blocks.append(vector_figure(scene, f"{ch_num}.{fig_seq}", blk.note))
                    if blk.spec.kind == "timeline" and blk.spec.events:
                        rule_summary_parts.append(
                            " → ".join(f"{e.date} {e.title}" for e in blk.spec.events)
                        )
                    elif (
                        blk.spec.kind == "matrix_2x2"
                        and blk.spec.quadrants
                        and not rule_summary_parts
                    ):
                        rule_summary_parts.append(
                            " / ".join(q.title for q in blk.spec.quadrants)
                        )
                    elif not rule_summary_parts and scene.get("caption"):
                        rule_summary_parts.append(_norm_text(str(scene["caption"])))
                elif blk.kind == "code":
                    code_seq += 1
                    blocks.append(
                        CodeBlock(
                            number=f"{ch_num}.{code_seq}",
                            language=blk.language,
                            title=_norm_text(blk.title),
                            source=blk.source.rstrip("\n"),
                            explanation=_norm_text(blk.explanation)
                            if blk.explanation
                            else None,
                        )
                    )
                elif blk.kind == "experiment":
                    exp_seq += 1
                    blocks.append(
                        ExperimentPubBlock(
                            number=f"{ch_num}.{exp_seq}",
                            title=_norm_text(blk.title),
                            objective=_norm_text(blk.objective),
                            setup=_norm_text(blk.setup) if blk.setup else None,
                            procedure=[_norm_text(s) for s in blk.procedure],
                            observation=_norm_text(blk.observation)
                            if blk.observation
                            else None,
                            conclusion=_norm_text(blk.conclusion),
                        )
                    )
                elif blk.kind == "case_study":
                    case_seq += 1
                    blocks.append(
                        CaseStudyPubBlock(
                            number=f"{ch_num}.{case_seq}",
                            title=_norm_text(blk.title),
                            context=_norm_text(blk.context),
                            analysis=_norm_text(blk.analysis),
                            takeaway=_norm_text(blk.takeaway),
                        )
                    )
                    rule_summary_parts.append(f"{blk.title}：{blk.takeaway}")
                elif blk.kind == "pattern":
                    pat_seq += 1
                    blocks.append(
                        PatternPubBlock(
                            number=f"{ch_num}.{pat_seq}",
                            title=_norm_text(blk.title),
                            cue=_norm_text(blk.cue),
                            steps=[_norm_text(s) for s in blk.steps],
                            guard=_norm_text(blk.guard) if blk.guard else None,
                        )
                    )
                elif blk.kind == "error_clinic":
                    err_seq += 1
                    blocks.append(
                        ErrorClinicPubBlock(
                            number=f"{ch_num}.{err_seq}",
                            title=_norm_text(blk.title),
                            wrong=_norm_text(blk.wrong),
                            why=_norm_text(blk.why),
                            right=_norm_text(blk.right),
                        )
                    )
                    pitfalls.append(_norm_text(f"{blk.title}：{blk.why}"))
                elif blk.kind == "example":
                    ex_seq += 1
                    ex_key = (
                        f"{t_idx}-example"
                        if (is_legacy or local_ex_idx == 0)
                        else f"{t_idx}-example-{local_ex_idx + 1}"
                    )
                    local_ex_idx += 1
                    ex_chk = report["checked"].get(ex_key, {})
                    vspec = blk.verification.model_dump() if blk.verification else None
                    ex_qtype = resolve_question_type(
                        blk.question_type, vspec, blk.prompt, len(blk.steps)
                    )
                    eq_num = None
                    if ex_chk.get("proof"):
                        eq_seq += 1
                        eq_num = f"{ch_num}.{eq_seq}"
                    ex_figs: list[FigureBlock] = []
                    if ex_chk.get("diagram"):
                        fig_seq += 1
                        ex_figs.append(
                            generated_figure(ex_chk["diagram"], f"{ch_num}.{fig_seq}")
                        )
                    if ex_chk.get("vector_diagram"):
                        fig_seq += 1
                        ex_figs.append(
                            vector_figure(ex_chk["vector_diagram"], f"{ch_num}.{fig_seq}")
                        )
                    for aid in blk.asset_ids:
                        fig_seq += 1
                        fb = build_figure_for_asset(aid, f"{ch_num}.{fig_seq}")
                        if fb:
                            ex_figs.append(fb)
                    op_val = (
                        vspec.get("op", "open")
                        if vspec and vspec.get("verifier") == "sympy_calculus"
                        else "open"
                    )
                    blocks.append(
                        ExampleBlock(
                            number=f"{ch_num}.{ex_seq}",
                            title=_norm_text(blk.title) if blk.title else None,
                            eq_number=eq_num,
                            level=blk.level,
                            question_type=ex_qtype,
                            problem_id=ex_key,
                            op=op_val,
                            prompt=_norm_text(ex_chk.get("bound_prompt", blk.prompt)),
                            has_stem=bool(ex_chk.get("stem")),
                            has_proof=bool(ex_chk.get("proof")),
                            figures=ex_figs,
                            answer=AnswerBlock(
                                value=blk.answer,
                                is_open=ex_chk.get("status") == "manual",
                                verifier=ex_chk.get("verifier", "manual_rubric"),
                                verification_status=ex_chk.get("status", "manual")
                                if ex_chk.get("status")
                                in ("verified", "key_checked", "manual")
                                else "manual",
                                rubric=parse_rubric_steps(blk.steps),
                            ),
                            explanation=ExplanationBlock(
                                problem_id=ex_key,
                                has_proof=bool(ex_chk.get("proof")),
                                steps=[_norm_text(s) for s in blk.steps],
                                trap=pitfalls[0] if pitfalls else None,
                            ),
                        )
                    )

                if crop_figs and not inserted_crops and blk.kind in ("paragraph", "concept"):
                    blocks.extend(crop_figs)
                    inserted_crops = True

            if tm.extension and prow["practice_level"] >= 3:
                blocks.append(ParagraphBlock(text=_norm_text(tm.extension)))
            if crop_figs and not inserted_crops:
                blocks = crop_figs + blocks

            trap_str = _norm_text(pitfalls[0]) if pitfalls else ""
            topic_trap_map[tm.topic] = trap_str
            rule_str = (
                _norm_text(
                    "；".join(p.strip().rstrip("。；;") for p in rule_summary_parts[:2])
                )
                if rule_summary_parts
                else (intuition_summary or tm.topic)
            )
            sections.append(
                Section(
                    number=sec_num,
                    title=tm.topic,
                    topic=tm.topic,
                    mastery=prow["mastery"],
                    minutes=prow["minutes"],
                    method=prow["method"],
                    trap=trap_str,
                    authored_summary=tm.summary,
                    key_points=tm.key_points,
                    pitfalls=tm.pitfalls,
                    rule_summary=rule_str,
                    intuition_summary=intuition_summary or rule_str,
                    blocks=blocks,
                    citations=sec_cites,
                    notes=[_norm_text(n) for n in tm.notes],
                )
            )
        chapters.append(Chapter(number=ch_num, title=ch_title, sections=sections))

    def compile_assessment(
        item: AssessmentItem, idx: int, slot: Literal["drill", "exam"]
    ) -> ExerciseBlock:
        key = item.id or f"{idx}-{slot}"
        chk = report["checked"].get(key, {})
        vspec = item.verification.model_dump() if item.verification else None
        qtype = resolve_question_type(
            item.question_type,
            vspec,
            item.prompt,
            len(item.steps),
            len(item.options),
        )
        op_val = (
            vspec.get("op", "open")
            if vspec and vspec.get("verifier") == "sympy_calculus"
            else "open"
        )
        figs: list[FigureBlock] = []
        if chk.get("diagram"):
            figs.append(generated_figure(chk["diagram"], f"{idx + 1}.1"))
        if chk.get("vector_diagram"):
            figs.append(vector_figure(chk["vector_diagram"], f"{idx + 1}.{len(figs) + 1}"))
        for aid in item.asset_ids:
            # A lecture caption or Office alt text can contain the solution.
            fb = build_figure_for_asset(aid, f"{idx + 1}.{len(figs) + 1}", "题图")
            if fb:
                figs.append(fb)
        space, style, lines = compute_answer_layout(
            qtype,
            op_val,
            item.points if slot == "exam" else 12,
            item.level,
            len(item.steps),
            has_figure=bool(figs),
        )
        if slot == "drill" and style == "blank_math":
            space = max(22, min(44, round(space * 0.58)))
        cites: list[CitationBlock] = []
        for ref in item.refs:
            cites.append(
                register_cite(ref.unit, ref.quote, ref.visual_note, ref.asset_id)
            )
        if not cites:
            cites = topic_cites_map.get(item.topic, [])
        trap_val = (
            _norm_text(item.trap) if item.trap else topic_trap_map.get(item.topic, "")
        )
        return ExerciseBlock(
            slot=slot,
            number=idx + 1,
            section_title=_clean_section_title(item.section),
            topic=item.topic,
            points=item.points,
            level=item.level,
            question_type=qtype,
            answer_space_mm=space,
            answer_style=style,
            answer_lines=lines
            if slot == "exam"
            else (max(2, min(4, lines)) if lines else 0),
            problem_id=key,
            op=op_val,
            prompt=_norm_text(chk.get("bound_prompt", item.prompt)),
            options=[_clean_option_text(o) for o in item.options],
            figures=figs,
            has_stem=bool(chk.get("stem")),
            has_proof=bool(chk.get("proof")),
            answer=AnswerBlock(
                value=item.answer,
                is_open=chk.get("status") == "manual",
                verifier=chk.get("verifier", "manual_rubric"),
                verification_status=chk.get("status", "manual")
                if chk.get("status") in ("verified", "key_checked", "manual")
                else "manual",
                rubric=parse_rubric_steps(item.steps),
                rubric_note=_norm_text(item.rubric_note) if item.rubric_note else None,
            ),
            explanation=ExplanationBlock(
                problem_id=key,
                has_proof=bool(chk.get("proof")),
                steps=[_norm_text(s) for s in item.steps],
                trap=trap_val,
            ),
            citations=cites,
            trap=trap_val,
        )

    drills = [compile_assessment(d, i, "drill") for i, d in enumerate(pack.drills)]
    # Retain source IDs for feedback. Only the printed order changes.
    positions = {key: i for i, key in enumerate(report.get("practice_order", []))}
    drills.sort(key=lambda q: positions.get(q.problem_id, len(positions)))
    for number, drill in enumerate(drills, 1):
        drill.number = number
        for fi, fig in enumerate(drill.figures, 1):
            fig.number = f"{number}.{fi}"
    exam_blocks = [compile_assessment(e, i, "exam") for i, e in enumerate(pack.exam)]

    exam_sections: list[ExamSection] = []
    for q in exam_blocks:
        if not exam_sections or exam_sections[-1].title != q.section_title:
            exam_sections.append(
                ExamSection(
                    index=len(exam_sections) + 1,
                    title=q.section_title,
                    question_count=1,
                    total_points=q.points,
                    questions=[q],
                )
            )
        else:
            sec = exam_sections[-1]
            sec.questions.append(q)
            sec.question_count += 1
            sec.total_points += q.points

    exam_format = plan_course.get("constraints", {}).get("exam") or "闭卷"
    default_instructions = {
        "开卷": ["本场为开卷模拟考试。可查阅课程资料，引用时请注明出处。"],
        "考查": ["请结合课程材料说明判断依据。"],
        "闭卷": ["请独立作答，计算与推导题须写出关键步骤。"],
    }[exam_format]
    instructions = (
        [_norm_text(x) for x in pack.instructions]
        if pack.instructions
        else default_instructions
    )

    sources = [
        SourceRecord(name=f["name"], sha256=f["sha256"])
        for f in report["ledger"]["files"]
        if not f.get("duplicate_of")
    ]
    constraints = plan_course.get("constraints", {})
    teaching = report.get("teaching", {})
    sctx = report.get("student_context", {})
    exam_verified = sum(
        1 for q in exam_blocks if q.answer.verification_status == "verified"
    )
    exam_key_checked = sum(
        1 for q in exam_blocks if q.answer.verification_status == "key_checked"
    )
    exam_manual = sum(
        1 for q in exam_blocks if q.answer.verification_status == "manual"
    )
    meta = PublicationMeta(
        discipline=pack.discipline,
        course=_norm_text(pack.course),
        title=_norm_text(pack.title),
        subtitle=_norm_text(pack.subtitle) if pack.subtitle else None,
        semester=_norm_text(pack.semester) if pack.semester else sctx.get("term"),
        school_label=_norm_text(pack.school_label),
        duration=pack.duration,
        total_points=sum(q.points for q in exam_blocks),
        exam_format=exam_format,
        exam_seal=pack.exam_seal,
        days=plan_course["days"],
        budget_minutes=plan_course["minutes"],
        mock_minutes=plan_course.get("mock_minutes", 0),
        debrief_minutes=plan_course.get("debrief_minutes", 0),
        teaching_style=teaching.get("style", "直观启发型"),
        teaching_guidance=teaching.get("guidance"),
        goal=constraints.get("goal"),
        goal_band=constraints.get("goal_band"),
        difficulty=constraints.get("difficulty"),
        student_major=sctx.get("major"),
        student_school=sctx.get("school"),
        student_level=constraints.get("level") or sctx.get("level"),
        verified_count=exam_verified,
        key_checked_count=exam_key_checked,
        manual_count=exam_manual,
        instructions=instructions,
        attribution=_norm_text(pack.attribution),
        references=[_norm_text(r) for r in pack.references],
    )

    return PublicationDocument(
        meta=meta,
        plan_topics=[
            PlanTopicSummary(
                topic=t["topic"],
                mastery=t["mastery"],
                minutes=t["minutes"],
                priority=t["priority"],
                method=t["method"],
                root_cause_prereqs=list(t.get("root_cause_prereqs") or []),
                recommended_level=t.get("optimal_diagnostic_level"),
            )
            for t in plan_course["topics"]
            if t["priority"] > 0
        ],
        schedule=[
            ScheduleDay(day=d["day"], tasks=d["tasks"]) for d in report["schedule"]
        ],
        chapters=chapters,
        exam_sections=exam_sections,
        drills=drills,
        citations=all_citations,
        sources=sources,
    )
