"""Regression tests for the audit candidate, including delivery failures."""

import json
import os
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import pdfplumber
from pydantic import ValidationError
from test_pipeline import fixture
from termfinale.audit import check
from termfinale.cli import execute, save
from termfinale.contracts import CoursePack, TimelineEvent, ensure_course_pack
from termfinale.interactive_export import _build_payload
from termfinale.outputs import new_file
from termfinale.pack_tools import merge_course_packs
from termfinale.publication import compile_publication
from termfinale.session_sync import sync_review_session
from termfinale.verifiers import verify_assessment, grade_submission


class Candidate(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.req, draft, self.source = fixture(self.root)
        self.pack = ensure_course_pack(draft)

    def audit(self):
        return check(self.req, self.pack, self.source)

    def cli(self, action, out, *flags):
        prof, pack = self.root / "profile.json", self.root / "pack.json"
        prof.write_text(self.req.model_dump_json(), encoding="utf-8")
        pack.write_text(self.pack.model_dump_json(), encoding="utf-8")
        return execute(
            [
                action,
                str(prof),
                str(pack),
                str(self.root / "sample.docx"),
                "--out",
                str(out),
                *flags,
            ]
        )

    def test_file_failure_collision_and_link(self):
        path = self.root / "result.json"
        with self.assertRaises(OSError):
            with new_file(path) as temp:
                temp.write_bytes(b"partial")
                raise OSError("interrupted")
        self.assertFalse(path.exists())
        with self.assertRaises(FileExistsError):
            with new_file(path) as temp:
                temp.write_bytes(b"second")
                path.write_bytes(b"first")
        with self.assertRaises(FileExistsError):
            save(path, {"data": 1})
        self.assertEqual(path.read_bytes(), b"first")
        if os.name != "nt":
            link = self.root / "link"
            link.symlink_to(self.root / "absent")
            with self.assertRaises(FileExistsError):
                save(link, {})
            self.assertFalse(link.exists())

    def test_exam_targets_and_ranking(self):
        report = self.audit()
        self.assertEqual(
            report["exam_summary"], dict(questions=1, points=20, minutes=20)
        )
        self.assertTrue(any("20 分" in w for w in report["warnings"]))
        self.assertTrue(any("道题" in w for w in report["warnings"]))
        self.assertNotIn("posterior_mastery", json.dumps(report))
        self.assertEqual(
            report["course"]["topics"][0]["diagnostic_basis"], "no_direct_marks"
        )
        self.req.courses[0].exam_points = 25
        self.req.courses[0].mock_minutes = 30
        bad = self.audit()
        self.assertFalse(bad["ok"])
        self.assertIn("时长", str(bad["errors"]))
        self.assertIn("总分", str(bad["errors"]))

    def test_no_silent_partial_merges(self):
        other = self.pack.model_copy(deep=True)
        other.topics[0].topic = "第二节"
        other.drills[0].id = "new-drill"
        other.exam[0].id = "new-exam"
        other.attribution = "第二来源"
        self.pack.references = [str(i) for i in range(20)]
        other.references = ["尾部出处"]
        with self.assertRaises(ValidationError):
            merge_course_packs([self.pack, other])
        other.references = []
        other.duration += 1
        with self.assertRaisesRegex(ValueError, "时长"):
            merge_course_packs([self.pack, other])
        other.duration -= 1
        other.drills[0].id = "new-exam"
        with self.assertRaisesRegex(ValueError, "题号"):
            merge_course_packs([self.pack, other])
        other.drills[0].id = "unique"
        self.pack.references = ["共同出处", "第一来源"]
        other.references = ["共同出处", "第二来源"]
        merged, _ = merge_course_packs([self.pack, other])
        self.assertIn("第二来源", merged.attribution)
        self.assertIn(self.pack.attribution, merged.attribution)
        self.assertEqual(merged.references, ["共同出处", "第一来源", "第二来源"])
        self.assertEqual(merged.topics[1].refs, other.topics[0].refs)

    def test_session_without_as_of_and_replay(self):
        event = dict(
            topic="幂法则", card="stable", rating=3, at="2026-12-13T00:20:00+08:00"
        )
        session = dict(course="数学", fsrs_reviews=[event])
        updated, summary = sync_review_session(self.req, session)
        self.assertEqual(summary["applied_reviews"], 1)
        self.assertEqual(updated.as_of.isoformat(), "2026-12-13")
        self.assertIsNone(self.req.as_of)
        self.assertEqual(sync_review_session(updated, session)[1]["applied_reviews"], 0)
        for invalid in (dict(at=None), dict(at="2026-12-13"), dict(rating=True)):
            with self.assertRaises(ValueError):
                sync_review_session(
                    self.req, dict(session, fsrs_reviews=[dict(event, **invalid)])
                )

    def test_exact_decimal_and_unit_scale(self):
        bad = verify_assessment(
            dict(verifier="sympy_algebra", lhs="x/3"), "0.3333333333333333*x"
        )
        self.assertEqual(bad["status"], "wrong")
        with self.assertRaises(ValueError):
            verify_assessment(dict(verifier="sympy_algebra", lhs="x/0"), "x")
        calc = verify_assessment(
            dict(
                verifier="numeric_unit",
                formula_expr="v/r",
                vars=dict(v=12, r=4),
                var_units=dict(v="V", r="kΩ"),
                expected_unit="mA",
            ),
            "3 mA",
        )
        self.assertTrue(grade_submission(calc, "3000 μA"))
        self.assertFalse(grade_submission(calc, "3 MA"))

    def test_richness_and_grounding(self):
        tm = self.pack.topics[0]
        tm.pitfalls = ["忽略零点", "混淆斜率与纵坐标"]
        tm.key_points = ["定义", "前提", "切线近似的边界"]
        tm.summary = "只知道某点连续无法保证该点可导。"
        example = next(b for b in tm.blocks if b.kind == "example")
        example.steps += [f"推导第{i}行保留前一步的常数。" for i in range(15)]
        self.pack = CoursePack.model_validate_json(self.pack.model_dump_json())
        report = self.audit()
        self.assertTrue(report["ok"], report["errors"])
        section = compile_publication(self.pack, report).chapters[0].sections[0]
        self.assertEqual(section.key_points, tm.key_points)
        self.assertEqual(section.pitfalls, tm.pitfalls)
        self.assertEqual(
            next(b for b in section.blocks if b.kind == "example").explanation.steps,
            example.steps,
        )
        self.pack.topics[0].refs[0].quote = "invisible fabricated evidence"
        self.assertFalse(self.audit()["ok"])
        with self.assertRaises(ValidationError):
            TimelineEvent(date="日期", title="长" * 25)

    def test_multiline_answer_and_comparison(self):
        q = self.pack.exam[0]
        q.question_type = "code"
        q.answer = "def f():\n    return 4"
        q.verification = None
        from termfinale.contracts import ComparisonBlock

        self.pack.topics[0].blocks.append(
            ComparisonBlock(
                title="对照",
                headers=["A", "B"],
                rows=[[str(i), f"参照项{i}"] for i in range(8)],
            )
        )
        report = self.audit()
        self.assertTrue(report["ok"], report["errors"])
        ir = compile_publication(self.pack, report)
        self.assertEqual(ir.exam_sections[0].questions[0].answer.value, q.answer)
        data = _build_payload(self.pack, report)
        self.assertTrue(any("参照项7" in c["back"] for c in data["cards"]))

    def test_lecture_escapes_code_and_preserves_anchors(self):
        from termfinale.contracts import BlockEvidence, CodeListingBlock

        topic = self.pack.topics[0]
        topic.scaffold = "先修讲解"
        topic.extension = "另证与推广"
        topic.blocks.append(CodeListingBlock(
            title="转义测试", language="text", source="</code><script>alert(1)</script>"
        ))
        topic.anchors = [BlockEvidence(block=0, refs=[0], basis="derivation")]
        page = self.root / "read.html"
        self.cli("web", page)
        lecture = page.read_text(encoding="utf8").split('id="tab-lecture"', 1)[1].split("</section>", 1)[0]
        self.assertNotIn("<script>", lecture)
        for text in ("&lt;script&gt;", topic.scaffold, topic.extension, "推导 · 来源 1",
                     topic.refs[0].unit, "sample.docx", "<msup>"):
            self.assertIn(text, lecture)

    def test_truncated_source_is_visible_in_brief_checks(self):
        from termfinale.documents import ingest

        path = self.root / "extra.txt"
        path.write_text("甲" * 60001, encoding="utf8")
        unit = ingest([path]).units[0]
        self.assertIn("truncated", unit.flags)
        self.assertEqual(unit.state, "review")
        profile = self.root / "profile.json"
        pack = self.root / "pack.json"
        profile.write_text(self.req.model_dump_json(), encoding="utf8")
        pack.write_text(self.pack.model_dump_json(), encoding="utf8")
        result = execute(["check", str(profile), str(pack), str(self.root / "sample.docx"),
                          str(path), "--brief"])
        self.assertTrue(any("extra.txt L1 仅索引前 60000" in w for w in result["warnings"]))

    def test_local_skill_bridge(self):
        root = Path(__file__).resolve().parents[1]
        skill = root / "adapters" / "termfinale" / "SKILL.md"
        import subprocess
        import sys

        archive = self.root / "local.zip"
        subprocess.run([sys.executable, root / "adapters/build_skill.py", archive], check=True,
                       capture_output=True)
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(z.namelist(), ["termfinale/SKILL.md"])
            self.assertEqual(z.read(z.namelist()[0]), skill.read_bytes())
        text = skill.read_text(encoding="utf8")
        self.assertTrue(text.startswith("---\nname: termfinale\ndescription: "))
        self.assertIn(".agents/skills/termfinale/SKILL.md", text)
        for path in ("references/workflow.md", "scripts/tf", "scripts/tf.cmd"):
            self.assertIn(path, text)
            self.assertTrue((root / "termfinale" / path).is_file())

    @unittest.skipUnless(shutil.which("typst"), "Typst required")
    def test_prime_and_scoring_notes_reach_print(self):
        from termfinale.contracts import MathFormulaBlock
        from termfinale.math_format import to_typst_math

        expr = "f'(a) = lim_(h -> 0) (f(a+h)-f(a))/h"
        self.assertIsNotNone(to_typst_math(expr))
        self.assertEqual(to_typst_math(expr), to_typst_math(expr.replace("'", "′")))
        for invalid in ("f'(a) = #read(x)", "x = 'abc'", "f'(a) = x;"):
            self.assertIsNone(to_typst_math(invalid))
        self.pack.topics[0].blocks.append(MathFormulaBlock(expression=expr))
        drill = self.pack.drills[0]
        drill.steps[0] += "（3 分）"
        drill.rubric_note = "允许等价的差商解法。"
        dest = self.root / "scoring"
        self.cli("export", dest)
        doc = json.loads((dest / "publication.json").read_text(encoding="utf8"))
        blocks = doc["chapters"][0]["sections"][0]["blocks"]
        self.assertTrue(next(b for b in blocks if b.get("display_text") == expr)["expr_id"])
        with pdfplumber.open(dest / "cram.pdf") as pdf:
            text = "".join(page.extract_text() for page in pdf.pages).replace(" ", "")
        self.assertIn("3分", text)
        self.assertIn(drill.rubric_note, text)

    def test_web_and_anki_math(self):
        page = self.root / "study.html"
        self.cli("web", page)
        raw = page.read_text(encoding="utf-8")
        data, _ = json.JSONDecoder().raw_decode(raw.split("const DATA = ", 1)[1])
        self.assertEqual(
            [(q["slot"], q["number"]) for q in data["questions"]],
            [("drill", 1), ("exam", 1)],
        )
        for q in data["questions"]:
            self.assertIn("<msup>", q["media_html"])
            self.assertNotIn("quad", q["prompt"])
        with self.assertRaises(FileExistsError):
            self.cli("web", page)
        self.assertEqual(raw, page.read_text(encoding="utf-8"))
        deck = self.root / "deck.apkg"
        count = self.cli("anki", deck)["cards"]
        with zipfile.ZipFile(deck) as z:
            self.assertIsNone(z.testzip())
            database = z.extract("collection.anki2", self.root)
        db = sqlite3.connect(database)
        try:
            self.assertEqual(db.execute("pragma integrity_check").fetchone()[0], "ok")
            self.assertEqual(
                db.execute("select count(distinct guid) from notes").fetchone()[0],
                count,
            )
            self.assertEqual(
                db.execute("select count(*) from cards").fetchone()[0], count
            )
            self.assertEqual(
                db.execute(
                    "select count(*) from notes where flds like '%<msup>%'"
                ).fetchone()[0],
                2,
            )
        finally:
            db.close()

    def test_disallow_untrusted_execution(self):
        from termfinale.contracts import VerificationSpec

        self.pack.exam[0].verification = VerificationSpec(verifier="code_test")
        with (
            patch.dict(os.environ, TERMFINALE_TRUSTED_CODE=""),
            self.assertRaisesRegex(ValueError, "拒绝执行"),
        ):
            self.cli("web", self.root / "x.html")

    @unittest.skipUnless(shutil.which("typst"), "Typst required")
    def test_bundle_rollback_glyphs_and_content(self):
        dest = self.root / "print"
        topic = self.pack.topics[0]
        topic.summary = "讲解始端"
        topic.key_points = ["第一条", "第二条", "第三条保留到末尾"]
        topic.pitfalls = ["首项", "次项须复核"]
        with patch(
            "termfinale.interactive_export.export_interactive_html",
            side_effect=OSError("disk full"),
        ):
            with self.assertRaisesRegex(OSError, "disk full"):
                self.cli("export", dest, "--all-outputs")
        self.assertFalse(dest.exists())
        report = self.cli("export", dest, "--all-outputs")
        self.assertGreater(
            report["output"]["lecture"]["fonts"]["checked_cjk_font_glyphs"], 0
        )
        with pdfplumber.open(dest / "lecture.pdf") as doc:
            text = "".join(page.extract_text() for page in doc.pages)
        for phrase in (topic.summary, topic.key_points[-1], topic.pitfalls[-1]):
            self.assertIn(phrase, text)
        from termfinale.glyphs import inspect_glyphs

        with patch("termfinale.glyphs._subset", return_value=lambda _: None):
            with self.assertRaisesRegex(ValueError, "缺字"):
                inspect_glyphs(dest / "lecture.pdf")

    @unittest.skipUnless(shutil.which("typst"), "Typst required")
    def test_full_course_content_survives_export(self):
        from termfinale.contracts import (
            ComparisonBlock,
            DiagramTeachingBlock,
            ProseBlock,
        )

        topic = self.pack.topics[0]
        tail = "推导末尾保留"
        topic.blocks.insert(
            0, ProseBlock(text="条件成立时应逐项代入并核对数量。" * 70 + tail)
        )
        example = next(b for b in topic.blocks if b.kind == "example")
        second = example.model_copy(deep=True)
        second.title = "第二例独立推导"
        second.prompt = "说明在另一位置求切线斜率的步骤。"
        second.verification = None
        second.answer = "先求导，再求指定位置的值。"
        topic.blocks.append(second)
        for level in (2, 3):
            item = self.pack.drills[0].model_copy(deep=True)
            item.id = f"level-{level}"
            item.level = level
            item.prompt = f"给出第{level}级练习的理由。"
            item.answer = "写出前提，并说明改变条件后结果为何改变。"
            item.verification = None
            self.pack.drills.append(item)
        topic.blocks.append(
            ComparisonBlock(
                title="方法比较",
                headers=["方法", "适用条件"],
                rows=[[f"方法{i}", f"末行条件{i}"] for i in range(1, 21)],
            )
        )
        events = [
            dict(
                date="甲" * 17 + str(i),
                title="乙" * 23 + str(i),
                detail="丙" * 33 + f"终{i}点",
            )
            for i in range(8)
        ]
        topic.blocks.append(
            DiagramTeachingBlock.model_validate(
                {"spec": {"kind": "timeline", "events": events, "caption": "演进过程"}}
            )
        )
        q = self.pack.exam[0]
        q.question_type = "code"
        q.answer = "def f():\n    return 4"
        q.verification = None

        dest = self.root / "complete"
        self.cli("export", dest, "--all-outputs")
        doc = json.loads((dest / "publication.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(q["level"] for q in doc["drills"]), [1, 2, 3])
        section = doc["chapters"][0]["sections"][0]
        self.assertEqual(sum(b["kind"] == "example" for b in section["blocks"]), 2)
        with pdfplumber.open(dest / "lecture.pdf") as pdf:
            text = "".join(page.extract_text() or "" for page in pdf.pages).replace(
                "\n", ""
            )
        for phrase in (tail, second.title, "末行条件20"):
            self.assertIn(phrase, text)
        data, _ = json.JSONDecoder().raw_decode(
            (dest / "study_app.html")
            .read_text(encoding="utf-8")
            .split("const DATA = ", 1)[1]
        )
        lecture = (dest / "study_app.html").read_text(encoding="utf8").split(
            'id="tab-lecture"', 1
        )[1].split("</section>", 1)[0]
        self.assertEqual(lecture.count("查看解法与答案"), 2)
        for phrase in (tail, second.title, second.steps[-1], second.answer, "末行条件20",
                       events[-1]["detail"]):
            self.assertIn(phrase, lecture)
        self.assertTrue(any("末行条件20" in card["back"] for card in data["cards"]))
        html_diagram = next(
            card["media_html"] for card in data["cards"] if card["tag"] == "图解速记"
        )
        for event in events:
            for label in event.values():
                self.assertIn(label, html_diagram)
                self.assertIn(label, text)
        self.assertEqual(
            doc["exam_sections"][0]["questions"][0]["answer"]["value"], q.answer
        )
        with pdfplumber.open(dest / "answers.pdf") as pdf:
            lines = [line for page in pdf.pages for line in page.extract_text_lines()]
        declaration = next(line for line in lines if line["text"] == "def f():")
        body = next(line for line in lines if line["text"] == "return 4")
        self.assertGreater(body["top"], declaration["top"])
        self.assertGreater(body["x0"] - declaration["x0"], 12)
