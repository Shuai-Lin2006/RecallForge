"""Universal discipline-agnostic semantic content contracts (G1.2 v2.0) + G1/G1.1 Draft migration.

Models emit pure semantic teaching content — never HTML, CSS, or styling directives.
Supports BOTH:
- CoursePack (v2.0): flexible, discipline-agnostic topics, multimodal assets, varied
  teaching blocks (prose, concepts, formulas, tables, figures, code, experiments,
  case studies, comparisons, worked examples), independent drills & exam questions,
  and pluggable deterministic verifiers.
- Draft (v1.x): legacy G1/G1.1 schema transparently migrated to CoursePack with zero loss.
"""

from __future__ import annotations

import json
import re
from typing import Annotated, Any, Literal, Union
from pydantic import Field, field_validator, model_validator
from .profile_model import Objective, Record, Text

# Long-form teaching text shares the course file budget. Keep fixed limits on
# evidence, table cells, formulas and other structured fields.
Prose = Annotated[str, Field(min_length=1, pattern=r"^[^\x00-\x1f]+$")]
Body = Annotated[str, Field(min_length=1, max_length=3200, pattern=r"^[^\x00-\x1f]+$")]

QuestionType = Literal[
    "auto",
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
]

Discipline = Literal[
    "general",
    "mathematics",
    "computer_science",
    "physics",
    "engineering",
    "chemistry",
    "biology",
    "medicine",
    "economics",
    "law",
    "humanities",
]

ConceptRole = Literal[
    "definition",
    "theorem",
    "rule",
    "corollary",
    "principle",
    "remark",
    "pitfall",
    "summary",
]

VerifierKind = Literal[
    "sympy_calculus",
    "sympy_algebra",
    "sympy_linalg",
    "numeric_unit",
    "stats_prob",
    "scipy_stats",
    "logic_smt",
    "code_test",
    "chemistry_stoich",
    "organic_chem",
    "finance_accounting",
    "objective_key",
    "boolean_bitwise",
    "manual_rubric",
]

AnswerText = Annotated[
    str, Field(min_length=1, pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f]+$")
]

_PRESENTATION_RE = re.compile(
    r"(?:<\s*(?:/\s*)?(?:html|head|body|div|span|style|script|table|tr|td|p|h[1-6]|br|hr|img|font|center)\b"
    r"|\bstyle\s*=\s*['\"]"
    r"|\b(?:font-size|font-family|background-color|margin-top|padding-left|border-radius)\s*:)",
    re.IGNORECASE,
)


def _reject_presentation(value: str | None) -> str | None:
    if value is not None and _PRESENTATION_RE.search(value):
        raise ValueError("禁止在语义内容中输出 HTML/CSS 或排版样式指令")
    return value


# =============================================================================
# Legacy G1 / G1.1 Schema (Draft v1.x) — Preserved 100% for backward compatibility
# =============================================================================


class SemanticTable(Record):
    caption: Text
    headers: list[Text] = Field(min_length=2, max_length=8)
    rows: list[list[Body]] = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def validate_table(self):
        _reject_presentation(self.caption)
        cols = len(self.headers)
        for h in self.headers:
            _reject_presentation(h)
        for r in self.rows:
            if len(r) != cols:
                raise ValueError("表格列数与表头不一致")
            for cell in r:
                _reject_presentation(cell)
        return self


class Cite(Record):
    unit: Text
    quote: Body
    crop: list[float] | None = Field(default=None, min_length=4, max_length=4)
    visual_note: Body | None = None
    caption: Text | None = None

    @field_validator("quote", "visual_note", "caption")
    @classmethod
    def clean_prose(cls, v):
        return _reject_presentation(v)


class Problem(Record):
    op: Literal["derivative", "implicit", "value", "open"]
    expr: Text
    at: int = Field(default=0, ge=-99, le=99)
    y: int | None = Field(default=None, ge=-99, le=99)
    formula: Text | None = None
    answer: Text
    steps: list[Body] = Field(min_length=2, max_length=12)
    level: int = Field(ge=1, le=3)
    question_type: QuestionType = "auto"

    @field_validator("expr", "answer")
    @classmethod
    def clean_text(cls, v):
        return _reject_presentation(v)

    @field_validator("steps")
    @classmethod
    def clean_steps(cls, v):
        for s in v:
            _reject_presentation(s)
        return v

    @model_validator(mode="after")
    def consistent(self):
        if (self.op == "implicit") != (self.y is not None):
            raise ValueError("隐式题须给出 y，其他题省略")
        if self.op in ("derivative", "implicit") and not self.formula:
            raise ValueError("请给出导函数")
        if self.op in ("open", "value") and self.formula:
            raise ValueError("此题型无导函数")
        return self


class Lesson(Record):
    topic: Text
    chapter: Text | None = None
    refs: list[Cite] = Field(min_length=1, max_length=5)
    definition: Body
    rule: Body
    intuition: Body
    trap: Body
    corollaries: list[Body] = Field(default_factory=list, max_length=4)
    paragraphs: list[Body] = Field(default_factory=list, max_length=8)
    notes: list[Body] = Field(default_factory=list, max_length=4)
    tables: list[SemanticTable] = Field(default_factory=list, max_length=4)
    example: Problem
    drill: Problem
    exam: Problem
    points: int = Field(ge=1, le=100)
    section: Text
    question_type: QuestionType = "auto"
    rubric_note: Body | None = None

    @field_validator(
        "topic",
        "chapter",
        "definition",
        "rule",
        "intuition",
        "trap",
        "section",
        "rubric_note",
    )
    @classmethod
    def clean_fields(cls, v):
        return _reject_presentation(v)

    @field_validator("corollaries", "paragraphs", "notes")
    @classmethod
    def clean_lists(cls, v):
        for item in v:
            _reject_presentation(item)
        return v


class Draft(Record):
    course: Text
    title: Text
    subtitle: Text | None = None
    semester: Text | None = None
    duration: int = Field(ge=1, le=240)
    school_label: Text = "自主模拟"
    exam_seal: bool = False
    instructions: list[Body] = Field(default_factory=list, max_length=6)
    references: list[Body] = Field(default_factory=list, max_length=20)
    attribution: Body
    lessons: list[Lesson] = Field(min_length=1, max_length=40)

    @field_validator(
        "course", "title", "subtitle", "semester", "school_label", "attribution"
    )
    @classmethod
    def clean_meta(cls, v):
        return _reject_presentation(v)

    @field_validator("instructions", "references")
    @classmethod
    def clean_meta_lists(cls, v):
        for item in v:
            _reject_presentation(item)
        return v


# =============================================================================
# Universal G1.2 Schema (CoursePack v2.0) — Discipline-Agnostic & Multimodal
# =============================================================================


class EvidenceRef(Record):
    unit: Text
    quote: Body | None = None
    asset_id: Text | None = None
    crop: list[float] | None = Field(default=None, min_length=4, max_length=4)
    visual_note: Body | None = None
    caption: Text | None = None

    @field_validator("quote", "visual_note", "caption")
    @classmethod
    def clean_fields(cls, v):
        return _reject_presentation(v)

    @model_validator(mode="after")
    def has_anchor(self):
        if not self.quote and not self.asset_id:
            raise ValueError("证据引用至少需要提供 quote 或 asset_id")
        return self


class JournalEntry(Record):
    side: Literal["debit", "credit"]
    account: Text
    amount: float | int | Text


class CodeTestCase(Record):
    args: list[Any] = Field(default_factory=list, max_length=10)
    expected: Any


class DiagramPoint(Record):
    x: float | int
    y: float | int
    label: Text | None = None


class DiagramNode(Record):
    id: Text
    label: Text | None = None
    highlight: bool = False


class DiagramEdge(Record):
    src: Text
    dst: Text
    label: Text | None = None
    directed: bool = True


class DiagramVector(Record):
    origin: list[float | int] = Field(min_length=2, max_length=2)
    tip: list[float | int] = Field(min_length=2, max_length=2)
    label: Text | None = None
    style: Literal["primary", "accent"] = "primary"


class DiagramSegment(Record):
    p1: list[float | int] = Field(min_length=2, max_length=2)
    p2: list[float | int] = Field(min_length=2, max_length=2)
    label: Text | None = None
    dashed: bool = False


class DiagramCircle(Record):
    center: list[float | int] = Field(min_length=2, max_length=2)
    r: float | int = Field(gt=0)
    label: Text | None = None
    dashed: bool = False


class TimelineEvent(Record):
    date: Annotated[Text, Field(max_length=18)]
    title: Annotated[Text, Field(max_length=24)]
    detail: Annotated[Text, Field(max_length=36)] | None = None


class FlowchartStep(Record):
    id: Text
    label: Text
    shape: Literal["rect", "diamond", "pill"] = "rect"
    highlight: bool = False


class MatrixQuadrant(Record):
    title: Text
    items: list[Text] = Field(min_length=1, max_length=5)


class EconCurve(Record):
    label: Text
    expr: Text
    style: Literal["primary", "accent", "dashed"] = "primary"


class ForceArrow(Record):
    label: Text | None = None
    angle_deg: float | int
    length: float | int = 1.0
    style: Literal["primary", "accent", "dashed"] = "primary"


class NetlistComponent(Record):
    kind: Literal["V", "I", "R"]
    name: Text
    n1: Text
    n2: Text
    value: float | int | Text


class NetlistQuery(Record):
    kind: Literal["node_voltage", "branch_current", "power"] = "node_voltage"
    target: Text


class CircuitNetlist(Record):
    components: list[NetlistComponent] = Field(min_length=2, max_length=24)
    query: NetlistQuery
    caption: Text | None = None


class DiagramSpec(Record):
    kind: Literal[
        "function_plot",
        "tree_graph",
        "distribution",
        "geometry_vectors",
        "timeline",
        "flowchart",
        "matrix_2x2",
        "econ_curves",
        "fbd_forces",
    ]
    caption: Text | None = None
    # function_plot fields
    expr: Text | None = None
    secondary_expr: Text | None = None
    x_min: float | int = -4.0
    x_max: float | int = 4.0
    y_min: float | int | None = None
    y_max: float | int | None = None
    x_label: Text | None = None
    y_label: Text | None = None
    tangent_at: float | int | None = None
    shade_interval: list[float | int] | None = Field(default=None, min_length=2, max_length=2)
    points: list[DiagramPoint] = Field(default_factory=list, max_length=16)
    # tree_graph fields
    layout: Literal["tree", "dag", "circle", "linear"] = "tree"
    nodes: list[DiagramNode] = Field(default_factory=list, max_length=24)
    edges: list[DiagramEdge] = Field(default_factory=list, max_length=48)
    # distribution fields
    dist: Literal["normal", "bar"] = "normal"
    mu: float | int = 0.0
    sigma: float | int = 1.0
    shade: list[float | int] | None = Field(default=None, min_length=2, max_length=2)
    categories: list[Text] = Field(default_factory=list, max_length=16)
    values: list[float | int] = Field(default_factory=list, max_length=16)
    # geometry_vectors fields
    vectors: list[DiagramVector] = Field(default_factory=list, max_length=16)
    segments: list[DiagramSegment] = Field(default_factory=list, max_length=24)
    polygons: list[list[list[float | int]]] = Field(default_factory=list, max_length=8)
    circles: list[DiagramCircle] = Field(default_factory=list, max_length=8)
    show_axes: bool = False
    # timeline fields
    events: list[TimelineEvent] = Field(default_factory=list, max_length=8)
    # flowchart fields
    steps: list[FlowchartStep] = Field(default_factory=list, max_length=14)
    direction: Literal["LR", "TB"] = "LR"
    # matrix_2x2 fields
    x_axis: Text | None = None
    y_axis: Text | None = None
    quadrants: list[MatrixQuadrant] = Field(default_factory=list, max_length=4)
    # econ_curves fields
    curves: list[EconCurve] = Field(default_factory=list, max_length=5)
    shade_surplus: bool = False
    eq_label: Text | None = None
    # fbd_forces fields
    incline_deg: float | int = 0.0
    mass_label: Text | None = None
    forces: list[ForceArrow] = Field(default_factory=list, max_length=10)

    @field_validator(
        "caption", "expr", "secondary_expr", "x_label", "y_label", "x_axis", "y_axis", "eq_label", "mass_label"
    )
    @classmethod
    def clean_diag_text(cls, v):
        return _reject_presentation(v)


class VerificationSpec(Record):
    verifier: VerifierKind = "manual_rubric"
    # sympy_calculus fields
    op: Literal["derivative", "implicit", "value"] | None = None
    expr: Text | None = None
    at: int = Field(default=0, ge=-99, le=99)
    y: int | None = Field(default=None, ge=-99, le=99)
    formula: Text | None = None
    # sympy_algebra fields
    lhs: Text | None = None
    rhs: Text | None = None
    # sympy_linalg fields
    linalg_op: Literal["det", "trace", "rank", "solve", "eigenvalues"] | None = None
    matrix: list[list[float | int | str]] | None = Field(default=None, max_length=6)
    rhs_vector: list[float | int | str] | None = Field(default=None, max_length=6)
    # numeric_unit fields
    formula_expr: Text | None = None
    vars: dict[str, float | int] = Field(default_factory=dict)
    var_units: dict[Text, Annotated[str, Field(max_length=64)]] = Field(
        default_factory=dict, max_length=40
    )
    circuit: (
        Literal[
            "series_current",
            "parallel_current",
            "voltage_divider",
            "series_parallel_current",
            "rc_time_constant",
            "wheatstone_balance",
            "netlist",
        ]
        | None
    ) = None
    netlist: CircuitNetlist | None = None
    expected_unit: str = ""
    rel_tol: float = Field(default=0.01, gt=0, le=0.5)
    # stats_prob & scipy_stats fields
    stats_op: (
        Literal[
            "mean",
            "variance",
            "sample_variance",
            "std",
            "sample_std",
            "z_score",
            "binomial_pmf",
            "bayes",
            "combination",
            "permutation",
            "expected_value",
        ]
        | None
    ) = None
    scipy_op: (
        Literal[
            "normal_cdf",
            "normal_ppf",
            "t_ppf",
            "chi2_ppf",
            "t_test_1samp",
            "t_test_2samp",
            "chi2_gof",
            "linregress",
            "quad",
            "ode_ivp",
        ]
        | None
    ) = None
    # chemistry_stoich & organic_chem fields
    chem_op: (
        Literal[
            "balance",
            "molar_mass",
            "same_molecule",
            "canonical_smiles",
            "isomer",
            "formula",
            "mol_weight",
            "chiral_centers",
            "functional_group",
        ]
        | None
    ) = None
    smiles: Text | None = None
    smiles_b: Text | None = None
    smarts: Text | None = None
    render_structure: bool = True
    tolerance: float | None = Field(default=None, gt=0, le=5.0)
    caption: Text | None = None
    # finance_accounting fields
    fin_op: (
        Literal[
            "journal_balance",
            "npv",
            "irr",
            "tvm",
            "bond_price",
            "wacc",
            "elasticity",
        ]
        | None
    ) = None
    journal_entries: list[JournalEntry] = Field(default_factory=list, max_length=20)
    # manual_rubric structured point-coverage gate (Law / Medicine / Humanities)
    required_points: list[Text] = Field(default_factory=list, max_length=16)
    target: Text | None = None
    data: list[float | int] = Field(default_factory=list, max_length=200)
    data2: list[float | int] = Field(default_factory=list, max_length=200)
    params: dict[str, float | int] = Field(default_factory=dict)
    weights: list[float | int] = Field(default_factory=list, max_length=200)
    # logic_smt fields
    logic_op: Literal["tautology", "satisfiable", "equivalent", "truth_count"] | None = None
    # code_test fields
    func_name: Text | None = None
    test_cases: list[CodeTestCase] = Field(default_factory=list, max_length=20)
    # objective_key fields
    kind: Literal["choice", "multi_choice", "true_false", "exact_match"] | None = None
    accepted: list[Text] = Field(default_factory=list, max_length=10)
    # boolean_bitwise fields
    mask_bits: int | None = Field(default=None, ge=1, le=32)


class ProseBlock(Record):
    kind: Literal["paragraph"] = "paragraph"
    text: Prose

    @field_validator("text")
    @classmethod
    def clean(cls, v):
        return _reject_presentation(v)


class ConceptBlock(Record):
    kind: Literal["concept"] = "concept"
    role: ConceptRole = "definition"
    title: Text
    body: Prose

    @field_validator("title", "body")
    @classmethod
    def clean(cls, v):
        return _reject_presentation(v)


class MathFormulaBlock(Record):
    kind: Literal["formula"] = "formula"
    title: Text | None = None
    expression: Body
    explanation: Prose | None = None
    # Optional original image for unsupported LaTeX (MathType / rendered equation).
    # It is used as a visible fallback only when Typst conversion is impossible.
    asset_id: Text | None = None
    # Optional explicit source unit (e.g. a PPTX picture/formula object). Used only
    # when asset_id is absent; resolved by object identity, never by adjacency.
    source_unit: Text | None = None

    @field_validator("title", "expression", "explanation")
    @classmethod
    def clean(cls, v):
        return _reject_presentation(v)


class DataTableBlock(Record):
    plot: Literal["scatter", "line", "linear"] | None = None
    inverse_y: float | None = None
    kind: Literal["table"] = "table"
    caption: Text
    headers: list[Text] = Field(min_length=2, max_length=8)
    rows: list[list[Body]] = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def validate_table(self):
        if self.inverse_y is not None and self.plot != "linear":
            raise ValueError("反求横坐标须先指定 linear 拟合")
        _reject_presentation(self.caption)
        cols = len(self.headers)
        for h in self.headers:
            _reject_presentation(h)
        for r in self.rows:
            if len(r) != cols:
                raise ValueError("表格列数与表头不一致")
            for cell in r:
                _reject_presentation(cell)
        return self


class MediaFigureBlock(Record):
    kind: Literal["figure"] = "figure"
    asset_id: Text
    caption: Text
    note: Prose | None = None
    unit: Text | None = None

    @field_validator("caption", "note")
    @classmethod
    def clean(cls, v):
        return _reject_presentation(v)


class CodeListingBlock(Record):
    kind: Literal["code"] = "code"
    language: Text = "text"
    title: Text
    source: str = Field(min_length=1)
    explanation: Prose | None = None

    @field_validator("title", "explanation")
    @classmethod
    def clean(cls, v):
        return _reject_presentation(v)


class ExperimentBlock(Record):
    kind: Literal["experiment"] = "experiment"
    title: Text
    objective: Prose
    setup: Prose | None = None
    procedure: list[Prose] = Field(min_length=1, max_length=10)
    observation: Prose | None = None
    conclusion: Prose

    @field_validator("title", "objective", "setup", "observation", "conclusion")
    @classmethod
    def clean(cls, v):
        return _reject_presentation(v)

    @field_validator("procedure")
    @classmethod
    def clean_proc(cls, v):
        for s in v:
            _reject_presentation(s)
        return v


class CaseStudyBlock(Record):
    kind: Literal["case_study"] = "case_study"
    title: Text
    context: Prose
    analysis: Prose
    takeaway: Prose

    @field_validator("title", "context", "analysis", "takeaway")
    @classmethod
    def clean(cls, v):
        return _reject_presentation(v)


class ComparisonBlock(Record):
    kind: Literal["comparison"] = "comparison"
    title: Text
    headers: list[Text] = Field(min_length=2, max_length=6)
    rows: list[list[Body]] = Field(min_length=2, max_length=20)

    @model_validator(mode="after")
    def validate_cmp(self):
        _reject_presentation(self.title)
        cols = len(self.headers)
        for h in self.headers:
            _reject_presentation(h)
        for r in self.rows:
            if len(r) != cols:
                raise ValueError("对比表列数与表头不一致")
            for cell in r:
                _reject_presentation(cell)
        return self


class AnalogTeachingBlock(Record):
    kind: Literal["analog"]
    preset: Literal[
        "common_emitter", "common_base", "emitter_follower", "common_source",
        "inverting", "noninverting", "follower", "summing", "integrator",
        "differentiator", "halfwave", "bridge", "zener", "custom",
    ]
    parts: list[Text] = Field(default_factory=list, max_length=12)
    ohms: dict[Text, Annotated[float, Field(ge=0.001, le=1e9)]] = Field(default_factory=dict, max_length=3)
    note: Body | None = None

    @model_validator(mode="after")
    def check_parts(self):
        _reject_presentation(self.note)
        if (self.preset == "custom") != bool(self.parts):
            raise ValueError("自定义接线须选 custom 并填写 parts；固定图不能额外接线")
        return self


class CircuitTeachingBlock(Record):
    """A lecture schematic, independent of any graded question."""
    kind: Literal["circuit"] = "circuit"
    topology: Literal[
        "series_current", "parallel_current", "voltage_divider",
        "series_parallel_current", "rc_time_constant", "wheatstone_balance", "thevenin", "norton",
    ]
    values: dict[Text, Annotated[float, Field(gt=0, le=1e9, allow_inf_nan=False, strict=True)]] = Field(
        default_factory=dict, max_length=4
    )
    note: Body | None = None

    @field_validator("note")
    @classmethod
    def clean(cls, v):
        return _reject_presentation(v)


# Solved diagrams are deliberately lecture-only. An exam prompt must not
# expose the computed waveform, support reactions or regression coefficients.
PositiveMeasure = Annotated[float, Field(ge=1e-8, le=1e9)]
LogicTrace = Annotated[str, Field(pattern=r"^[01]{2,16}$")]


class BeamDiagram(Record):
    kind: Literal["beam"]
    support: Literal["simple", "cantilever"]
    span_m: PositiveMeasure
    point_kn: PositiveMeasure | None = None
    at_m: PositiveMeasure | None = None
    udl_kn_m: PositiveMeasure | None = None


class LogicDiagram(Record):
    kind: Literal["logic"]
    expr: Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[A-H~&|^() ]+$")]


class FlipFlopDiagram(Record):
    kind: Literal["flipflop"]
    device: Literal["D", "T", "JK"]
    edge: Literal["rising", "falling"]
    initial: Annotated[int, Field(ge=0, le=1)]
    d: LogicTrace | None = None
    t: LogicTrace | None = None
    j: LogicTrace | None = None
    k: LogicTrace | None = None


class TimingDiagram(Record):
    kind: Literal["timing"]
    gate: Literal["AND", "OR", "NOT", "XOR", "NAND", "NOR", "XNOR"]
    a: LogicTrace | None = None
    b: LogicTrace | None = None


class TransientDiagram(Record):
    kind: Literal["rc_response"]
    mode: Literal["charge", "discharge"]
    r_ohm: PositiveMeasure
    c_uf: PositiveMeasure
    voltage_v: PositiveMeasure


class DiagramTeachingBlock(Record):
    kind: Literal["diagram"] = "diagram"
    spec: Annotated[DiagramSpec | BeamDiagram | FlipFlopDiagram | LogicDiagram | TimingDiagram | TransientDiagram, Field(discriminator="kind")]
    note: Prose | None = None

    @field_validator("note")
    @classmethod
    def clean(cls, v):
        return _reject_presentation(v)


class PatternBlock(Record):
    kind: Literal["pattern"] = "pattern"
    title: Text
    cue: Prose
    steps: list[Prose] = Field(min_length=1, max_length=8)
    guard: Prose | None = None

    @field_validator("title", "cue", "guard")
    @classmethod
    def clean(cls, v):
        return _reject_presentation(v)

    @field_validator("steps")
    @classmethod
    def clean_steps(cls, v):
        for s in v:
            _reject_presentation(s)
        return v


class ErrorClinicBlock(Record):
    kind: Literal["error_clinic"] = "error_clinic"
    title: Text
    wrong: Prose
    why: Prose
    right: Prose

    @field_validator("title", "wrong", "why", "right")
    @classmethod
    def clean(cls, v):
        return _reject_presentation(v)


class WorkedExampleBlock(Record):
    kind: Literal["example"] = "example"
    title: Text | None = None
    prompt: Prose
    question_type: QuestionType = "auto"
    level: int = Field(default=2, ge=1, le=3)
    asset_ids: list[Text] = Field(default_factory=list, max_length=3)
    diagram: DiagramSpec | None = None
    steps: list[Prose] = Field(min_length=1)
    answer: AnswerText
    verification: VerificationSpec | None = None

    @field_validator("title", "prompt", "answer")
    @classmethod
    def clean(cls, v):
        return _reject_presentation(v)

    @field_validator("steps")
    @classmethod
    def clean_steps(cls, v):
        for s in v:
            _reject_presentation(s)
        return v


TeachingBlock = Annotated[
    Union[
        ProseBlock,
        ConceptBlock,
        MathFormulaBlock,
        DataTableBlock,
        MediaFigureBlock,
        DiagramTeachingBlock,
        CircuitTeachingBlock,
        AnalogTeachingBlock,
        CodeListingBlock,
        ExperimentBlock,
        CaseStudyBlock,
        ComparisonBlock,
        PatternBlock,
        ErrorClinicBlock,
        WorkedExampleBlock,
    ],
    Field(discriminator="kind"),
]


class BlockEvidence(Record):
    """Author-declared relation to specific module references, using zero-based indices."""

    block: int = Field(ge=0, le=29)
    refs: list[Annotated[int, Field(ge=0, le=9)]] = Field(min_length=1, max_length=10)
    basis: Literal["paraphrase", "derivation", "original"]


class TopicModule(Record):
    visual_mode: Literal["auto", "required", "manual"] = "auto"
    anchors: list[BlockEvidence] = Field(default_factory=list, max_length=30)
    topic: Text
    chapter: Text | None = None
    summary: Prose | None = None
    # Optional, authored explanations. Never synthesize missing course facts.
    scaffold: Prose | None = None
    extension: Prose | None = None
    refs: list[EvidenceRef] = Field(min_length=1, max_length=10)
    blocks: list[TeachingBlock] = Field(min_length=1, max_length=30)
    key_points: list[Body] = Field(default_factory=list, max_length=8)
    pitfalls: list[Body] = Field(default_factory=list, max_length=8)
    notes: list[Body] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def validate_anchors(self):
        if len({a.block for a in self.anchors}) != len(self.anchors):
            raise ValueError("教学块证据重复")
        for a in self.anchors:
            if (
                a.block >= len(self.blocks)
                or max(a.refs) >= len(self.refs)
                or len(set(a.refs)) != len(a.refs)
            ):
                raise ValueError("教学块或证据索引无效")
        return self

    @field_validator("topic", "chapter", "summary", "scaffold", "extension")
    @classmethod
    def clean_fields(cls, v):
        return _reject_presentation(v)

    @field_validator("key_points", "pitfalls", "notes")
    @classmethod
    def clean_lists(cls, v):
        for s in v:
            _reject_presentation(s)
        return v


class AssessmentItem(Record):
    objective: Objective | None = None
    id: Text | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]+$")
    topic: Text
    section: Text = "综合题"
    points: int = Field(default=10, ge=0, le=100)
    level: int = Field(default=2, ge=1, le=3)
    question_type: QuestionType = "auto"
    prompt: Prose
    options: list[Body] = Field(default_factory=list, max_length=6)
    asset_ids: list[Text] = Field(default_factory=list, max_length=3)
    diagram: DiagramSpec | None = None
    refs: list[EvidenceRef] = Field(default_factory=list, max_length=5)
    answer: AnswerText
    steps: list[Prose] = Field(min_length=1)
    rubric_note: Prose | None = None
    trap: Prose | None = None
    verification: VerificationSpec | None = None

    @field_validator("topic", "section", "prompt", "answer", "rubric_note", "trap")
    @classmethod
    def clean_fields(cls, v):
        return _reject_presentation(v)

    @field_validator("options", "steps")
    @classmethod
    def clean_lists(cls, v):
        for s in v:
            _reject_presentation(s)
        return v

    @model_validator(mode="after")
    def validate_options(self):
        if self.question_type in ("choice", "multi_choice") and len(self.options) < 2:
            raise ValueError("选择题须提供至少 2 个选项")
        return self


class CoursePack(Record):
    schema_version: Literal["2.0"] = "2.0"
    course: Text
    discipline: Discipline = "general"
    title: Text
    subtitle: Text | None = None
    semester: Text | None = None
    duration: int = Field(ge=1, le=240)
    school_label: Text = "自主模拟"
    exam_seal: bool = False
    instructions: list[Body] = Field(default_factory=list, max_length=6)
    references: list[Body] = Field(default_factory=list, max_length=20)
    attribution: Body
    topics: list[TopicModule] = Field(min_length=1, max_length=40)
    drills: list[AssessmentItem] = Field(default_factory=list, max_length=60)
    exam: list[AssessmentItem] = Field(default_factory=list, max_length=60)

    @field_validator(
        "course", "title", "subtitle", "semester", "school_label", "attribution"
    )
    @classmethod
    def clean_meta(cls, v):
        return _reject_presentation(v)

    @field_validator("instructions", "references")
    @classmethod
    def clean_meta_lists(cls, v):
        for s in v:
            _reject_presentation(s)
        return v


ContentInput = Union[Draft, CoursePack]


def _problem_to_verif(p: Problem) -> VerificationSpec:
    if p.op == "open":
        return VerificationSpec(verifier="manual_rubric")
    return VerificationSpec(
        verifier="sympy_calculus",
        op=p.op,
        expr=p.expr,
        at=p.at,
        y=p.y,
        formula=p.formula,
    )


def _problem_prompt(p: Problem) -> str:
    if p.op == "open":
        return p.expr
    return {
        "derivative": "求下列函数在指定点处的导数：",
        "implicit": "求下列隐函数曲线在给定点处的切线斜率：",
        "value": "计算下列函数在指定点处的函数值：",
    }[p.op]


def migrate_draft_to_pack(draft: Draft) -> CoursePack:
    """Losslessly migrate a legacy G1/G1.1 Draft into a G1.2 universal CoursePack."""
    topics: list[TopicModule] = []
    drills: list[AssessmentItem] = []
    exam_items: list[AssessmentItem] = []

    for i, lesson in enumerate(draft.lessons):
        ev_refs = [
            EvidenceRef(
                unit=r.unit,
                quote=r.quote,
                crop=r.crop,
                visual_note=r.visual_note,
                caption=r.caption,
            )
            for r in lesson.refs
        ]
        blocks: list[TeachingBlock] = [ProseBlock(text=lesson.intuition)]
        blocks.append(
            ConceptBlock(
                role="definition",
                title=f"{lesson.topic}的定义与适用条件",
                body=lesson.definition,
            )
        )
        blocks.append(ConceptBlock(role="rule", title=lesson.topic, body=lesson.rule))
        for ci, cor in enumerate(lesson.corollaries, 1):
            blocks.append(ConceptBlock(role="corollary", title=f"推论 {ci}", body=cor))
        for para in lesson.paragraphs:
            blocks.append(ProseBlock(text=para))
        for tbl in lesson.tables:
            blocks.append(
                DataTableBlock(caption=tbl.caption, headers=tbl.headers, rows=tbl.rows)
            )
        blocks.append(
            WorkedExampleBlock(
                prompt=_problem_prompt(lesson.example),
                question_type=(
                    lesson.example.question_type
                    if lesson.example.question_type != "auto"
                    else lesson.question_type
                ),
                level=lesson.example.level,
                steps=lesson.example.steps,
                answer=lesson.example.answer,
                verification=_problem_to_verif(lesson.example),
            )
        )
        topics.append(
            TopicModule(
                topic=lesson.topic,
                chapter=lesson.chapter,
                summary=lesson.intuition,
                refs=ev_refs,
                blocks=blocks,
                key_points=[lesson.rule],
                pitfalls=[lesson.trap],
                notes=lesson.notes,
            )
        )

        drills.append(
            AssessmentItem(
                id=f"{i}-drill",
                topic=lesson.topic,
                section=lesson.topic,
                points=0,
                level=lesson.drill.level,
                question_type=(
                    lesson.drill.question_type
                    if lesson.drill.question_type != "auto"
                    else lesson.question_type
                ),
                prompt=_problem_prompt(lesson.drill),
                refs=ev_refs,
                answer=lesson.drill.answer,
                steps=lesson.drill.steps,
                trap=lesson.trap,
                verification=_problem_to_verif(lesson.drill),
            )
        )

        exam_items.append(
            AssessmentItem(
                id=f"{i}-exam",
                topic=lesson.topic,
                section=lesson.section,
                points=lesson.points,
                level=lesson.exam.level,
                question_type=(
                    lesson.exam.question_type
                    if lesson.exam.question_type != "auto"
                    else lesson.question_type
                ),
                prompt=_problem_prompt(lesson.exam),
                refs=ev_refs,
                answer=lesson.exam.answer,
                steps=lesson.exam.steps,
                rubric_note=lesson.rubric_note,
                trap=lesson.trap,
                verification=_problem_to_verif(lesson.exam),
            )
        )

    return CoursePack(
        schema_version="2.0",
        course=draft.course,
        discipline="mathematics",
        title=draft.title,
        subtitle=draft.subtitle,
        semester=draft.semester,
        duration=draft.duration,
        school_label=draft.school_label,
        exam_seal=draft.exam_seal,
        instructions=draft.instructions,
        references=draft.references,
        attribution=draft.attribution,
        topics=topics,
        drills=drills,
        exam=exam_items,
    )


def ensure_course_pack(content: ContentInput) -> CoursePack:
    return (
        content if isinstance(content, CoursePack) else migrate_draft_to_pack(content)
    )


def parse_content_data(data: dict[str, Any]) -> ContentInput:
    if data.get("schema_version") == "2.0" or "topics" in data:
        return CoursePack.model_validate(data)
    return Draft.model_validate(data)


def parse_content_json(raw: bytes | str) -> ContentInput:
    obj = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
    if not isinstance(obj, dict):
        raise ValueError("内容文件必须为 JSON 对象")
    return parse_content_data(obj)
