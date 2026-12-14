"""RC2 grading boundaries, traceability and teaching choices."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from pydantic import ValidationError
from test_pipeline import fixture
from termfinale.assets import AssetRecord
from termfinale.audit import check
from termfinale.contracts import AssessmentItem, VerificationSpec, ensure_course_pack
from termfinale.feedback import grade
from termfinale.publication import compile_publication
from termfinale.verifiers import verify_assessment, grade_submission


class EditorialTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.profile, draft, self.source = fixture(Path(work.name))
        self.pack = ensure_course_pack(draft)

    def report(self):
        return check(self.profile, self.pack, self.source)

    def test_repetition_never_yields_computational_credit(self):
        for spec, answer in [
            (dict(verifier="numeric_unit", formula_expr="5"), "5"),
            (dict(verifier="numeric_unit", formula_expr="k", vars={"k": 5}), "5"),
            (dict(verifier="sympy_algebra", lhs="x−1"), "x-1"),
        ]:
            r = verify_assessment(spec, answer, "", [])
            self.assertEqual(r["status"], "manual")
            with self.assertRaises(ValueError):
                grade_submission(r, answer)

    def test_grading_only_trusts_verified_exercises(self):
        q = self.pack.exam[0]
        q.verification = VerificationSpec(verifier="objective_key", kind="choice")
        q.question_type = "choice"
        q.options = ["A项", "B项"]
        q.answer = "A"
        audit = self.report()
        self.assertTrue(audit["ok"], audit["errors"])
        self.assertIn(q.id, audit["review_queue"]["unproved_answers"])
        req, score = grade(self.profile, self.pack, audit, {q.id: "A"})
        self.assertFalse(score["items"][q.id]["applied_to_plan"])
        self.assertEqual(req, self.profile)
        for bad in ({"0-example": "2"}, {q.id: "  "}):
            with self.assertRaises(ValueError):
                grade(self.profile, self.pack, audit, bad)

    def test_choice_keys_are_not_arbitrary_text(self):
        spec = dict(verifier="objective_key", kind="multi_choice")
        for key in ["A2", "A$B", "AA", "ABC"]:
            self.assertEqual(
                verify_assessment(spec, key, "", ["甲", "乙"])["status"], "wrong"
            )
        result = verify_assessment(spec, "B、A", "", ["甲", "乙"])
        self.assertTrue(grade_submission(result, "AB"))
        self.assertFalse(grade_submission(result, "A+2B"))

    def test_image_from_other_location_rejected(self):
        u = self.source.units[0]
        self.source.assets.append(
            AssetRecord(
                id="img",
                sha256="2" * 64,
                source_file=u.file,
                source_sha256=u.sha256,
                source_location="wrong-page",
                unit_id=u.id,
                origin="docx_picture",
                width=30,
                height=30,
            )
        )
        self.pack.topics[0].refs[0].asset_id = "img"
        self.assertIn("图片与引用原页不符", str(self.report()["errors"]))

    def test_personalized_explanation_changes_without_changing_solution(self):
        c = self.profile.courses[0]
        c.goal = 92
        tm = self.pack.topics[0]
        tm.scaffold = "先找平方项的底数。"
        tm.extension = "试着把指数改成三。"
        c.weak = [tm.topic]

        def compiled(req):
            result = check(req, self.pack, self.source)
            return compile_publication(self.pack, result)

        weak = compiled(self.profile)
        self.assertIn(tm.scaffold, weak.canonical_json())
        self.assertNotIn(tm.extension, weak.canonical_json())
        updated, score = grade(self.profile, self.pack, self.report(), {"0-drill": "4"})
        self.assertTrue(score["items"]["0-drill"]["applied_to_plan"])
        harder = compiled(updated)
        self.assertNotIn(tm.scaffold, harder.canonical_json())
        self.assertIn(tm.extension, harder.canonical_json())
        self.assertEqual(weak.exam_sections, harder.exam_sections)

    def test_duplicate_and_unsafe_item_id(self):
        self.pack.exam[0].id = self.pack.drills[0].id
        self.assertIn("题号重复", str(self.report()["errors"]))
        with self.assertRaises(ValidationError):
            AssessmentItem.model_validate(
                dict(self.pack.exam[0].model_dump(), id='bad"key')
            )

    def test_unicode_math_submission(self):
        self.assertTrue(
            grade_submission(
                dict(verifier="sympy_calculus", status="verified", expected="-1/2"),
                "−1／2",
            )
        )

    def test_irrelevant_marking_never_accepted(self):
        self.pack.exam[0].points = 0
        self.assertIn("分值", str(self.report()["errors"]))

    def test_rollback_when_final_doctor_fails(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "installer", Path(__file__).resolve().parents[1] / "setup_skill.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dest = root / ".agents/skills/termfinale"
            dest.mkdir(parents=True)
            old = dest / "SKILL.md"
            old.write_text("---\nname: termfinale\n---\nremember", encoding="utf-8")
            with (
                patch.object(module.subprocess, "run"),
                patch.object(
                    module.subprocess,
                    "check_output",
                    side_effect=[b"{}", ValueError("doctor")],
                ),
            ):
                with self.assertRaisesRegex(ValueError, "doctor"):
                    module.install(root, "agents", True, True)
            self.assertTrue(old.read_text(encoding="utf-8").endswith("remember"))

    def test_asset_directory_not_overwritten(self):
        from termfinale.assets import AssetStore

        with tempfile.TemporaryDirectory() as path:
            note = Path(path) / "student.txt"
            note.write_text("retained")
            with self.assertRaises(ValueError):
                AssetStore(Path(path))
            self.assertEqual(note.read_text(), "retained")

    def test_brief_report_has_no_source_body(self):
        from termfinale.cli import execute

        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            req, draft, _ = fixture(root)
            (root / "profile.json").write_text(req.model_dump_json(), encoding="utf-8")
            (root / "pack.json").write_text(draft.model_dump_json(), encoding="utf-8")
            r = execute(
                [
                    "check",
                    str(root / "profile.json"),
                    str(root / "pack.json"),
                    str(root / "sample.docx"),
                    "--brief",
                ]
            )
            self.assertTrue(r["ok"])
            self.assertIn("review_queue", r)
            self.assertNotIn("Derivative of a power", str(r))
