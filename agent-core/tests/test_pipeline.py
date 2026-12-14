import io
import shutil
import tempfile
import unittest
from pathlib import Path
from docx import Document
from pptx import Presentation
from pptx.util import Inches
from PIL import Image
from pydantic import ValidationError
from termfinale.documents import ingest
from termfinale.audit import check
from termfinale.verify import solve
from termfinale.contracts import Draft, Problem
from termfinale.profile_model import Request, SkillCheck
from termfinale.engine import plan, update
from termfinale.publish import publish
from termfinale.cli import execute


def fixture(root):
    doc = Document()
    doc.add_paragraph("Derivative of a power")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "表内内容"
    src = root / "sample.docx"
    doc.save(src)
    source = ingest([src])
    req = Request(
        courses=[{"name": "数学", "topics": [{"name": "幂法则", "kind": "计算"}]}]
    )

    def q(x):
        return dict(
            expr="x**2",
            op="derivative",
            answer=str(2 * x),
            at=x,
            formula="2*x",
            level=1,
            steps=[
                "根据幂法则，把指数二移到系数位置。",
                "指数减少一，再把给定点代入。",
            ],
        )

    lesson = dict(
        topic="幂法则",
        refs=[dict(unit=source.units[0].id, quote="Derivative of a power")],
        definition="求函数在给定点的变化率。",
        rule="幂函数指数变为系数。",
        intuition="先看斜率随位置的变化。",
        trap="指数要减一。",
        section="计算题",
        points=20,
        example=q(1),
        drill=q(2),
        exam=q(3),
    )
    return (
        req,
        Draft(
            course="数学",
            duration=20,
            title="幂法则基础",
            lessons=[lesson],
            attribution="自动测试样张",
        ),
        source,
    )


class Cases(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.r, self.d, self.s = fixture(self.root)
        self.l = self.d.lessons[0]

    def audit(self):
        return check(self.r, self.d, self.s)

    def test_docs(self):
        self.assertEqual(self.s.units[1].location, "T1")
        self.assertEqual(self.s.units[1].detail["rows"], [["表内内容"]])
        self.assertEqual(self.s.units[0].location, "¶1")

    def test_slide(self):
        deck = Presentation()
        s = deck.slides.add_slide(deck.slide_layouts[6])
        s.shapes.add_textbox(*([Inches(1)] * 4)).text = "式子 x=2"
        img = io.BytesIO()
        Image.new("RGB", (110, 100), "white").save(img, format="PNG")
        img.seek(0)
        s.shapes.add_picture(img, 0, 0)
        s.notes_slide.notes_text_frame.text = "备注要点"
        src = self.root / "a.pptx"
        deck.save(src)
        a = ingest([src, src])
        self.assertEqual(a.files[-1]["duplicate_of"], src.name)
        self.assertEqual(
            [u.kind for u in a.units], ["text", "formula", "figure", "notes"]
        )
        self.assertTrue(all(u.location == "S1" for u in a.units))

    def test_badfile(self):
        path = self.root / "bad.pdf"
        path.write_bytes(b"%bad")
        self.assertEqual(ingest([path]).units[0].state, "failed")

    def test_doc_conflicts(self):
        doc = Document()
        for k in (30, 40):
            doc.add_paragraph(f"时间：{k}")
        doc.save(self.root / "times.docx")
        self.assertEqual(len(ingest([self.root / "times.docx"]).conflicts), 1)

    def test_quote(self):
        self.l.refs[0].quote = "伪造来源"
        self.assertFalse(self.audit()["ok"])

    def test_missing(self):
        self.r.courses[0].topics.append(
            self.r.courses[0].topics[0].model_copy(update=dict(name="链式"))
        )
        self.assertEqual(self.audit()["coverage"]["missing"], ["链式"])

    def test_visual(self):
        self.s.units[0].state = "review"
        self.assertFalse(self.audit()["ok"])
        self.l.refs[0].visual_note = "对照原文已读到幂函数"
        self.assertTrue(self.audit()["ok"])

    def test_false_formula(self):
        self.l.example.formula = "2"
        result = self.audit()
        self.assertTrue(result["checked"]["0-example"]["answer_ok"])
        self.assertFalse(result["ok"])

    def test_wrong_answer(self):
        self.l.exam.answer = "999"
        self.assertFalse(self.audit()["ok"])

    def test_badmath(self):
        for expr in (
            "1/0",
            "2**1000",
            "__import__('os')",
            "(x-1)/(x-1)",
            "x//3",
            "x**(2**6)",
            "x+y",
            "x**-1",
        ):
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                solve(self.l.example.model_copy(update={"expr": expr}))

    def test_implicit(self):
        q = Problem(
            op="implicit",
            expr="x**2+y**2-25",
            at=3,
            y=4,
            formula="-x/y",
            answer="-3/4",
            steps=["先求导", "再代入"],
            level=1,
        )
        self.assertEqual(solve(q)["status"], "verified")
        for at, y in ((5, 0), (3, 3)):
            with self.assertRaises(ValueError):
                solve(q.model_copy(update={"at": at, "y": y}))

    def test_manual(self):
        self.l.exam = Problem(
            op="open",
            expr="说明幂法则的适用条件",
            answer="考查可导性",
            steps=self.l.exam.steps,
            level=1,
        )
        self.assertEqual(self.audit()["checked"]["0-exam"]["status"], "manual")

    def test_language(self):
        for sentence in ("作为一个AI，我不能回答", "仅供参考", "请自行查阅"):
            self.l.intuition = sentence
            self.assertFalse(self.audit()["ok"])

    def test_process(self):
        self.l.exam.steps.append("故答案 9")
        self.assertFalse(self.audit()["ok"])

    def test_style(self):
        first = self.audit()
        for style in ("温柔陪伴型", "学术严谨型", "直观启发型", "考试强化型"):
            self.r.student.style = style
            self.assertEqual(plan(self.r)["courses"][0], first["course"])
            self.assertEqual(self.audit()["checked"], first["checked"])

    def test_update(self):
        self.r.courses[0].note = "每天60分钟，三天，老师重点强调了第三章"
        self.r.courses[0].topics[0].chapter = 3
        self.r.courses[0].topics[0].self_rating = 95
        new = update(
            self.r, "数学", "幂法则", SkillCheck(kind="诊断", correct=1, total=5)
        )
        topic = plan(new)["courses"][0]["topics"][0]
        self.assertEqual((topic["priority"], topic["mastery"]), (4, "薄弱"))
        self.assertEqual(plan(new)["total_minutes"], 180)

    def test_invalid(self):
        with self.assertRaises(ValidationError):
            SkillCheck(kind="练习", correct=6, total=4)
        path = self.root / "duplicate.json"
        path.write_text('{"a":1,"a":2}')
        with self.assertRaises(ValueError):
            execute(["plan", str(path)])

    @unittest.skipUnless(shutil.which("typst"), "Typst required")
    def test_publish(self):
        self.l.trap = '#read("secrets")'
        out = self.root / "pdf"
        self.assertEqual(len(publish(out, self.d, self.audit())), 4)
        self.assertEqual(ingest([out / "exam.pdf"]).units[0].location, "P1")
        with self.assertRaises(ValueError):
            publish(out, self.d, self.audit())
