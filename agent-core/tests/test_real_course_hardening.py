"""Regression tests for real-course textbook ingestion, watermark filtering, NFKC grounding, OCR quality gating, and offline unit parity."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from termfinale.assets import assess_ocr_quality
from termfinale.audit import _quote_matches, check
from termfinale.cli import execute
from termfinale.contracts import CoursePack, ensure_course_pack
from termfinale.documents import (
    Ledger,
    Unit,
    _extract_pdf_page_text_clean,
    ingest,
    parse_page_spec,
)
from termfinale.mcp_server import handle_request
from termfinale.profile_model import Request
from termfinale.retrieval import search
from test_pipeline import fixture


class RealCourseHardeningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_page_spec_parsing_and_bounds(self):
        self.assertEqual(parse_page_spec("1-3, 5, 7-8", total_pages=10), [1, 2, 3, 5, 7, 8])
        self.assertEqual(parse_page_spec("301-305", total_pages=1001), [301, 302, 303, 304, 305])
        for bad in ("", "0-5", "10-5", "1-301", "abc", "50-60"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_page_spec(bad, total_pages=20)

    @unittest.skipUnless(shutil.which("typst"), "Typst required")
    def test_pdf_toc_and_page_range_preserves_true_page_numbers(self):
        src = self.root / "book.typ"
        src.write_text(
            "#set page(paper: \"a4\")\n"
            "= Chapter One\nIntro page one.\n"
            "#pagebreak()\n"
            "= Chapter Two\nMean value theorem proof on page two.\n"
            "#pagebreak()\n"
            "= Chapter Three\nTaylor remainder formula on page three.\n",
            encoding="utf-8",
        )
        pdf = self.root / "book.pdf"
        subprocess.run(["typst", "compile", str(src), str(pdf)], check=True, timeout=20)

        # 1. tf toc via CLI and MCP
        toc = execute(["toc", str(pdf)])
        self.assertTrue(toc["ok"])
        self.assertEqual(toc["page_count"], 3)
        self.assertGreaterEqual(len(toc["toc"]), 3)
        self.assertEqual(toc["toc"][1]["page"], 2)

        mcp_toc = handle_request(
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {"name": "tf_toc", "arguments": {"file": str(pdf)}},
            }
        )
        self.assertFalse(mcp_toc["result"]["isError"])

        # 2. Ingest pages 2-3 -> locations MUST stay P2 and P3, never P1!
        led = execute(["ingest", str(pdf), "--pages", "2-3"])
        self.assertEqual(led["files"][0]["pages"], 3)
        self.assertEqual(led["files"][0]["pages_selected"], "2-3")
        self.assertEqual(led["files"][0]["pages_ingested"], 2)
        locs = {u["location"] for u in led["units"]}
        self.assertEqual(locs, {"P2", "P3"})
        self.assertNotIn("P1", locs)

        # 3. End-to-end check + export with --pages 2-3 preserves true P2/P3 citations
        p2_unit = next(u for u in led["units"] if u["location"] == "P2" and u["kind"] == "text")
        req = Request(
            courses=[{"name": "微积分", "days": 2, "topics": [{"name": "中值定理", "kind": "理论"}]}]
        )
        pack = CoursePack.model_validate(
            {
                "course": "微积分",
                "discipline": "mathematics",
                "title": "中值定理专题",
                "duration": 30,
                "attribution": "测试用教材节选。",
                "topics": [
                    {
                        "topic": "中值定理",
                        "refs": [{"unit": p2_unit["id"], "quote": "Mean value theorem"}],
                        "blocks": [
                            {"kind": "paragraph", "text": "中值定理连接函数增量与导数值。"},
                            {"kind": "concept", "role": "theorem", "title": "拉格朗日中值定理", "body": r"若 $f$ 在 $[a,b]$ 连续且在 $(a,b)$ 可导，则存在 $\xi \in (a,b)$ 使 $f'(\xi)=\frac{f(b)-f(a)}{b-a}$。"},
                        ],
                    }
                ],
                "exam": [
                    {
                        "id": "q1",
                        "topic": "中值定理",
                        "section": "计算题",
                        "points": 100,
                        "prompt": "求函数在指定点处的导数：",
                        "steps": ["求导得 $f'(x)=2x$。（50 分）", "代入 $x=2$ 得 $4$。（50 分）"],
                        "answer": "4",
                        "verification": {"verifier": "sympy_calculus", "op": "derivative", "expr": "x**2", "formula": "2*x", "at": 2},
                    }
                ],
            }
        )
        prof_path = self.root / "profile.json"
        pack_path = self.root / "pack.json"
        prof_path.write_text(req.model_dump_json(), encoding="utf-8")
        pack_path.write_text(pack.model_dump_json(), encoding="utf-8")
        rep = execute(["check", str(prof_path), str(pack_path), str(pdf), "--pages", "2-3"])
        self.assertTrue(rep["ok"], rep.get("errors"))

    def test_oversize_pdf_allowed_with_pages_filter(self):
        """A >300-page PDF succeeds when --pages selects <=300 pages, preserving original P301..P302."""
        f = self.root / "big.pdf"
        f.write_bytes(b"%PDF-1.4 dummy")

        class _FakePage:
            width = 595.0
            height = 842.0
            images = []
            lines = []
            chars = []

            def __init__(self, idx):
                self._idx = idx

            def extract_text(self):
                return f"Chapter content on original page {self._idx}"

            def extract_tables(self):
                return []

            def close(self):
                pass

        fake_pages = [_FakePage(i) for i in range(1, 501)]
        with patch("pdfplumber.open") as opener:
            opener.return_value.__enter__.return_value.pages = fake_pages
            ledger = ingest([f], pages="301-302")
        self.assertEqual(ledger.files[0]["pages"], 500)
        self.assertEqual(ledger.files[0]["pages_ingested"], 2)
        self.assertEqual([u.location for u in ledger.units], ["P301", "P302"])
        self.assertEqual(ledger.units[0].state, "ok")

    def test_rotated_watermark_filtering_preserves_body_and_sideways_pages(self):
        class _MixedPage:
            chars = [
                {"object_type": "char", "text": ch, "matrix": (1, 0, 0, 1, 0, 0), "upright": True}
                for ch in "正文内容非常清晰完整可读的定理定义"
            ] + [
                {"object_type": "char", "text": ch, "matrix": (3.0, 5.2, -5.2, 3.0, 0, 0), "upright": True}
                for ch in "水印干扰"
            ]

            def filter(self, fn):
                kept = [c["text"] for c in self.chars if fn(c)]

                class _Sub:
                    def extract_text(self_inner):
                        return "".join(kept)

                return _Sub()

            def extract_text(self):
                return "".join(c["text"] for c in self.chars)

        clean_txt, wm_cnt = _extract_pdf_page_text_clean(_MixedPage())
        self.assertEqual(wm_cnt, 4)
        self.assertNotIn("水印", clean_txt)
        self.assertIn("正文内容", clean_txt)

        # Pure rotated page (0 upright chars) must NOT be wiped blank
        class _PureSidewaysPage:
            chars = [
                {"object_type": "char", "text": ch, "matrix": (0, 1, -1, 0, 0, 0), "upright": False}
                for ch in "横排旋转表格标题数据"
            ]

            def extract_text(self):
                return "横排旋转表格标题数据"

        side_txt, side_wm = _extract_pdf_page_text_clean(_PureSidewaysPage())
        self.assertEqual(side_wm, 0)
        self.assertEqual(side_txt, "横排旋转表格标题数据")

    def test_nfkc_kangxi_radical_and_math_unicode_quote_and_search(self):
        # Exact characters seen in Tsinghua Yu Pin Analysis123 & Math Analysis I PDFs
        raw_yupin = "⽬前，我们在实数 R 上能够定义的函数⾮常有限，利⽤级数定义指数函数。"
        raw_math1 = "自反性: 𝑎 ⩽ 𝑎, 反对称性: 若 𝑎 ⩾ 𝑏 且 𝑏 ⩾ 𝑎 则 𝑎 = 𝑏。"
        self.assertTrue(_quote_matches("目前，我们在实数 R 上", raw_yupin))
        self.assertTrue(_quote_matches("非常有限", raw_yupin))
        self.assertTrue(_quote_matches("利用级数定义指数函数", raw_yupin))
        self.assertTrue(_quote_matches("a <= a", raw_math1))

        ledger = Ledger(
            files=[{"name": "yupin.pdf", "sha256": "a" * 64, "format": "pdf", "bytes": 100}],
            units=[
                Unit(
                    id="u1",
                    file="yupin.pdf",
                    sha256="a" * 64,
                    location="P59",
                    kind="text",
                    raw=raw_yupin,
                    method="pdfplumber",
                    state="ok",
                    flags=[],
                )
            ],
            conflicts=[],
        )
        # Substring fallback (even without FTS5) must find NFKC-normalized Kangxi radicals
        with patch("termfinale.retrieval._ranks", return_value=None):
            res = search(ledger, "非常有限")
        self.assertEqual(len(res["hits"]), 1)
        self.assertEqual(res["hits"][0]["unit"], "u1")

    def test_ocr_quality_gate_flags_gibberish_and_passes_clean_text(self):
        low_bad, ratio_bad = assess_ocr_quality("a c ~ ! @ # x z k ; , . q w r t y u i o p a s d f g")
        self.assertTrue(low_bad)
        self.assertLess(ratio_bad, 0.9)

        low_good, ratio_good = assess_ocr_quality("一、计算题（本大题共 3 小题）\n1. 求极限 lim (x->0) sin(x)/x = 1。")
        self.assertFalse(low_good)
        self.assertGreaterEqual(ratio_good, 0.9)

        req, draft, source = fixture(self.root)
        pack = ensure_course_pack(draft)
        source.units[0].flags.extend(["scanned_page", "ocr_unverified", "ocr_low_quality"])
        source.units[0].state = "review"
        pack.topics[0].refs[0].visual_note = "已核对原扫描图像确认公式无误。"
        for q in (*pack.drills, *pack.exam):
            for r in q.refs:
                r.visual_note = "已核对原扫描图像确认公式无误。"
        rep = check(req, pack, source)
        self.assertTrue(any("OCR 噪声过高" in w for w in rep["warnings"]))

    @unittest.skipUnless(shutil.which("node"), "Node.js required")
    def test_offline_study_js_compound_physics_and_chem_units(self):
        js_path = (
            Path(__file__).resolve().parents[1]
            / "termfinale"
            / "scripts"
            / "termfinale"
            / "study.js"
        )
        src = js_path.read_text(encoding="utf-8")
        # Extract parseQty & isEquivalentAnswer helpers cleanly and verify unit conversions
        snippet = src[src.index("function parseQty") : src.index("const labels =")]
        script = (
            snippet
            + "\nconst q = (exp, tol=0.01) => ({verifier:'numeric_unit', answer:exp, expected:exp, rel_tol:tol});\n"
            + "const checks = [\n"
            + "  [isEquivalentAnswer('36 km/h', q('10 m/s')), true],\n"
            + "  [isEquivalentAnswer('500 mL', q('0.5 L')), true],\n"
            + "  [isEquivalentAnswer('250 mM', q('0.25 M')), true],\n"
            + "  [isEquivalentAnswer('0.25 mol/L', q('250 mM')), true],\n"
            + "  [isEquivalentAnswer('2 min', q('120 s')), true],\n"
            + "  [isEquivalentAnswer('1 h', q('3600 s')), true],\n"
            + "  [isEquivalentAnswer('10 m/s', q('10 m/s^2')), false],\n"
            + "  [isEquivalentAnswer('36 km/h', q('20 m/s')), false],\n"
            + "];\n"
            + "for (const [got, want] of checks) { if (got !== want) process.exit(1); }\n"
            + "console.log('JS_UNITS_OK');\n"
        )
        res = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=10)
        self.assertIn("JS_UNITS_OK", res.stdout)

    def test_textbook_proof_labels_do_not_trigger_false_conflicts(self):
        """Repeated '证明：'/'解：'/'Proof:' headers across pages must not falsely block citations, while real value conflicts still trigger."""
        md = self.root / "notes.md"
        md.write_text(
            "# 第一节\n证明：对任意实数 x 有 x^2 >= 0。\n\n"
            "# 第二节\n证明：由区间套原理可得上确界存在。\n\n"
            "U = 12V\n\nU = 24V\n",
            encoding="utf-8",
        )
        led = ingest([md])
        keys = {c["key"] for c in led.conflicts}
        self.assertNotIn("证明", keys)
        self.assertIn("U", keys)

    def test_latex_backslash_space_in_set_builder_math(self):
        from termfinale.math_format import to_typst_math

        res = to_typst_math(r"X = \{q \in \mathbb{Q} \mid q > 0,\ q^2 < 2\}", allow_atom=True)
        self.assertIsNotNone(res)
        self.assertIn("bb(Q)", res)

    def test_multi_clause_search_ranks_full_page_above_partial_fragment(self):
        """Long page covering all query clauses must outrank short fragments matching only one clause."""
        long_page = "2 区间套公理与确界原理，距离空间。" + ("实数完备性的基本定理推导与习题说明。" * 45)
        short_frag = "根据区间套公理，我们令 J 交集非空。"
        ledger = Ledger(
            files=[{"name": "yupin.pdf", "sha256": "b" * 64, "format": "pdf", "bytes": 500}],
            units=[
                Unit(
                    id="u_frag",
                    file="yupin.pdf",
                    sha256="b" * 64,
                    location="P27",
                    kind="formula",
                    raw=short_frag,
                    method="pdfplumber",
                    state="ok",
                    flags=[],
                ),
                Unit(
                    id="u_full",
                    file="yupin.pdf",
                    sha256="b" * 64,
                    location="P25",
                    kind="text",
                    raw=long_page,
                    method="pdfplumber",
                    state="ok",
                    flags=[],
                ),
            ],
            conflicts=[],
        )
        res = search(ledger, "区间套公理 确界原理", limit=5)
        self.assertGreaterEqual(len(res["hits"]), 2)
        self.assertEqual(res["hits"][0]["location"], "P25")

    def test_stem_friction_fixes_kohm_bind_prompt_and_typst_math(self):
        from termfinale.assessment import bind_prompt
        from termfinale.math_format import to_typst_math
        from termfinale.quantities import quantity

        # 1. Standard EE unit casing (kOhm, MOhm, mOhm, Ohm)
        q_kohm = quantity(2, "kOhm")
        self.assertAlmostEqual(q_kohm.to("ohm").magnitude, 2000.0)
        self.assertAlmostEqual(quantity(1, "MOhm").to("kohm").magnitude, 1000.0)

        # 2. bind_prompt must NOT false-positive on LaTeX nested braces `}}` like $U_{\text{oc}}$
        rendered = bind_prompt(
            r"已知 $U_{\text{oc}} = {{V}}\text{ V}$，$R_{\text{eq}} = {{R}}\text{ k}\Omega$，求最大功率。",
            {"verifier": "numeric_unit", "vars": {"V": 12, "R": 3}, "formula_expr": "V**2/(4*R)"},
        )
        self.assertIn("12", rendered)
        self.assertIn(r"$U_{\text{oc}}", rendered)

        # 3. Half-open intervals, \bigcap, and display(...) top-level commas
        self.assertIsNotNone(to_typst_math(r"[a, +\infty)", allow_atom=True))
        self.assertIsNotNone(to_typst_math(r"(0, 1]", allow_atom=True))
        self.assertIn("inter.big", to_typst_math(r"\bigcap_{n=1}^{\infty} I_n", allow_atom=True))
        disp = to_typst_math(r"\frac{1}{2}, x = 3", allow_atom=True, display_style=True)
        self.assertIsNotNone(disp)
        self.assertIn('","', disp)

    def test_audit_gates_exam_example_overlap_missing_circuit_diagram_and_bare_exp(self):
        from termfinale.contracts import ProseBlock

        req, draft, source = fixture(self.root)
        pack = ensure_course_pack(draft)
        pack.discipline = "engineering"
        # 1. Relaxed narrative Body > 1600 chars (up to 3200) must validate cleanly
        long_prose = "直观理解：换路前电路唯一的作用是求出初始电容电压，求完后立刻切换到换路后的新拓扑。" * 45
        self.assertGreater(len(long_prose), 1600)
        pack.topics[0].blocks.insert(0, ProseBlock(text=long_prose))
        # 2. Exam overlapping lecture example verbatim stem triggers warning
        ex_blk = next(b for b in pack.topics[0].blocks if b.kind == "example")
        ex_blk.prompt = "已知非空有界集合 A 与 B，试证明 sup(A+B) = sup A + sup B 并说明有界性条件。"
        pack.exam[0].prompt = (
            "(1) 已知非空有界集合 A 与 B，试证明 sup(A+B) = sup A + sup B 并说明有界性条件；"
            "(2) 电路中电阻 R=3 kOhm 与电容 C=5 uF 串联，求换路后电容电压。"
        )
        pack.exam[0].steps = [
            "时间常数 tau = 3 kOhm * 5 uF = 15 ms（50 分）。",
            "代入三要素得 u_C(t) = 6 + 6 e^{-t/15} V（50 分）。",
        ]
        rep = check(req, pack, source)
        self.assertTrue(any("与讲义例题" in w and "高度重合" in w for w in rep["warnings"]), rep["warnings"])
        self.assertTrue(any("工科电路考题但缺少电路图" in w for w in rep["warnings"]), rep["warnings"])
        self.assertTrue(any("未标量纲的指数时间常数" in w for w in rep["warnings"]), rep["warnings"])
