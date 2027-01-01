"""Keep authored text and scores intact across the three supported study formats."""

import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import pdfplumber

from termfinale.cli import execute
from termfinale.contracts import MathFormulaBlock, VerificationSpec, ensure_course_pack
from termfinale.math_format import (
    clean_math_for_plain_display,
    tokenize_rich_text,
    render_rich_html,
    latex_to_readable_text,
    to_typst_math,
)
from test_pipeline import fixture


class RichMath(unittest.TestCase):
    def test_short_digit_fractions(self):
        for cmd in (r"\frac", r"\dfrac", r"\tfrac"):
            for args in ("12", " 1 2"):
                short = cmd + args
                full = cmd + "{1}{2}"
                self.assertEqual(to_typst_math(short), "frac(1, 2)")
                self.assertEqual(latex_to_readable_text(short), "(1)/(2)")
                self.assertEqual(render_rich_html("$"+short+"$"), render_rich_html("$"+full+"$"))
        self.assertEqual(render_rich_html(r"命令 \frac12"), r"命令 \frac12")
        self.assertEqual(latex_to_readable_text(r"\frac{12}{35}"), "(12)/(35)")

    def test_conservative_conversion(self):
        for s in (
            "true_false",
            "reg ^ 0x0F",
            "____",
            "价格 $5 至 $8",
        ):
            self.assertEqual(tokenize_rich_text(s), [("t", s)])
            self.assertEqual(clean_math_for_plain_display(s), s)
        # Invalid explicit math is lowered to readable text for rich output, never
        # left as raw $...$ / LaTeX that would abort PDF export. Plain display
        # remains conservative for these malformed fragments.
        for s in ("$x^$", r"$\unknown{x}$"):
            runs = tokenize_rich_text(s)
            self.assertEqual([kind for kind, _ in runs], ["t"])
            text = "".join(value for _, value in runs)
            self.assertNotIn("$", text)
            self.assertNotIn("\\", text)
            self.assertEqual(clean_math_for_plain_display(s), s)
        expr = r"M-\varepsilon < x_N \le x_n \le M"
        self.assertEqual(clean_math_for_plain_display(expr), expr)
        self.assertEqual(
            clean_math_for_plain_display(expr, formula=True), "M-ε < x_N ≤ x_n ≤ M"
        )
        unknown = r"\unknown{x}"
        self.assertEqual(clean_math_for_plain_display(unknown, formula=True), unknown)
        self.assertIsNone(to_typst_math("x//y"))
        self.assertIsNone(to_typst_math("x/*y*/z"))
        self.assertEqual(clean_math_for_plain_display(r"$\frac{1}{2x}$"), "((1)/(2x))")
        self.assertIn("3", clean_math_for_plain_display(r"$\sqrt[3]{8}$"))
        self.assertIn("overline", clean_math_for_plain_display(r"$\bar{x}$"))
        self.assertIn("⊆", clean_math_for_plain_display(r"$A\subseteq B$"))
        self.assertEqual(tokenize_rich_text(r"先 $a_1$ 再 $x^2$。")[-1], ("t", "。"))

    def test_prime_products_long_formulas_and_operatorname(self):
        # Prime products (u'v) must not be mistaken for prose apostrophes.
        self.assertEqual(to_typst_math(r"u'v", allow_atom=True), "u'v")
        self.assertIsNone(to_typst_math("x = 'abc'"))
        self.assertIsNone(to_typst_math("don't", allow_atom=True))
        cases = (
            r"(u\pm v)'=u'\pm v',\qquad (uv)'=u'v+uv',"
            r"\qquad \left(\frac{u}{v}\right)'=\frac{u'v-uv'}{v^{2}}\ (v\ne0)",
            r"\frac{d^{2}y}{dx^{2}}=\frac{d}{dx}\left(\frac{dy}{dx}\right)="
            r"\frac{\frac{d}{dt}\left(\frac{dy}{dx}\right)}{\frac{dx}{dt}}="
            r"\frac{\psi''(t)\phi'(t)-\psi'(t)\phi''(t)}{[\phi'(t)]^{3}}",
            r"\frac{dV}{dt}=8000\sqrt{3}\,h\cdot\frac{dh}{dt}",
            r"\frac{dV}{dt}=28800",
        )
        for expr in cases:
            typst = to_typst_math(expr, allow_atom=True, display_style=True)
            self.assertIsNotNone(typst, expr)
            self.assertNotIn("\\", typst)
        self.assertEqual(
            to_typst_math(r"\operatorname{sin} x", allow_atom=True), 'op("sin") x'
        )
        operator = to_typst_math(r"\operatorname*{argmax}_{x} f(x)", allow_atom=True)
        self.assertIsNotNone(operator)
        self.assertIn('op("argmax")', operator)

    def test_cjk_math_text_falls_back_to_readable_text(self):
        runs = tokenize_rich_text(r"$y'=y\times(\text{右边导数})$")
        self.assertEqual([kind for kind, _ in runs], ["t"])
        text = "".join(value for _, value in runs)
        self.assertNotIn("$", text)
        self.assertNotIn("\\", text)
        self.assertIn("右边导数", text)

    def test_matrix_and_aligned_environments(self):
        cases = {
            r"\begin{pmatrix}1&0\\0&1\end{pmatrix}": 'mat(delim: "("',
            r"\begin{bmatrix}a&b\\c&d\end{bmatrix}": 'mat(delim: "["',
            r"\begin{vmatrix}a&b\\c&d\end{vmatrix}": 'mat(delim: "|"',
            r"\begin{aligned}a&=b+c\\d&=e+f\end{aligned}": "mat(delim: #none",
            r"\begin{cases}1&x>0\\0&x\le0\end{cases}": 'mat(delim: "{"',
        }
        for expr, marker in cases.items():
            converted = to_typst_math(expr, allow_atom=True, display_style=True)
            self.assertIsNotNone(converted, expr)
            self.assertIn(marker, converted)
            self.assertNotIn("\\begin", converted)
        self.assertEqual(
            clean_math_for_plain_display(
                r"$\begin{pmatrix}1&0\\0&1\end{pmatrix}$"
            ),
            "(1, 0; 0, 1)",
        )

    def test_formula_preflight_warns_before_export(self):
        from termfinale.audit import check

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            req, draft, source = fixture(root)
            pack = ensure_course_pack(draft)
            pack.topics[0].blocks.append(MathFormulaBlock(expression=r"\unknown{x}"))
            report = check(req, pack, source)
            self.assertEqual(report["errors"], [])
            self.assertTrue(
                any("公式块无法转换" in warning for warning in report["warnings"]),
                report["warnings"],
            )

    @unittest.skipUnless(shutil.which("typst"), "Typst required")
    def test_inline_math_and_scoring(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            req, draft, _ = fixture(root)
            pack = ensure_course_pack(draft)
            pack.topics[0].blocks.append(
                MathFormulaBlock(expression=r"x < y \le z", title="不等式")
            )
            q = pack.exam[0]
            q.points = 20
            q.question_type = "proof"
            q.prompt = r"设 $a_1=\frac{1}{2}$，$a_{n+1}=\frac{1}{2-a_n}$。(1) 证明每项小于 1；(2) 求极限。"
            q.steps = [
                r"由初项和递推式，归纳得 $a_n<1$。(8 分)",
                r"取倒数作差得到等差数列，故 $a_n=\frac{n}{n+1}$，再取极限。（12 分）",
            ]
            q.answer = "极限为 1。"
            q.verification = VerificationSpec(
                verifier="manual_rubric", required_points=["等差数列"]
            )
            q.rubric_note = "归纳步骤应包含初项。"
            pack.attribution = "试卷出处核对标记"
            (root / "r.json").write_text(req.model_dump_json(), encoding="utf-8")
            (root / "p.json").write_text(pack.model_dump_json(), encoding="utf-8")
            out = root / "print"
            args = [
                "export",
                str(root / "r.json"),
                str(root / "p.json"),
                str(root / "sample.docx"),
                "--all-outputs",
                "--out",
                str(out),
            ]
            report = execute(args)
            self.assertTrue(report["ok"], report.get("errors"))
            with pdfplumber.open(out / "answers.pdf") as doc:
                text = "".join(p.extract_text() for p in doc.pages).replace(" ", "")
                self.assertEqual(len(doc.pages), 1)
            for marker in (
                "累计8分",
                "累计20分",
                "极限为1",
                "归纳步骤",
                "试卷出处核对标记",
            ):
                self.assertIn(marker, text)
            self.assertNotIn(r"\frac", text)
            raw = (out / "study_app.html").read_text(encoding="utf-8")
            self.assertIn("x &lt; y ≤ z", raw)
            data, _ = json.JSONDecoder().raw_decode(raw.split("const DATA = ", 1)[1])
            self.assertIn("((1)/(2))", data["questions"][-1]["prompt"])
            with zipfile.ZipFile(out / "deck.apkg") as z:
                db = sqlite3.connect(z.extract("collection.anki2", tmp))
                try:
                    self.assertTrue(
                        any("x &lt; y ≤ z" in row[0] for row in db.execute("select flds from notes"))
                    )
                    self.assertTrue(
                        any(
                            "((1)/(2))" in row[0]
                            for row in db.execute("select flds from notes")
                        )
                    )
                finally:
                    db.close()
            # A rejected display fragment falls back to raw text, never to a blank.
            args[-1] = str(root / "fallback")
            with patch(
                "termfinale.publish.tokenize_rich_text",
                side_effect=lambda s, **kw: (
                    [("m", "notAValidMathSymbol")]
                    if "a_1=" in s
                    else tokenize_rich_text(s, **kw)
                ),
            ):
                report = execute(args)
            self.assertTrue(any("保留原文" in w for w in report["warnings"]))
            with pdfplumber.open(root / "fallback" / "exam.pdf") as doc:
                page = doc.pages[0].extract_text()
                self.assertIn("证明每项", page)
                self.assertIn("((1)/(2))", page.replace(" ", ""))

    @unittest.skipUnless(shutil.which("typst"), "Typst required")
    def test_python_exponent_answer_is_rendered_as_superscript(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            req, draft, _ = fixture(root)
            pack = ensure_course_pack(draft)
            q = pack.exam[0]
            q.question_type = "fill"
            q.points = 100
            q.prompt = "化简 x·x。"
            q.answer = "x**2"
            q.steps = ["由同底数幂相乘，指数相加。", "所以结果为 x²。（100 分）"]
            q.verification = VerificationSpec(verifier="sympy_algebra", lhs="x**2")
            (root / "r.json").write_text(req.model_dump_json(), encoding="utf-8")
            (root / "p.json").write_text(pack.model_dump_json(), encoding="utf-8")
            out = root / "print"
            report = execute(
                [
                    "export",
                    str(root / "r.json"),
                    str(root / "p.json"),
                    str(root / "sample.docx"),
                    "--all-outputs",
                    "--out",
                    str(out),
                ]
            )
            self.assertTrue(report["ok"], report.get("errors"))
            with pdfplumber.open(out / "answers.pdf") as doc:
                text = "".join(p.extract_text() or "" for p in doc.pages)
            self.assertNotIn("**", text)
            self.assertIn("x²", text.replace(" ", ""))
