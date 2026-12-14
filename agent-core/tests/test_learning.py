"""Decision and provenance checks. No installation, model calls or print packages."""

import json
import shutil
import subprocess
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError
from test_pipeline import fixture
from termfinale.assessment import propose
from termfinale.audit import check
from termfinale.cli import execute
from termfinale.contracts import TopicModule, VerificationSpec, ensure_course_pack
from termfinale.documents import Ledger
from termfinale.engine import plan
from termfinale.feedback import grade
from termfinale.profile_model import ExamSlot, Request
from termfinale.publication import compile_publication
from termfinale.retrieval import search
from termfinale.verifiers import grade_submission, verify_assessment


def profile(*topics, **opts):
    return Request(courses=[dict(name="数学", topics=list(topics), **opts)])


def evidence(signal):
    return [dict(origin="用户陈述", signal=signal, locator="课堂笔记")]


class Planning(unittest.TestCase):
    def test_cycle_or_missing(self):
        for parents in [["B"], ["A"], ["C"], ["B", "B"]]:
            with self.assertRaises(ValidationError):
                profile(
                    dict(name="A", prerequisites=parents),
                    dict(name="B", prerequisites=["A"]),
                )

    def test_dependency_closure_and_exclusion(self):
        a = dict(name="A", prerequisites=["B"], evidence=evidence("教师重点"))
        b = dict(name="B", prerequisites=["C"])
        for excluded in (False, True):
            req = profile(
                a,
                b,
                dict(name="C", evidence=evidence("排除") if excluded else []),
                dict(name="D"),
                days=1,
                weak=["A"],
            )
            req.student.daily_minutes = 12
            r = plan(req)
            tasks = r["calendar"][0]["blocks"][0]["tasks"]
            self.assertEqual(
                [x["topic"] for x in tasks], ["D"] if excluded else ["C", "B"]
            )
            self.assertEqual(sum(x["minutes"] for x in tasks), 12)
            if excluded:
                self.assertIn("先修范围", str(r["alerts"]))

    def test_visits_and_budget(self):
        for budget in (1, 4, 5, 13, 29, 60):
            req = profile(dict(name="A", prerequisites=["B"]), dict(name="B"), days=4)
            req.student.daily_minutes = budget
            r = plan(req)
            used = Counter()
            for day in r["calendar"]:
                tasks = day["blocks"][0]["tasks"]
                self.assertEqual(sum(t["minutes"] for t in tasks), budget)
                for t in tasks:
                    self.assertGreater(t["minutes"], 0)
                    used[t["topic"]] += t["minutes"]
            for row in r["courses"][0]["topics"]:
                self.assertEqual(used[row["topic"]], row["minutes"])
                if budget == 60:
                    self.assertEqual(row["study_days"], [1, 2, 3, 4])

    def test_small_daily_budget_rotation(self):
        req = Request(
            courses=[dict(name=name, days=3, topics=[dict(name="A")]) for name in "abc"]
        )
        req.student.daily_minutes = 1
        self.assertEqual([c["minutes"] for c in plan(req)["courses"]], [1, 1, 1])

    def test_uncertainty_changes_decision(self):
        for k, n, state in [
            (0, 1, "未知"),
            (1, 5, "薄弱"),
            (3, 3, "待巩固"),
            (10, 10, "稳固"),
        ]:
            req = profile(
                dict(name="A", results=[dict(kind="诊断", correct=k, total=n)])
            )
            row = plan(req)["courses"][0]["topics"][0]
            self.assertEqual(row["mastery"], state)
            if n == 3:
                self.assertAlmostEqual(row["wilson95"][0], 43.85, places=1)

    def test_blueprint_independent_of_weakness(self):
        req = profile(
            dict(name="A"),
            dict(name="B", evidence=evidence("考纲")),
            dict(name="C", evidence=evidence("排除")),
        )
        proposal = propose(req, "数学", [1, 2, 1], 99)
        slots = proposal["blueprint"]
        self.assertEqual([s["topic"] for s in slots], ["B", "A", "B", "A"])
        self.assertEqual(sum(s["points"] for s in slots), 99)
        self.assertEqual(sorted(s["level"] for s in slots), [1, 2, 2, 3])
        req.courses[0].weak = ["A"]
        self.assertEqual(propose(req, "数学", [1, 2, 1], 99)["blueprint"], slots)
        with self.assertRaises(ValueError):
            propose(req, "数学", [1, 2, 1], 3)


class AuditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.req, draft, self.ledger = fixture(self.root)
        self.pack = ensure_course_pack(draft)

    def report(self):
        return check(self.req, self.pack, self.ledger)

    def test_latest_answer_only_and_fresh_drill(self):
        q = self.pack.drills[0].model_copy(deep=True)
        q.id = "new"
        q.verification.at = 5
        q.answer = "10"
        self.pack.drills.append(q)
        for answer in ("999", "4", "4"):
            self.req, scores = grade(
                self.req, self.pack, self.report(), {"0-drill": answer}
            )
            self.req = Request.model_validate_json(self.req.model_dump_json())
        row = scores["plan"]["courses"][0]["topics"][0]
        self.assertEqual(row["observed"], [1, 1])
        report = self.report()
        self.assertEqual(report["next_drill"], "new")
        self.assertEqual(scores["next_drill"], "new")
        doc = compile_publication(self.pack, report)
        self.assertEqual(doc.drills[0].problem_id, "new")
        self.assertEqual(
            report["course_map"]["items"]["new"]["units"], [self.ledger.units[0].id]
        )

    def test_first_miss_rechecks_without_replaying_drill(self):
        _, scores = grade(self.req, self.pack, self.report(), {"0-drill": "0"})
        row = scores["plan"]["courses"][0]["topics"][0]
        self.assertTrue(row["recheck"])
        self.assertIn("换题复测", row["activities"])
        self.assertIsNone(scores["next_drill"])

    def test_freeze_and_mutate_blueprint(self):
        p = self.root / "profile.json"
        p.write_text(self.req.model_dump_json())
        spec = execute(
            ["blueprint", str(p), "数学", "--levels", "1", "0", "0", "--points", "20"]
        )
        self.req.courses[0].blueprint = [ExamSlot(**x) for x in spec["blueprint"]]
        self.pack.exam[0].objective = "回忆"
        self.assertTrue(self.report()["ok"])
        self.pack.exam[0].objective = "应用"
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertIsNone(report["next_drill"])
        self.assertEqual(report["blueprint"]["missing"][0]["objective"], "回忆")

    def test_parameter_binding_and_leakage(self):
        q = self.pack.exam[0]
        q.prompt = "已知距离 {{d}} 米，时间 {{t}} 秒，求平均速度。"
        q.verification = VerificationSpec(
            verifier="numeric_unit",
            formula_expr="d/t",
            vars={"d": 12, "t": 3},
            expected_unit="m/s",
        )
        q.answer = "4 m/s"
        report = self.report()
        self.assertTrue(report["ok"], report["errors"])
        self.assertIn(
            "12 米",
            compile_publication(self.pack, report).exam_sections[0].questions[0].prompt,
        )
        q.prompt = "只给距离 {{d}} 米。"
        self.assertIn("参数", str(self.report()["errors"]))
        q.prompt = "距离十二米，时间三秒，求平均速度。"
        drill = q.model_copy(deep=True)
        drill.id = "same"
        drill.prompt = "用时三秒走十二米，速度是多少？"
        self.pack.drills.append(drill)
        self.assertTrue(self.report()["review_queue"]["repeated_inputs"])
        q.objective = "应用"
        self.req.courses[0].blueprint = [
            ExamSlot(topic=q.topic, level=q.level, points=q.points, objective="应用")
        ]
        self.assertIn("复算输入重复", str(self.report()["errors"]))

    def test_discrete_counts_and_rare_events(self):
        spec = dict(
            verifier="stats_prob", stats_op="combination", params={"n": 20, "k": 10}
        )
        r = verify_assessment(spec, "184756")
        self.assertTrue(grade_submission(r, "184756"))
        self.assertFalse(grade_submission(r, "184755"))
        self.assertEqual(verify_assessment(spec, "184755")["status"], "wrong")
        rare = dict(
            verifier="stats_prob",
            stats_op="binomial_pmf",
            params={"n": 30, "k": 0, "p": 0.5},
        )
        self.assertEqual(verify_assessment(rare, "0")["status"], "wrong")

    def test_block_evidence(self):
        module = self.pack.topics[0].model_dump()
        module["anchors"] = [dict(block=0, refs=[0], basis="derivation")]
        self.pack.topics[0] = TopicModule.model_validate(module)
        info = self.report()["course_map"]["topics"]["幂法则"]["blocks"][0]
        self.assertEqual(info["declared_basis"], "derivation")
        self.assertEqual(info["units"], [self.ledger.units[0].id])
        module["anchors"][0]["refs"] = [1]
        with self.assertRaises(ValidationError):
            TopicModule.model_validate(module)

    def test_bad_computations(self):
        self.assertEqual(
            verify_assessment(dict(verifier="boolean_bitwise", expr="42"), "42")[
                "status"
            ],
            "manual",
        )
        for spec in [
            dict(verifier="boolean_bitwise", expr="x & 1", vars={"x": 1.2}),
            dict(
                verifier="stats_prob",
                stats_op="expected_value",
                data=[1, 2],
                weights=[-1, 2],
            ),
            dict(
                verifier="stats_prob", stats_op="combination", params={"n": 3.5, "k": 1}
            ),
            dict(verifier="numeric_unit", formula_expr="2+"),
        ]:
            with self.assertRaises(ValueError):
                verify_assessment(spec, "1")

    def test_search_and_fallback(self):
        u = self.ledger.units[0]
        u.raw = "导数与连续性"
        path = self.root / "ledger.json"
        path.write_text(self.ledger.model_dump_json())
        r = execute(["search", str(path), "连续性 导数"])
        if r["engine"] == "substring+fts5":
            self.assertEqual(r["hits"][0]["unit"], u.id)
        with patch("termfinale.retrieval._ranks", return_value=None):
            self.assertEqual(
                search(self.ledger, "导数")["hits"][0]["match"], "substring"
            )
        self.assertEqual(search(self.ledger, '" OR "*"')["hits"], [])

    @unittest.skipUnless(shutil.which("typst"), "Typst vector fixture")
    def test_pdf_vector_region_to_exam_and_stale_guard(self):
        src = self.root / "input.typ"
        src.write_text("Derivative of a power\n\n#rect(width: 55pt, height: 35pt)")
        pdf = src.with_suffix(".pdf")
        subprocess.run(["typst", "compile", str(src), str(pdf)], check=True, timeout=20)
        native = execute(["ingest", str(pdf)])
        region = dict(
            source_sha256=native["files"][0]["sha256"], page=1, box=[0.0, 0.0, 0.5, 0.4]
        )
        path = self.root / "regions.json"
        path.write_text(json.dumps(dict(regions=[region])))
        args = ["ingest", str(pdf), "--regions", str(path)]
        data = execute(args + ["--assets-dir", str(self.root / "assets")])
        ledger = Ledger.model_validate(data)
        a = ledger.assets[-1]
        self.assertEqual(a.origin, "pdf_crop")
        self.assertEqual(a.id, execute(args)["assets"][-1]["id"])
        self.assertEqual(ledger.units[0].id, native["units"][0]["id"])
        self.pack.topics[0].refs[0].unit = ledger.units[0].id
        for q in self.pack.exam + self.pack.drills:
            q.refs = []
        q = self.pack.exam[0]
        q.asset_ids = [a.id]
        report = check(self.req, self.pack, ledger)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(
            report["review_queue"]["figure_alignment"][0]["unit"], a.unit_id
        )
        doc = compile_publication(self.pack, report, asset_files={a.id: a.rel_path})
        self.assertEqual(doc.exam_sections[0].questions[0].figures[0].asset_id, a.id)
        pdf.write_bytes(pdf.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "原件已变更"):
            execute(args)
