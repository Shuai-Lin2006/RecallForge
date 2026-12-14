"""Cross-check the offline learner experience against the checked course."""

import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_pipeline import fixture
from termfinale.contracts import VerificationSpec, ensure_course_pack
from termfinale.audit import check
from termfinale.cli import execute
from termfinale.feedback import session_answers
from termfinale.interactive_export import (
    _build_payload,
    _safe_json_for_script,
    export_interactive_html,
)
from termfinale.retrieval import search, _concept_tags
from termfinale.verifiers import grade_submission, verify_assessment
from termfinale.session_sync import sync_review_session


class StudyIntegrity(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.req, draft, self.source = fixture(self.root)
        self.pack = ensure_course_pack(draft)

    def test_only_applied_reviews_set_date(self):
        a = dict(topic="幂法则", card="c", rating=3, at="2026-12-14T00:01:00+08:00")
        b = dict(a, at="2026-12-15T01:00:00+08:00")
        invalid = dict(a, topic="不存在", at="2030-01-01T00:00:00+08:00")
        session = dict(course="数学", fsrs_reviews=[invalid, b, a])
        updated, info = sync_review_session(self.req, session)
        self.assertEqual(updated.as_of.isoformat(), "2026-12-15")
        self.assertEqual(info["applied_reviews"], 2)
        self.assertEqual(len(info["skipped_reviews"]), 1)
        self.assertIsNone(self.req.as_of)
        self.assertEqual(sync_review_session(updated, session)[1]["applied_reviews"], 0)
        with self.assertRaisesRegex(ValueError, "as_of"):
            sync_review_session(
                updated,
                dict(
                    course="数学",
                    fsrs_reviews=[dict(a, at="2026-12-16T00:00:00+08:00")],
                ),
            )

    def test_ratings_distinguish_replay_conflict_and_older(self):
        event = dict(
            topic="幂法则", card="one", rating=3, at="2026-12-14T00:01:00+08:00"
        )

        def sync(req, *events):
            return sync_review_session(
                req, dict(course="数学", fsrs_reviews=list(events))
            )

        updated, _ = sync(self.req, event)
        replay = dict(event, at="2026-12-13T16:01:00Z")
        prior = dict(event, at="2026-12-13T15:59:00Z")
        repeated, report = sync(updated, replay, prior)
        self.assertEqual(repeated, updated)
        self.assertEqual(report["applied_reviews"], 0)
        reasons = [r["reason"] for r in report["skipped_reviews"]]
        self.assertIn("已同步", reasons)
        self.assertTrue(any("未导入" in r for r in reasons))
        with self.assertRaisesRegex(ValueError, "冲突评级"):
            sync(self.req, event, dict(replay, rating=1))
        self.assertFalse(self.req.courses[0].topics[0].cards)

    def test_exported_answers_bound_to_checked_pack(self):
        self.pack.instructions = ["保留计算步骤。"]
        self.pack.exam[0].verification = VerificationSpec(
            verifier="manual_rubric", required_points=["指数", "代入"]
        )
        page = self.root / "study.html"
        report = export_interactive_html(self.req, self.pack, self.source, page)
        self.assertTrue(report["ok"], report.get("errors"))
        raw = page.read_text()
        data, _ = json.JSONDecoder().raw_decode(raw.split("const DATA = ", 1)[1])
        self.assertEqual(data["instructions"], self.pack.instructions)
        self.assertIn("sample.docx", data["questions"][0]["sources"][0])
        profile = self.root / "profile.json"
        profile.write_text(self.req.model_dump_json())
        pack = self.root / "pack.json"
        pack.write_text(self.pack.model_dump_json())
        session = dict(
            format="termfinale.review.v1",
            course=data["course"],
            pack_sha256=data["pack_sha256"],
            answers={"0-drill": "4", "0-exam": "两行\n证明"},
            wrong_items=[dict(id="0-drill", expected="0")],
        )
        replies = self.root / "session.json"
        replies.write_text(json.dumps(session))
        args = [
            "grade",
            str(profile),
            str(pack),
            str(self.root / "sample.docx"),
            "--responses",
            str(replies),
            "--out",
        ]
        scores = execute(args + [str(self.root / "graded.json")])
        self.assertEqual(scores["manual_review_ids"], ["0-exam"])
        self.assertTrue(scores["items"]["0-drill"]["correct"])
        self.assertEqual(scores["plan"]["courses"][0]["topics"][0]["observed"], [1, 1])
        report = check(self.req, self.pack, self.source)
        for answers in (
            {"0-example": "2"},
            {"oops": "2"},
            {"0-exam": "人工"},
            {"0-drill": False},
        ):
            with self.assertRaises(ValueError):
                session_answers(dict(session, answers=answers), self.pack, report)
        self.pack.drills[0].prompt = "请对新问题给出数值。"
        pack.write_text(self.pack.model_dump_json())
        wrong = self.root / "wrong.json"
        with self.assertRaisesRegex(ValueError, "课程包不一致"):
            execute(args + [str(wrong)])
        self.assertFalse(wrong.exists())

    def test_reimport_does_not_evict_earlier_results(self):
        from termfinale.assessment import coursepack_digest

        for name, model in (("profile", self.req), ("pack", self.pack)):
            (self.root / f"{name}.json").write_text(model.model_dump_json())
        source = self.root / "sample.docx"
        responses = self.root / "responses.json"
        snapshot = dict(
            format="termfinale.review.v1", course=self.pack.course,
            pack_sha256=coursepack_digest(self.pack), answers={"0-drill": "4"},
        )

        def submit(name, data, previous):
            responses.write_text(json.dumps(data))
            out = self.root / f"{name}.json"
            report = execute([
                "grade", str(previous), str(self.root / "pack.json"), str(source),
                "--responses", str(responses), "--out", str(out),
            ])
            return out, report

        first, original = submit("first", snapshot, self.root / "profile.json")
        again, repeated = submit("again", snapshot, first)
        self.assertEqual(first.read_bytes(), again.read_bytes())
        self.assertTrue(original["items"]["0-drill"]["applied_to_plan"])
        self.assertFalse(repeated["items"]["0-drill"]["applied_to_plan"])
        self.assertEqual(repeated["unchanged_topics"], ["幂法则"])
        snapshot["answers"]["0-drill"] = "3"
        changed, revised = submit("changed", snapshot, again)
        self.assertTrue(revised["items"]["0-drill"]["applied_to_plan"])
        self.assertFalse(revised["items"]["0-drill"]["correct"])
        _, explicit = submit("retake", snapshot["answers"], changed)
        self.assertTrue(explicit["items"]["0-drill"]["applied_to_plan"])

    def test_choice_control_and_key_must_agree(self):
        q = self.pack.drills[0]
        q.question_type = "choice"
        q.options = ["一", "二"]
        q.answer = "A,B"
        q.verification = VerificationSpec(verifier="objective_key", kind="multi_choice")
        self.assertIn(
            "题型与答案键", str(check(self.req, self.pack, self.source)["errors"])
        )

    def test_concept_boundaries_and_excerpt(self):
        self.assertFalse(_concept_tags("GDP mirror octagon"))
        self.assertTrue(_concept_tags("ＤＰ算法") & _concept_tags("动态规划"))
        self.source.units[0].raw = "GDP " + "背景" * 120 + "DP算法"
        for query, kind in [("动态规划", "concept"), ("DP", "substring")]:
            hit = search(self.source, query)["hits"][0]
            self.assertEqual(hit["match"], kind)
            self.assertIn("DP算法", hit["excerpt"])

    def test_stats_small_spread_at_large_offset(self):
        for op, value in [
            ("variance", 1),
            ("std", 1),
            ("sample_variance", 2),
            ("sample_std", math.sqrt(2)),
        ]:
            for base in [10**16, 1e16]:
                result = verify_assessment(
                    dict(
                        verifier="stats_prob",
                        stats_op=op,
                        data=[base, base + 2],
                        rel_tol=1e-16,
                    ),
                    str(value),
                )
                self.assertEqual(result["status"], "verified")
                self.assertTrue(grade_submission(result, result["expected"]))
                self.assertFalse(grade_submission(result, str(value * 2)))

    def test_web_grading_hints(self):
        volts = dict(
            verifier="numeric_unit",
            formula_expr="a/b",
            vars={"a": 1, "b": 3},
            expected_unit="V",
            rel_tol=1e-9,
        )
        result = verify_assessment(volts, "1/3 V")
        self.assertTrue(grade_submission(result, result["expected"]))
        self.assertFalse(grade_submission(result, "0.333333 V"))
        count = math.comb(100, 50)
        original = self.pack.drills[0]
        for key, answer, spec in [
            ("volts", "1/3 V", volts),
            (
                "alias",
                "O(n log n)",
                dict(
                    verifier="objective_key", kind="exact_match", accepted=["O(nlogn)"]
                ),
            ),
            ("truth", "正确", dict(verifier="objective_key", kind="true_false")),
            (
                "count",
                str(count),
                dict(
                    verifier="stats_prob",
                    stats_op="combination",
                    params={"n": 100, "k": 50},
                ),
            ),
        ]:
            item = original.model_copy(deep=True)
            item.id = key
            item.prompt = f"请核对该题并作答 {key}"
            item.answer = answer
            item.verification = VerificationSpec(**spec)
            self.pack.drills.append(item)
        page = self.root / "study.html"
        report = export_interactive_html(self.req, self.pack, self.source, page)
        self.assertTrue(report["ok"], report.get("errors"))
        # Same pack, old display precision. The saved answers must still be found.

        old = check(self.req, self.pack, self.source)
        old["checked"]["volts"]["expected"] = "0.333333 V"
        old_payload = _build_payload(self.pack, old)
        digest = hashlib.sha256(_safe_json_for_script(old_payload).encode()).hexdigest()
        raw = page.read_text(encoding="utf-8")
        self.assertIn(f"termfinale-v1-{digest}", raw)
        data, _ = json.JSONDecoder().raw_decode(raw.split("const DATA = ", 1)[1])
        questions = {q["id"]: q for q in data["questions"]}
        self.assertIn("o(nlogn)", questions["alias"]["accepted"])
        self.assertEqual(questions["count"]["expected"], str(count))
        self.assertTrue(questions["count"]["count"])
        if not shutil.which("node"):
            return
        cases = [
            ("volts", questions["volts"]["expected"], True),
            ("volts", "0.333333 V", False),
            ("volts", "3.333333333333333e2 mV", True),
            ("volts", "1.0/3 V", False),
            ("volts", "1/3 A", False),
            ("alias", "O(nlogn)", True),
            ("alias", "o(n   LOG n)", True),
            ("alias", "O(n)", False),
            ("truth", "是", True),
            ("truth", "否", False),
            ("count", str(count - 1), False),
            ("count", f"{count * 2}/2", True),
            ("count", "1/0", False),
            (original.id, "8／2", True),
            (original.id, "4.00000000000000001", False),
        ]
        js = raw[raw.index("function parseQty") : raw.index("const labels =")]
        code = (
            js
            + """
const [questions, cases] = JSON.parse(require('fs').readFileSync(0,'utf8'));
for (const [id,value,want] of cases) {
  if (isEquivalentAnswer(value,questions[id]) !== want) throw Error(id+' '+value);
}
"""
        )
        subprocess.run(
            ["node", "-e", code],
            input=json.dumps([questions, cases]),
            text=True,
            check=True,
            timeout=10,
        )
