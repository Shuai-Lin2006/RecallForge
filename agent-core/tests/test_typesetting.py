"""Comprehensive typesetting, visual QA, stress-fixture, and cross-model tests for G1.1."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from docx import Document
from pydantic import ValidationError
from termfinale.audit import check
from termfinale.cli import execute
from termfinale.contracts import Draft, SemanticTable
from termfinale.documents import ingest
from termfinale.pdf_qa import inspect_pdf, make_thumbnail_sheet, render_pdf_pages
from termfinale.profile_model import Request
from termfinale.publication import compile_publication, compute_answer_layout
from termfinale.publish import publish


def _make_source_docx(root: Path, paragraphs: list[str], name: str = "src.docx"):
    doc = Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    path = root / name
    doc.save(path)
    return path, ingest([path])


def _math_problem(
    expr: str,
    formula: str,
    answer: str,
    at: int = 1,
    op: str = "derivative",
    y: int | None = None,
    level: int = 2,
    steps: list[str] | None = None,
    question_type: str = "auto",
):
    data = dict(
        op=op,
        expr=expr,
        at=at,
        formula=formula if op in ("derivative", "implicit") else None,
        answer=answer,
        level=level,
        steps=steps
        or [
            "写出对应的求导法则并逐项展开。",
            "将给定点坐标代入导函数并化简为最简有理数。",
        ],
        question_type=question_type,
    )
    if y is not None:
        data["y"] = y
    return data


def _build_lesson(
    unit_id: str,
    quote: str,
    topic: str,
    idx: int,
    *,
    chapter: str | None = None,
    section: str = "计算题",
    points: int = 20,
    definition: str | None = None,
    rule: str | None = None,
    intuition: str | None = None,
    trap: str | None = None,
    paragraphs: list[str] | None = None,
    corollaries: list[str] | None = None,
    notes: list[str] | None = None,
    tables: list[dict] | None = None,
    example: dict | None = None,
    drill: dict | None = None,
    exam: dict | None = None,
    question_type: str = "auto",
    rubric_note: str | None = None,
    crop: list[float] | None = None,
):
    c = idx + 1
    ex_p = example or _math_problem(
        f"(x+{c})*(x**2+1)",
        f"(x**2+1)+(x+{c})*2*x",
        str((1 + 1) + (1 + c) * 2),
        at=1,
        level=1,
    )
    dr_p = drill or _math_problem(
        f"(x+{c + 1})*(x**2+2)",
        f"(x**2+2)+(x+{c + 1})*2*x",
        str((4 + 2) + (2 + c + 1) * 4),
        at=2,
        level=2,
    )
    em_p = exam or _math_problem(
        f"(x**2+{c})*(2*x+1)",
        f"2*x*(2*x+1)+(x**2+{c})*2",
        str(2 * (2 + 1) + (1 + c) * 2),
        at=1,
        level=2,
        steps=[
            "先写出乘积求导公式并对两因子分别求导。（10 分）",
            "代入指定点并合并同类项得到最终精确值。（10 分）",
        ]
        if points == 20
        else [
            "先写出求导法则并计算各项导数。",
            "代入指定点并化简为最简有理数。",
        ],
    )
    ref = dict(unit=unit_id, quote=quote)
    if crop is not None:
        ref["crop"] = crop
        ref["visual_note"] = "已核对原始 PDF 页面公式位置与清晰度。"
    return dict(
        topic=topic,
        chapter=chapter,
        refs=[ref],
        definition=definition
        or f"{topic}用于刻画函数在指定点处的局部变化规律与可导条件。",
        rule=rule or f"{topic}的核心表达式须逐项核对符号与系数。",
        intuition=intuition
        or f"从变化率的叠加与缩放角度理解{topic}，先分清外层与内层结构。",
        trap=trap or f"处理{topic}时切忌漏项或遗漏负号，代入前先核查分母非零。",
        paragraphs=paragraphs or [],
        corollaries=corollaries or [],
        notes=notes or [],
        tables=tables or [],
        example=ex_p,
        drill=dr_p,
        exam=em_p,
        points=points,
        section=section,
        question_type=question_type,
        rubric_note=rubric_note,
    )


@unittest.skipUnless(shutil.which("typst"), "Typst required")
class TypesettingStressTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def _run_pipeline(
        self,
        req: Request,
        draft: Draft,
        source,
        paths=(),
        out_name: str = "out",
    ):
        report = check(req, draft, source)
        self.assertTrue(report["ok"], f"Audit failed: {report['errors']}")
        out = self.root / out_name
        stats = publish(out, draft, report, paths=paths)
        self.assertEqual(set(stats.keys()), {"lecture", "exam", "answers", "cram"})
        for name, st in stats.items():
            for k, passed in st["checks"].items():
                self.assertTrue(passed, f"{out_name}/{name}.pdf failed check {k}")
        return out, stats, report

    def test_stress_01_short_content(self):
        """1. 短内容：单考点精简资料，无空白页或首页大面积死白。"""
        _, src = _make_source_docx(self.root, ["Power rule differentiation basics"])
        uid = src.units[0].id
        req = Request(
            courses=[
                {
                    "name": "微积分短测",
                    "days": 1,
                    "topics": [{"name": "幂法则", "kind": "计算"}],
                }
            ]
        )
        draft = Draft(
            course="微积分短测",
            title="幂法则精要",
            duration=15,
            attribution="短内容回归测试样例。",
            lessons=[_build_lesson(uid, "Power rule", "幂法则", 0, points=100)],
        )
        out, stats, _ = self._run_pipeline(req, draft, src, out_name="short")
        self.assertLessEqual(stats["lecture"]["page_count"], 2)
        self.assertEqual(stats["exam"]["page_count"], 1)
        self.assertTrue((out / "publication.json").is_file())

    def test_stress_02_long_content(self):
        """2. 长内容：多段正文、推论、附注、详细推导，连续自然分页无越界无孤行。"""
        _, src = _make_source_docx(
            self.root,
            [
                "Long calculus chapter reference text A",
                "Long calculus chapter reference text B",
            ],
        )
        u0, u1 = src.units[0].id, src.units[1].id
        long_para = (
            "在大学微积分的严格表述中，导数不仅描述曲线切线的几何斜率，更刻画物理与工程系统中的瞬时变化率。"
            "计算复杂函数的导数时，应当先识别最外层运算结构，再逐层剥离乘积、商与复合关系，并始终在每一步检查定义域与分母非零条件。"
        ) * 2
        req = Request(
            courses=[
                {
                    "name": "高等数学（上）",
                    "days": 5,
                    "topics": [
                        {"name": "导数定义与乘积结构", "kind": "计算"},
                        {"name": "复合结构与高阶变形", "kind": "计算"},
                    ],
                }
            ]
        )
        lessons = [
            _build_lesson(
                u0,
                "Long calculus chapter reference text A",
                "导数定义与乘积结构",
                0,
                points=50,
                definition=long_para,
                paragraphs=[long_para, long_para],
                corollaries=[
                    "若两函数均在某点可导，则其线性组合与乘积在该点亦必可导。",
                    "常数因子可直接提至求导算子之外。",
                ],
                notes=["考场上建议先化简分母再代值，避免高次幂直接展开引发算术失误。"],
            ),
            _build_lesson(
                u1,
                "Long calculus chapter reference text B",
                "复合结构与高阶变形",
                1,
                points=50,
                definition=long_para,
                paragraphs=[long_para],
                corollaries=[
                    "多层复合函数的导数等于各层变化率在对应中间点处的连乘积。"
                ],
            ),
        ]
        draft = Draft(
            course="高等数学（上）",
            title="一元微分学长篇讲义压力测试",
            duration=60,
            attribution="长内容压力测试样例。",
            lessons=lessons,
        )
        _, stats, _ = self._run_pipeline(req, draft, src, out_name="long")
        self.assertGreaterEqual(stats["lecture"]["page_count"], 2)

    def test_stress_03_ultra_long_formula(self):
        """3. 超长公式：高复杂度有理分式求导与多因子乘积导数，自动缩放到版心内且零越界。"""
        _, src = _make_source_docx(self.root, ["Complex rational derivative formula"])
        uid = src.units[0].id
        req = Request(
            courses=[
                {
                    "name": "微积分进阶",
                    "topics": [{"name": "复杂有理复合求导", "kind": "计算"}],
                }
            ]
        )
        # Wide multi-term rational & product derivatives within verify.py AST limit (<=60 nodes)
        # Example: f(x) = ((x**2+2*x+3)/(x**2+1))**2
        # u = (x^2+2x+3)/(x^2+1), u' = (-2x^2 - 4x + 2)/(x^2+1)^2
        # f'(x) = 2*(x**2+2*x+3)*(-2*x**2-4*x+2)/(x**2+1)**3
        # At x=2: 2*(11)*(-14)/125 = -308/125
        long_ex = _math_problem(
            "((x**2+2*x+3)/(x**2+1))**2",
            "2*(x**2+2*x+3)*(-2*x**2-4*x+2)/(x**2+1)**3",
            "-308/125",
            at=2,
            level=3,
        )
        # Drill: visually ultra-wide coefficients within verify.py 60-node AST limit
        # f(x) = (x**2+1234*x+5678)*(x**2+2345*x+6789)
        # f'(x) = (2*x+1234)*(x**2+2345*x+6789)+(x**2+1234*x+5678)*(2*x+2345)
        # At x=1: (1236)*(9135) + (6913)*(2347) = 11290860 + 16224811 = 27515671
        long_dr = _math_problem(
            "(x**2+1234*x+5678)*(x**2+2345*x+6789)",
            "(2*x+1234)*(x**2+2345*x+6789)+(x**2+1234*x+5678)*(2*x+2345)",
            "27515671",
            at=1,
            level=3,
        )
        # Exam: f(x) = ((x**2+3*x+1)/(x+2))**2
        # u' = (x**2+4*x+5)/(x+2)**2 => f'(x) = 2*(x**2+3*x+1)*(x**2+4*x+5)/(x+2)**3
        # At x=1: 2*(5)*(10)/27 = 100/27
        long_em = _math_problem(
            "((x**2+3*x+1)/(x+2))**2",
            "2*(x**2+3*x+1)*(x**2+4*x+5)/(x+2)**3",
            "100/27",
            at=1,
            level=3,
        )
        draft = Draft(
            course="微积分进阶",
            title="超长公式排版压力测试",
            duration=30,
            attribution="超长公式压力测试样例。",
            lessons=[
                _build_lesson(
                    uid,
                    "Complex rational derivative",
                    "复杂有理复合求导",
                    0,
                    example=long_ex,
                    drill=long_dr,
                    exam=long_em,
                    points=100,
                )
            ],
        )
        _, stats, _ = self._run_pipeline(req, draft, src, out_name="long_formula")
        for st in stats.values():
            self.assertTrue(st["checks"]["no_formula_overflow"])
            self.assertTrue(st["checks"]["no_text_overflow"])

    def test_stress_04_multilevel_headings(self):
        """4. 多级标题：多章（第 1/2 章）、多节（1.1/1.2/2.1/2.2）、定义/定理/推论层级。"""
        _, src = _make_source_docx(
            self.root, ["Chapter 1 and Chapter 2 reference text"]
        )
        uid = src.units[0].id
        topics = ["乘积结构", "商式结构", "链式复合", "隐式曲线"]
        req = Request(
            courses=[
                {
                    "name": "微积分多章测试",
                    "topics": [{"name": t, "kind": "计算"} for t in topics],
                }
            ]
        )
        lessons = [
            _build_lesson(
                uid,
                "Chapter 1",
                topics[0],
                0,
                chapter="基本四则求导法则",
                section="一、基础求导",
                points=25,
            ),
            _build_lesson(
                uid,
                "Chapter 1",
                topics[1],
                1,
                chapter="基本四则求导法则",
                section="一、基础求导",
                points=25,
            ),
            _build_lesson(
                uid,
                "Chapter 2",
                topics[2],
                2,
                chapter="复合与隐函数微分",
                section="二、复合与隐式求导",
                points=25,
            ),
            _build_lesson(
                uid,
                "Chapter 2",
                topics[3],
                3,
                chapter="复合与隐函数微分",
                section="二、复合与隐式求导",
                points=25,
            ),
        ]
        draft = Draft(
            course="微积分多章测试",
            title="多级章节排版规范测试",
            duration=45,
            attribution="多级标题压力测试样例。",
            lessons=lessons,
        )
        out, stats, _ = self._run_pipeline(req, draft, src, out_name="multilevel")
        pub = json.loads((out / "publication.json").read_text(encoding="utf-8"))
        self.assertEqual(len(pub["chapters"]), 2)
        self.assertEqual(
            [s["number"] for s in pub["chapters"][0]["sections"]], ["1.1", "1.2"]
        )
        self.assertEqual(
            [s["number"] for s in pub["chapters"][1]["sections"]], ["2.1", "2.2"]
        )
        self.assertTrue(stats["lecture"]["checks"]["no_heading_orphans"])

    def test_stress_05_large_table(self):
        """5. 大型表格：跨页三线表自动重复表头，零溢界。"""
        _, src = _make_source_docx(self.root, ["Large reference table source"])
        uid = src.units[0].id
        rows = [
            [
                f"条目 {i:02d}",
                f"基本函数类型 #{i}",
                f"导数变形特征与条件说明 #{i}",
                f"易错警示 #{i}",
            ]
            for i in range(1, 29)
        ]
        big_table = SemanticTable(
            caption="常见函数求导法则与易错点对照总表（跨页大表测试）",
            headers=["编号", "函数结构", "法则要点与适用条件", "高频易错点"],
            rows=rows,
        ).model_dump()
        req = Request(
            courses=[
                {"name": "表格测试", "topics": [{"name": "求导总表", "kind": "计算"}]}
            ]
        )
        draft = Draft(
            course="表格测试",
            title="大型跨页三线表测试",
            duration=20,
            attribution="大型表格压力测试样例。",
            lessons=[
                _build_lesson(
                    uid,
                    "Large reference table",
                    "求导总表",
                    0,
                    tables=[big_table],
                    points=100,
                )
            ],
        )
        _, stats, _ = self._run_pipeline(req, draft, src, out_name="large_table")
        self.assertGreaterEqual(stats["lecture"]["page_count"], 2)

    def test_stress_06_mixed_figures(self):
        """6. 图片混排：合成真实 PDF 多处局部裁图 + 表格 + 正文混排（跨平台零外部路径依赖）。"""
        import subprocess

        typ_src = self.root / "fig_source.typ"
        typ_src.write_text(
            '#set page(paper: "a4", margin: 20mm)\n'
            "= Differentiation Reference\n\n"
            "product rule: $(u v)' = u' v + u v'$\n\n"
            "#v(18mm)\n"
            "quotient rule: $(u / v)' = (u' v - u v') / v^2$\n",
            encoding="utf-8",
        )
        src_pdf = self.root / "fig_source.pdf"
        subprocess.run(
            ["typst", "compile", str(typ_src), str(src_pdf)],
            check=True,
            capture_output=True,
            text=True,
            timeout=20,
        )
        src = ingest([src_pdf])
        u_prod = next(u.id for u in src.units if "product rule" in u.raw)
        u_quot = next(u.id for u in src.units if "quotient rule" in u.raw)
        req = Request(
            courses=[
                {
                    "name": "图文混排测试",
                    "topics": [
                        {"name": "乘积图解", "kind": "计算"},
                        {"name": "商式图解", "kind": "计算"},
                    ],
                }
            ]
        )
        lessons = [
            _build_lesson(
                u_prod,
                "product rule",
                "乘积图解",
                0,
                points=50,
                crop=[0.08, 0.08, 0.85, 0.22],
            ),
            _build_lesson(
                u_quot,
                "quotient rule",
                "商式图解",
                1,
                points=50,
                crop=[0.08, 0.16, 0.85, 0.34],
            ),
        ]
        draft = Draft(
            course="图文混排测试",
            title="原页插图与教材正文混排测试",
            duration=30,
            attribution="自包含合成 PDF 图文混排测试样例。",
            lessons=lessons,
        )
        out, stats, _ = self._run_pipeline(
            req, draft, src, paths=[src_pdf], out_name="figures"
        )
        pub = json.loads((out / "publication.json").read_text(encoding="utf-8"))
        fig_blocks = [
            b
            for ch in pub["chapters"]
            for sec in ch["sections"]
            for b in sec["blocks"]
            if b["kind"] == "figure"
        ]
        self.assertEqual(len(fig_blocks), 2)
        self.assertTrue(stats["lecture"]["checks"]["no_text_overflow"])

    def test_stress_07_cross_page_example(self):
        """7. 跨页例题：超长 8 步例题与 8 步试卷解答跨页断开自然，不留大片空白。"""
        _, src = _make_source_docx(self.root, ["Cross-page worked example reference"])
        uid = src.units[0].id
        long_steps = [
            f"第 {k} 步：写出中间因子的局部导数表达式，核对符号、幂次与代入点坐标，并确认本步与上一步等价。（5 分）"
            for k in range(1, 9)
        ]
        ex = _math_problem(
            "(x+1)*(x**2+3)", "(x**2+3)+(x+1)*2*x", "12", at=1, steps=long_steps
        )
        em = _math_problem(
            "(x+2)*(x**2+4)", "(x**2+4)+(x+2)*2*x", "11", at=1, steps=long_steps
        )
        # Verify x=1: (1+3) + 2*2 = 8; (1+4) + 3*2 = 11
        ex["answer"] = "8"
        req = Request(
            courses=[
                {
                    "name": "跨页例题测试",
                    "topics": [{"name": "长推导例题", "kind": "计算"}],
                }
            ]
        )
        draft = Draft(
            course="跨页例题测试",
            title="跨页长例题与长解析测试",
            duration=30,
            attribution="跨页例题测试样例。",
            lessons=[
                _build_lesson(
                    uid,
                    "Cross-page worked example",
                    "长推导例题",
                    0,
                    paragraphs=["补充背景段落，用以推动例题自然跨越页边界。" * 12] * 5,
                    example=ex,
                    exam=em,
                    points=40,
                )
            ],
        )
        out, stats, _ = self._run_pipeline(req, draft, src, out_name="cross_page")
        import pdfplumber
        with pdfplumber.open(out / "lecture.pdf") as pdf:
            text = "".join(page.extract_text() for page in pdf.pages).replace(" ", "")
        for step in range(1,9):
            self.assertEqual(text.count(f"第{step}步"),1)
        self.assertEqual(text.count("补充背景段落"),60)
        self.assertGreaterEqual(stats["lecture"]["page_count"], 2)

    def test_stress_08_variable_exam_counts_and_seal(self):
        """8. 不同数量试卷题目（1/3/5/8 题）+ 混合题型动态答题空间 + 密封线模式。"""
        _, src = _make_source_docx(self.root, ["Variable exam counts source text"])
        uid = src.units[0].id
        # Verify dynamic answer space varies strictly by question type & points
        sp_choice, style_c, _ = compute_answer_layout("choice", "value", 5, 1, 2)
        sp_fill, style_f, _ = compute_answer_layout("fill", "value", 5, 1, 2)
        sp_short, style_s, lines_s = compute_answer_layout("short", "value", 10, 1, 2)
        sp_calc20, style_m20, _ = compute_answer_layout(
            "calculation", "derivative", 20, 2, 4
        )
        sp_calc40, style_m40, _ = compute_answer_layout(
            "calculation", "implicit", 40, 3, 6
        )
        sp_essay, style_e, lines_e = compute_answer_layout("essay", "open", 25, 3, 4)
        self.assertEqual(style_c, "choice_inline")
        self.assertEqual(style_f, "inline_short")
        self.assertEqual(style_s, "lined_essay")
        self.assertEqual(style_m20, "blank_math")
        self.assertEqual(style_e, "lined_essay")
        self.assertLess(sp_choice, sp_fill)
        self.assertLess(sp_fill, sp_short)
        self.assertLess(sp_short, sp_calc20)
        self.assertLess(sp_calc20, sp_calc40)
        self.assertGreater(lines_e, lines_s)

        for count, seal in ((1, False), (3, True), (5, False), (8, True)):
            topics = [f"考点{i}" for i in range(1, count + 1)]
            req = Request(
                courses=[
                    {
                        "name": f"试卷{count}题测试",
                        "topics": [{"name": t, "kind": "计算"} for t in topics],
                    }
                ]
            )
            lessons = []
            for i, t in enumerate(topics):
                is_open = i == count - 1 and count >= 3
                exam_p = (
                    dict(
                        op="open",
                        expr=f"结合微积分基本原理，论述{t}的适用条件与几何意义，并举出一个典型反例。",
                        answer="需完整写出可导条件、边界限制与有效反例。",
                        steps=[
                            "说明前提条件与定义域限制。（5 分）",
                            "结合几何意义并给出正确反例。（10 分）",
                        ],
                        level=3,
                        question_type="essay",
                    )
                    if is_open
                    else None
                )
                pts = 15 if is_open else (10 if i % 2 == 0 else 20)
                sec_name = (
                    "简答与论述题"
                    if is_open
                    else ("基础计算题" if i < (count + 1) // 2 else "综合计算题")
                )
                lessons.append(
                    _build_lesson(
                        uid,
                        "Variable exam counts",
                        t,
                        i,
                        section=sec_name,
                        points=pts,
                        exam=exam_p,
                    )
                )
            draft = Draft(
                course=f"试卷{count}题测试",
                title=f"{count} 题动态分页与{'含密封线' if seal else '标准'}试卷",
                semester="2026-2027 学年第一学期",
                duration=min(120, 15 * count),
                exam_seal=seal,
                attribution="动态题量与密封线测试样例。",
                lessons=lessons,
            )
            _, stats, _ = self._run_pipeline(
                req, draft, src, out_name=f"exam_{count}_{'seal' if seal else 'std'}"
            )
            self.assertTrue(stats["exam"]["checks"]["no_text_overflow"])
            self.assertTrue(stats["exam"]["checks"]["no_heading_orphans"])

    def test_cross_model_determinism(self):
        """跨模型一致性：不同模型以不同 JSON 键序/空白序列化相同语义内容，产物 IR 与排版结果严格一致。"""
        _, src = _make_source_docx(self.root, ["Deterministic cross-model reference"])
        uid = src.units[0].id
        req = Request(
            courses=[
                {"name": "跨模型一致", "topics": [{"name": "链式法则", "kind": "计算"}]}
            ]
        )
        base_dict = Draft(
            course="跨模型一致",
            title="跨模型确定性测试",
            duration=30,
            attribution="跨模型一致性测试样例。",
            lessons=[
                _build_lesson(
                    uid, "Deterministic cross-model", "链式法则", 0, points=100
                )
            ],
        ).model_dump()

        # Simulate Model A (Codex: sorted keys, compact)
        raw_a = json.dumps(base_dict, ensure_ascii=False, sort_keys=True)
        # Simulate Model B (Gemini: reversed key order, extra whitespace inside prose)
        dict_b = json.loads(raw_a)
        dict_b["title"] = "  跨模型确定性测试  "
        dict_b["lessons"][0]["definition"] = (
            "   " + dict_b["lessons"][0]["definition"].replace(" ", "   ") + " "
        )
        raw_b = json.dumps(
            dict(reversed(list(dict_b.items()))), ensure_ascii=False, indent=4
        )

        draft_a = Draft.model_validate_json(raw_a)
        draft_b = Draft.model_validate_json(raw_b)
        rep_a = check(req, draft_a, src)
        rep_b = check(req, draft_b, src)
        pub_a = compile_publication(draft_a, rep_a)
        pub_b = compile_publication(draft_b, rep_b)

        self.assertEqual(pub_a.canonical_json(), pub_b.canonical_json())
        self.assertEqual(pub_a.fingerprint(), pub_b.fingerprint())

        out_a, stats_a, _ = self._run_pipeline(req, draft_a, src, out_name="model_a")
        out_b, stats_b, _ = self._run_pipeline(req, draft_b, src, out_name="model_b")
        for doc_name in ("lecture", "exam", "answers", "cram"):
            self.assertEqual(stats_a[doc_name]["pages"], stats_b[doc_name]["pages"])
            self.assertEqual(stats_a[doc_name]["fonts"], stats_b[doc_name]["fonts"])

    def test_reject_html_css_and_style_params(self):
        """严禁模型自由注入 HTML/CSS 或任意排版样式参数。"""
        _, src = _make_source_docx(self.root, ["Strict schema guard test"])
        uid = src.units[0].id
        base = Draft(
            course="规范检查",
            title="禁止样式注入",
            duration=20,
            attribution="Schema 校验测试。",
            lessons=[
                _build_lesson(uid, "Strict schema guard", "规范项", 0, points=100)
            ],
        ).model_dump()

        # 1. Extra layout/styling fields must be rejected
        for bad_key, bad_val in (
            ("theme", "dark"),
            ("font_size", 14),
            ("css", "body { color: red; }"),
            ("margin", "10mm"),
        ):
            mutated = dict(base, **{bad_key: bad_val})
            with self.subTest(extra_field=bad_key), self.assertRaises(ValidationError):
                Draft.model_validate(mutated)

        # 2. Inline HTML / CSS in prose fields must be rejected
        for bad_html in (
            "<div style='color:red'>重点</div>",
            "<style>body{margin:0}</style>正文",
            '段落 <span style="font-size:20px">加粗</span>',
            "font-size: 18pt; 正文",
        ):
            mutated = json.loads(json.dumps(base))
            mutated["lessons"][0]["intuition"] = bad_html
            with self.subTest(bad_html=bad_html), self.assertRaises(ValidationError):
                Draft.model_validate(mutated)

        # 3. CLI schema publication returns valid JSON Schema with all semantic block kinds
        schema = execute(["schema", "publication"])
        defs = schema.get("$defs", {})
        for required_def in (
            "Chapter",
            "Section",
            "ParagraphBlock",
            "DefinitionBlock",
            "TheoremBlock",
            "FormulaBlock",
            "TableBlock",
            "FigureBlock",
            "ExampleBlock",
            "ExerciseBlock",
            "CitationBlock",
            "AnswerBlock",
            "ExplanationBlock",
        ):
            self.assertIn(required_def, defs)

    def test_thumbnail_renderer(self):
        """验证页面截图渲染器与多页缩略图拼图工具可用。"""
        _, src = _make_source_docx(self.root, ["Thumbnail test text"])
        uid = src.units[0].id
        req = Request(
            courses=[{"name": "缩略图", "topics": [{"name": "幂法则", "kind": "计算"}]}]
        )
        draft = Draft(
            course="缩略图",
            title="缩略图生成验证",
            duration=20,
            attribution="缩略图测试。",
            lessons=[_build_lesson(uid, "Thumbnail test", "幂法则", 0, points=100)],
        )
        out, _, _ = self._run_pipeline(req, draft, src, out_name="thumb_case")
        pngs = render_pdf_pages(out / "lecture.pdf", self.root / "pngs", scale=1.2)
        self.assertGreaterEqual(len(pngs), 1)
        sheet = make_thumbnail_sheet(pngs, self.root / "sheet.png", title="Test Sheet")
        self.assertTrue(sheet.is_file() and sheet.stat().st_size > 1000)
        # Re-inspect standalone
        qa = inspect_pdf(out / "lecture.pdf", expect_math=True, strict_open_fonts=True)
        self.assertTrue(qa["fonts"]["all_embedded"])
