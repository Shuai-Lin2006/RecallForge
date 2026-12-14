"""G1.2 Universal Content Architecture, Multimodal Asset, Verifier, and Migration tests."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from docx import Document
from docx.shared import Inches as DocxInches
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches
from termfinale.assets import has_soffice, has_tesseract
from termfinale.audit import check
from termfinale.cli import execute
from termfinale.contracts import (
    CoursePack,
    migrate_draft_to_pack,
    parse_content_data,
)
from termfinale.documents import ingest, ingest_with_assets
from termfinale.feedback import grade
from termfinale.profile_model import Request
from termfinale.publish import publish
from termfinale.verifiers import grade_submission, verify_assessment


def _draw_diagram_png(label: str, color=(27, 54, 93)) -> bytes:
    im = Image.new("RGB", (480, 220), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([20, 20, 460, 200], outline=color, width=3)
    d.rectangle([60, 75, 190, 145], outline=(30, 30, 30), width=2)
    d.line([190, 110, 290, 110], fill=(30, 30, 30), width=3)
    d.rectangle([290, 75, 420, 145], outline=(122, 28, 28), width=2)
    d.text((80, 102), label, fill=(20, 20, 20))
    d.text((310, 102), "OUTPUT", fill=(122, 28, 28))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def _make_multimodal_sources(root: Path) -> tuple[Path, Path, Path]:
    # 1. PDF with embedded raster image + text + formula
    img_pdf_path = root / "circuit_fig.png"
    img_pdf_path.write_bytes(_draw_diagram_png("RC CIRCUIT"))
    typ_file = root / "notes.typ"
    typ_file.write_text(
        '#set page(paper: "a4", margin: 20mm)\n'
        "= Circuit and Calculus Notes\n\n"
        "Ohm law: V = I R. Time constant tau = R C.\n\n"
        "Product rule: (uv)' = u'v + uv'.\n\n"
        '#image("circuit_fig.png", width: 80mm)\n',
        encoding="utf-8",
    )
    pdf_path = root / "course_notes.pdf"
    subprocess.run(
        ["typst", "compile", str(typ_file), str(pdf_path)],
        check=True,
        capture_output=True,
        timeout=20,
    )

    # 2. PPTX with embedded picture + native vector shape + table + notes
    deck = Presentation()
    s1 = deck.slides.add_slide(deck.slide_layouts[6])
    s1.shapes.add_textbox(
        Inches(0.5), Inches(0.4), Inches(8), Inches(0.8)
    ).text = "RC Transient Response: tau = R * C"
    pic_stream = io.BytesIO(_draw_diagram_png("PPTX SCHEMATIC"))
    s1.shapes.add_picture(pic_stream, Inches(0.8), Inches(1.4), width=Inches(4.2))
    s1.notes_slide.notes_text_frame.text = "重点掌握一阶 RC 电路时间常数单位换算"

    s2 = deck.slides.add_slide(deck.slide_layouts[6])
    s2.shapes.add_textbox(
        Inches(0.5), Inches(0.4), Inches(8), Inches(0.6)
    ).text = "Signal Pipeline Block Diagram"
    # Native PPTX vector shape (tested with LibreOffice renderer when installed)
    rect = s2.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE, Inches(1.0), Inches(1.8), Inches(2.5), Inches(1.0)
    )
    rect.name = "ADC_Block"
    tbl = s2.shapes.add_table(
        2, 2, Inches(4.2), Inches(1.8), Inches(3.8), Inches(1.2)
    ).table
    tbl.cell(0, 0).text = "参数"
    tbl.cell(0, 1).text = "典型值"
    tbl.cell(1, 0).text = "R"
    tbl.cell(1, 1).text = "4 kΩ"
    pptx_path = root / "lecture_slides.pptx"
    deck.save(pptx_path)

    # 3. DOCX with embedded picture + table + code/logic text
    doc = Document()
    doc.add_paragraph(
        "Bitwise register masking in embedded C: (reg & 0x0F) | (1 << 5)."
    )
    doc_img = io.BytesIO(_draw_diagram_png("DOCX TIMING"))
    doc.add_picture(doc_img, width=DocxInches(3.5))
    t = doc.add_table(rows=2, cols=2)
    t.cell(0, 0).text = "运算"
    t.cell(0, 1).text = "作用"
    t.cell(1, 0).text = "AND (&)"
    t.cell(1, 1).text = "清零屏蔽位"
    docx_path = root / "lab_handout.docx"
    doc.save(docx_path)

    return pdf_path, pptx_path, docx_path


class UniversalArchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_verifiers_multi_discipline(self):
        """验证全部 6 类确定性/诚实人工验证器及跨单位/跨进制自动判分。"""
        # 1. sympy_algebra
        r_alg = verify_assessment(
            {"verifier": "sympy_algebra", "lhs": "(a+b)**2", "rhs": "a**2+2*a*b+b**2"},
            "a**2+2*a*b+b**2",
        )
        self.assertEqual(r_alg["status"], "verified")
        self.assertTrue(grade_submission(r_alg, "b**2 + 2*a*b + a**2"))

        r_alg_bad = verify_assessment(
            {"verifier": "sympy_algebra", "lhs": "(a+b)**2", "rhs": "a**2+b**2"},
            "a**2+b**2",
        )
        self.assertEqual(r_alg_bad["status"], "wrong")

        # 2. numeric_unit (SI prefix conversion: 12 V / 4000 Ω = 0.003 A == 3 mA)
        r_unit = verify_assessment(
            {
                "verifier": "numeric_unit",
                "formula_expr": "V / R",
                "vars": {"V": 12, "R": 4000},
                "expected_unit": "A",
            },
            "3 mA",
        )
        self.assertEqual(r_unit["status"], "verified")
        self.assertTrue(grade_submission(r_unit, "0.003 A"))
        self.assertTrue(grade_submission(r_unit, "3000 uA"))
        self.assertFalse(grade_submission(r_unit, "3 V"))  # Wrong dimension!

        # 3. objective_key (HONEST: status='key_checked', NOT 'verified', still auto-gradable!)
        r_mcq = verify_assessment(
            {"verifier": "objective_key", "kind": "choice"},
            "B",
            options=["1 mA", "3 mA", "6 mA", "12 mA"],
        )
        self.assertEqual(r_mcq["status"], "key_checked")
        self.assertTrue(grade_submission(r_mcq, "b"))
        self.assertFalse(grade_submission(r_mcq, "A"))

        r_multi = verify_assessment(
            {"verifier": "objective_key", "kind": "multi_choice"},
            "C,A",
            options=["项1", "项2", "项3", "项4"],
        )
        self.assertEqual(r_multi["expected"], "A,C")
        self.assertTrue(grade_submission(r_multi, "A C"))

        r_tf = verify_assessment(
            {"verifier": "objective_key", "kind": "true_false"}, "对"
        )
        self.assertTrue(grade_submission(r_tf, "True"))
        self.assertFalse(grade_submission(r_tf, "错"))

        r_exact = verify_assessment(
            {
                "verifier": "objective_key",
                "kind": "exact_match",
                "accepted": ["O(n log n)", "O(nlogn)"],
            },
            "O(n log n)",
        )
        self.assertTrue(grade_submission(r_exact, "o(nlogn)"))

        # 4. boolean_bitwise (hex/binary/dec equivalence)
        r_bit = verify_assessment(
            {
                "verifier": "boolean_bitwise",
                "expr": "(reg & 0x0F) | (1 << 5)",
                "vars": {"reg": 0x5A},
            },
            "0x2A",
        )
        self.assertEqual(r_bit["status"], "verified")
        self.assertTrue(grade_submission(r_bit, "42"))
        self.assertTrue(grade_submission(r_bit, "0b101010"))

        # 5. manual_rubric (honestly refuses auto-grading)
        r_man = verify_assessment({"verifier": "manual_rubric"}, "开放解答", "论述题")
        self.assertEqual(r_man["status"], "manual")
        with self.assertRaises(ValueError):
            grade_submission(r_man, "任意文字")

    @unittest.skipUnless(shutil.which("typst"), "Typst required")
    def test_multimodal_ingest_and_end_to_end_universal_pack(self):
        """端到端：PDF+PPTX+DOCX 导入 → 真实资产提取 → 通用 CoursePack → 验证 → 4 PDFs → 多验证器判分。"""
        pdf_p, pptx_p, docx_p = _make_multimodal_sources(self.root)
        assets_out = self.root / "extracted_assets"
        ledger, store = ingest_with_assets(
            [pdf_p, pptx_p, docx_p], assets_dir=assets_out
        )

        # Verify real PNG assets extracted from all 3 formats
        origins = {a.origin for a in ledger.assets}
        self.assertIn("pdf_embedded", origins)
        self.assertIn("pptx_picture", origins)
        self.assertIn("docx_picture", origins)
        if has_soffice():
            self.assertIn("pptx_shape_render", origins)
        for a in ledger.assets:
            self.assertTrue((assets_out / a.rel_path).is_file())
            self.assertGreaterEqual(a.width, 16)
            self.assertGreaterEqual(a.height, 16)

        a_pdf = next(a for a in ledger.assets if a.origin == "pdf_embedded")
        a_pptx = next(a for a in ledger.assets if a.origin == "pptx_picture")
        a_docx = next(a for a in ledger.assets if a.origin == "docx_picture")

        u_pdf_txt = next(u.id for u in ledger.units if "Ohm law" in u.raw)
        u_pptx_txt = next(
            u.id for u in ledger.units if "RC Transient Response" in u.raw
        )
        u_docx_txt = next(
            u.id for u in ledger.units if "Bitwise register masking" in u.raw
        )

        req = Request(
            courses=[
                {
                    "name": "电路与嵌入式综合",
                    "days": 3,
                    "topics": [
                        {"name": "RC暂态与欧姆定律", "kind": "计算"},
                        {"name": "寄存器位运算", "kind": "计算"},
                    ],
                }
            ]
        )

        pack = CoursePack(
            course="电路与嵌入式综合",
            discipline="engineering",
            title="电路分析与嵌入式位运算综合复习",
            duration=45,
            exam_seal=True,
            attribution="G1.2 多模态跨学科端到端测试样例。",
            topics=[
                {
                    "topic": "RC暂态与欧姆定律",
                    "chapter": "模拟电路基础",
                    "summary": "掌握一阶 RC 电路时间常数与直流稳态电流换算。",
                    "refs": [
                        {"unit": u_pdf_txt, "quote": "Ohm law: V = I R"},
                        {"unit": u_pptx_txt, "quote": "RC Transient Response"},
                    ],
                    "blocks": [
                        {
                            "kind": "paragraph",
                            "text": "在直流稳态与一阶暂态电路分析中，需同时核对数值与 SI 单位前缀。",
                        },
                        {
                            "kind": "figure",
                            "asset_id": a_pptx.id,
                            "caption": "PPTX 原生提取的一阶 RC 电路示意图",
                        },
                        {
                            "kind": "concept",
                            "role": "principle",
                            "title": "欧姆定律与时间常数",
                            "body": "I = V / R，RC 回路时间常数 τ = R·C。",
                        },
                        {
                            "kind": "formula",
                            "title": "一阶 RC 时间常数",
                            "expression": "τ = R · C",
                            "explanation": "单位：Ω × F = s。",
                        },
                        {
                            "kind": "experiment",
                            "title": "示波器测量 RC 充电常数",
                            "objective": "通过 63.2% 稳态电压时刻测定 τ。",
                            "procedure": [
                                "连接 4 kΩ 电阻与 10 μF 电容。",
                                "施加 12 V 阶跃输入并读取上升曲线。",
                            ],
                            "conclusion": "实测时间常数与理论值 τ = 40 ms 一致。",
                        },
                        {
                            "kind": "example",
                            "title": "直流回路电流计算",
                            "prompt": "已知电路电源电压 V = 12 V，串联电阻 R = 4 kΩ，求稳态电流 I。",
                            "asset_ids": [a_pdf.id],
                            "level": 1,
                            "steps": [
                                "将 4 kΩ 换算为 4000 Ω。",
                                "由 I = V / R 得 I = 12 / 4000 = 0.003 A = 3 mA。",
                            ],
                            "answer": "3 mA",
                            "verification": {
                                "verifier": "numeric_unit",
                                "formula_expr": "V / R",
                                "vars": {"V": 12, "R": 4000},
                                "expected_unit": "A",
                            },
                        },
                    ],
                    "key_points": ["I = V/R，注意 kΩ 与 mA 换算"],
                    "pitfalls": ["切勿直接用 V 除以 kΩ 当作安培（A）"],
                },
                {
                    "topic": "寄存器位运算",
                    "chapter": "嵌入式数字逻辑",
                    "summary": "使用按位与/或与移位指令精确配置硬件寄存器。",
                    "refs": [{"unit": u_docx_txt, "quote": "Bitwise register masking"}],
                    "blocks": [
                        {
                            "kind": "figure",
                            "asset_id": a_docx.id,
                            "caption": "DOCX 原生提取的寄存器时序图",
                        },
                        {
                            "kind": "code",
                            "language": "c",
                            "title": "安全置位与保留低四位",
                            "source": "uint8_t next_reg = (reg & 0x0F) | (1u << 5);",
                            "explanation": "先用 0x0F 屏蔽高四位，再将第 5 位置 1。",
                        },
                        {
                            "kind": "case_study",
                            "title": "GPIO 控制寄存器误清零故障",
                            "context": "直接赋值覆盖了同端口其他引脚配置。",
                            "analysis": "未采用读-改-写（Read-Modify-Write）位掩码操作。",
                            "takeaway": "修改局部比特位必须先按位与清零目标位，再按位或写入新值。",
                        },
                    ],
                    "key_points": ["读-改-写掩码模式：(reg & mask) | bits"],
                    "pitfalls": ["区分逻辑运算符 &&/|| 与按位运算符 &/|"],
                },
            ],
            drills=[
                {
                    "id": "d1-unit",
                    "topic": "RC暂态与欧姆定律",
                    "points": 0,
                    "level": 2,
                    "question_type": "calculation",
                    "prompt": "见下图，若 V = 12 V、R = 4 kΩ，求电流 I。",
                    "asset_ids": [a_pptx.id],
                    "answer": "3 mA",
                    "steps": ["换算 R = 4000 Ω。", "计算 I = 12 / 4000 = 3 mA。"],
                    "verification": {
                        "verifier": "numeric_unit",
                        "formula_expr": "V / R",
                        "vars": {"V": 12, "R": 4000},
                        "expected_unit": "A",
                    },
                },
                {
                    "id": "d2-mcq",
                    "topic": "寄存器位运算",
                    "points": 0,
                    "level": 1,
                    "question_type": "choice",
                    "prompt": "要将无符号 8 位寄存器的低 4 位保留而高 4 位清零，应执行哪项运算？",
                    "options": ["reg | 0x0F", "reg & 0x0F", "reg ^ 0x0F", "reg << 4"],
                    "answer": "B",
                    "steps": [
                        "按位与 0x0F（00001111）可清零高 4 位并保持低 4 位不变。"
                    ],
                    "verification": {"verifier": "objective_key", "kind": "choice"},
                },
            ],
            exam=[
                {
                    "id": "e1-mcq",
                    "topic": "寄存器位运算",
                    "section": "单项选择题",
                    "points": 20,
                    "level": 1,
                    "question_type": "choice",
                    "prompt": "下列哪项表达式可将寄存器第 5 位（从 0 计）置 1？",
                    "options": [
                        "reg & (1 << 5)",
                        "reg | (1 << 5)",
                        "reg ^ 5",
                        "reg >> 5",
                    ],
                    "answer": "B",
                    "steps": [
                        "1 << 5 仅第 5 位为 1，按位或可确保该位置 1 且不影响其他位。（20 分）"
                    ],
                    "verification": {"verifier": "objective_key", "kind": "choice"},
                },
                {
                    "id": "e2-circuit",
                    "topic": "RC暂态与欧姆定律",
                    "section": "工程计算题",
                    "points": 30,
                    "level": 2,
                    "question_type": "calculation",
                    "prompt": "根据下方 PPTX 电路示意图，已知 V = 12 V，R = 4 kΩ，求稳态电流 I（请标明单位）。",
                    "asset_ids": [a_pptx.id],
                    "answer": "3 mA",
                    "steps": [
                        "换算电阻 R = 4000 Ω。（10 分）",
                        "代入欧姆定律 I = 12 / 4000 = 0.003 A = 3 mA。（20 分）",
                    ],
                    "verification": {
                        "verifier": "numeric_unit",
                        "formula_expr": "V / R",
                        "vars": {"V": 12, "R": 4000},
                        "expected_unit": "A",
                    },
                },
                {
                    "id": "e3-bit",
                    "topic": "寄存器位运算",
                    "section": "工程计算题",
                    "points": 25,
                    "level": 2,
                    "question_type": "calculation",
                    "prompt": "参考下方 DOCX 时序图，当 reg = 0x5A 时，求 (reg & 0x0F) | (1 << 5) 的结果。",
                    "asset_ids": [a_docx.id],
                    "answer": "42",
                    "steps": [
                        "0x5A & 0x0F = 0x0A = 10。（10 分）",
                        "1 << 5 = 32，10 | 32 = 42（0x2A）。（15 分）",
                    ],
                    "verification": {
                        "verifier": "boolean_bitwise",
                        "expr": "(reg & 0x0F) | (1 << 5)",
                        "vars": {"reg": 0x5A},
                    },
                },
                {
                    "id": "e4-essay",
                    "topic": "寄存器位运算",
                    "section": "系统分析题",
                    "points": 25,
                    "level": 3,
                    "question_type": "essay",
                    "prompt": "说明嵌入式系统修改共享硬件寄存器时为何必须采用读-改-写位掩码模式。",
                    "answer": "防止覆盖同寄存器中由其他外设或引脚占用的控制位。",
                    "steps": [
                        "阐明共享寄存器多位复用特性。（10 分）",
                        "给出先清零再置位的完整读-改-写流程与风险分析。（15 分）",
                    ],
                    "verification": {"verifier": "manual_rubric"},
                },
            ],
        )

        report = check(req, pack, ledger)
        self.assertTrue(report["ok"], f"Audit failed: {report['errors']}")
        self.assertEqual(report["verified"], 4)
        self.assertEqual(report["key_checked"], 2)
        self.assertEqual(report["manual"], 1)

        out_dir = self.root / "universal_out"
        stats = publish(
            out_dir, pack, report, paths=[pdf_p, pptx_p, docx_p], asset_store=store
        )
        self.assertEqual(set(stats.keys()), {"lecture", "exam", "answers", "cram"})
        for doc_name, st in stats.items():
            self.assertTrue(all(st["checks"].values()), f"{doc_name} failed QA")
        # Materialized assets are preserved alongside exported PDFs
        self.assertTrue((out_dir / "assets" / f"{a_pptx.id}.png").is_file())
        self.assertTrue((out_dir / "assets" / f"{a_docx.id}.png").is_file())

        # Multi-verifier automatic grading (objective_key + numeric_unit cross-SI + boolean_bitwise hex!)
        updated_req, scores = grade(
            req,
            pack,
            report,
            {"e1-mcq": "b", "e2-circuit": "0.003 A", "e3-bit": "0x2A"},
        )
        self.assertTrue(scores["items"]["e1-mcq"]["correct"])
        self.assertTrue(scores["items"]["e2-circuit"]["correct"])
        self.assertTrue(scores["items"]["e3-bit"]["correct"])
        # Manual essay item must refuse auto-grading
        with self.assertRaises(ValueError):
            grade(updated_req, pack, report, {"e4-essay": "任意答案"})

    def test_dangling_asset_id_rejected(self):
        """引用不存在的 asset_id 必须被审计阻断。"""
        doc = Document()
        doc.add_paragraph("Reference text for asset check")
        p = self.root / "a.docx"
        doc.save(p)
        ledger = ingest([p])
        uid = ledger.units[0].id
        req = Request(
            courses=[{"name": "测试课", "topics": [{"name": "考点A", "kind": "理论"}]}]
        )
        pack = CoursePack(
            course="测试课",
            title="资产检查",
            duration=20,
            attribution="测试",
            topics=[
                {
                    "topic": "考点A",
                    "refs": [{"unit": uid, "quote": "Reference text"}],
                    "blocks": [
                        {
                            "kind": "figure",
                            "asset_id": "ast-fake-99",
                            "caption": "不存在的图",
                        }
                    ],
                }
            ],
            exam=[
                {
                    "topic": "考点A",
                    "points": 100,
                    "prompt": "简述要点。",
                    "answer": "要点回答",
                    "steps": ["要点一的详细说明。", "要点二的详细说明。"],
                }
            ],
        )
        rep = check(req, pack, ledger)
        self.assertFalse(rep["ok"])
        self.assertTrue(any("ast-fake-99" in e for e in rep["errors"]))

    def test_v1_draft_migration_and_cli_schema_pack(self):
        """验证旧版 G1/G1.1 Draft 可通过 tf migrate 无损升级为 v2.0 CoursePack。"""
        from test_pipeline import fixture

        req, legacy_draft, source = fixture(self.root)
        in_draft = self.root / "legacy_draft.json"
        out_pack = self.root / "migrated_pack.json"
        in_draft.write_text(legacy_draft.model_dump_json(indent=2), encoding="utf-8")

        res = execute(["migrate", str(in_draft), "--out", str(out_pack)])
        self.assertTrue(res["ok"])
        self.assertEqual(res["schema_version"], "2.0")

        migrated = parse_content_data(json.loads(out_pack.read_text(encoding="utf-8")))
        self.assertIsInstance(migrated, CoursePack)
        rep = check(req, migrated, source)
        self.assertTrue(rep["ok"], rep["errors"])

        schema_pack = execute(["schema", "pack"])
        self.assertIn("CoursePack", str(schema_pack.get("title")))
        # Also verify direct migrate_draft_to_pack helper
        self.assertEqual(migrate_draft_to_pack(legacy_draft).schema_version, "2.0")

    @unittest.skipUnless(has_tesseract(), "Tesseract OCR required")
    def test_scanned_pdf_ocr_adapter(self):
        """验证扫描件（无文本层）PDF 的自动识别与显式 ocr_unverified 标记。"""
        im = Image.new("RGB", (900, 320), (255, 255, 255))
        d = ImageDraw.Draw(im)
        # Render crisp high-contrast English text onto an image-only PDF
        d.rectangle([20, 20, 880, 300], outline=(0, 0, 0), width=2)
        d.text((60, 120), "OHM LAW V = I * R   RC CIRCUIT 2026", fill=(0, 0, 0))
        scanned_pdf = self.root / "scanned.pdf"
        im.save(scanned_pdf, format="PDF", resolution=150.0)

        # Without OCR: detected as scanned_page figure asset, no hallucinated text
        l_no_ocr = ingest([scanned_pdf], enable_ocr=False)
        self.assertTrue(any("scanned_page" in u.flags for u in l_no_ocr.units))
        self.assertEqual(len(l_no_ocr.assets), 1)
        self.assertEqual(l_no_ocr.assets[0].origin, "pdf_page_render")

        # With OCR: runs tesseract and flags output transparently as ocr_unverified
        l_ocr = ingest([scanned_pdf], enable_ocr=True)
        ocr_units = [u for u in l_ocr.units if u.method == "tesseract-ocr"]
        self.assertEqual(len(ocr_units), 1)
        self.assertIn("ocr_unverified", ocr_units[0].flags)
        self.assertEqual(ocr_units[0].state, "review")
