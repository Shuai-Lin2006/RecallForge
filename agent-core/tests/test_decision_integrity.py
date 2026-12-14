"""Small constructed counterexamples against independent decision rules."""

import math
import unittest

from termfinale.engine import plan
from termfinale.profile_model import Request


def topic_score(n, hits, rating=10, level=3):
    marks = {f"{i:064x}": i < hits for i in range(n)}
    context = {
        key: dict(item_id=str(i), level=level, slot="drill", objective="迁移")
        for i, key in enumerate(marks)
    }
    batch = dict(kind="练习", marks=marks, correct=hits, total=n, context=context)
    topic = dict(name="T", results=[batch], self_rating=rating)
    req = Request(courses=[dict(name="M", topics=[topic])])
    return plan(req)["courses"][0]["topics"][0]


class DecisionIntegrity(unittest.TestCase):
    def test_map_monotone_and_matches_likelihood(self):
        # Same five hard transfer items, with an initially low self-rating.
        # Compare the estimator to a direct scan of the log posterior, not its derivative.
        mu = 0.65 * math.log(1 / 9)

        def log_posterior(x, k):
            logit = 1.75 * (x - 1.25)
            return (
                k * logit
                - 5 * math.log1p(math.exp(logit))
                - 0.5 * ((x - mu) / 1.1) ** 2
            )

        estimates = []
        for k in range(6):
            row = topic_score(5, k)
            theta = row["irt_theta"]
            estimates.append(theta)
            grid = (i / 100 for i in range(-300, 301))
            optimum = max(grid, key=lambda x: log_posterior(x, k))
            self.assertAlmostEqual(theta, optimum, delta=0.006)
            self.assertEqual(row["observed"], [k, 5])
        self.assertEqual(estimates, sorted(set(estimates)))

    def test_information_uses_discrimination(self):
        row = topic_score(5, 3, rating=30, level=2)
        theta = row["irt_theta"]

        def info(level):
            a = (1.25, 1.4, 1.55)[level - 1]
            b = (-0.9, 0, 0.9)[level - 1]
            return a * a / (2 + 2 * math.cosh(a * (theta - b)))

        self.assertEqual(row["optimal_diagnostic_level"], max((1, 2, 3), key=info))

    def test_recheck_level_matches_observation(self):
        for level in (1, 2, 3):
            row = topic_score(1, 0, level=level)
            self.assertTrue(row["recheck"])
            self.assertEqual(row["practice_level"], level)

    def test_paused_subtree_excluded(self):
        topics = [
            dict(
                name="A",
                evidence=[dict(origin="用户陈述", locator="通知", signal="排除")],
            ),
            dict(name="B", prerequisites=["A"]),
            dict(name="C", prerequisites=["B", "D"]),
            dict(name="D"),
        ]
        result = plan(Request(courses=[dict(name="M", topics=topics)]))["courses"][0]
        self.assertEqual([d["topic"] for d in result["adaptive_diagnostics"]], ["D"])
        self.assertTrue(all(t["downstream_reach"] == 0 for t in result["topics"]))


class PastPaperIntegrity(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.req = Request(
            courses=[
                dict(
                    name="经济",
                    topics=[
                        dict(
                            name="GDP",
                            evidence=[
                                dict(
                                    origin="用户陈述",
                                    signal="历年题",
                                    locator="综合权重由教师说明",
                                )
                            ],
                        ),
                        dict(name="DP"),
                        dict(name="增长率"),
                    ],
                )
            ]
        )
        self.paper = self.root / "paper.txt"

    def test_segmentation_marks_boundaries_and_apply(self):
        from termfinale.exam_miner import mine_past_exams, apply_mined_signals

        self.paper.write_text(
            "期末考试试卷（100分）\n1.（80分）求 GDP 的实际值。\n2.（20分）增长率？",
            encoding="utf-8",
        )
        mined = mine_past_exams(self.req, [self.paper, self.paper])
        self.assertEqual(mined["questions_segmented"], 2)
        self.assertEqual(mined["papers_analyzed"], ["paper.txt"])
        self.assertEqual(
            [(q["topics"], q["points"]) for q in mined["question_index"]],
            [(["GDP"], 80), (["增长率"], 20)],
        )
        new = apply_mined_signals(self.req, mined)
        self.assertEqual(len(new.courses[0].topics[0].evidence), 2)
        self.assertEqual(apply_mined_signals(new, mined), new)
        self.paper.write_text("1.（100分）增长率", encoding="utf-8")
        again = mine_past_exams(new, [self.paper])
        self.assertEqual(again["rankings"][0]["exam_points"], 100)
        refreshed = apply_mined_signals(new, again)
        self.assertEqual(
            refreshed.courses[0].topics[0].evidence,
            self.req.courses[0].topics[0].evidence,
        )

    def test_unmarked_questions_and_paused_topics(self):
        from termfinale.exam_miner import mine_past_exams, apply_mined_signals
        from termfinale.profile_model import Evidence

        self.paper.write_text("1. GDP\n2.（2.5分）增长率", encoding="utf-8")
        mined = mine_past_exams(self.req, [self.paper])
        self.assertEqual(mined["weight_basis"], "hits")
        self.assertIsNone(mined["question_index"][0]["points"])
        self.assertEqual(sum(x["exam_points"] for x in mined["rankings"]), 2.5)
        topics = self.req.courses[0].topics
        topics[0].evidence = [
            Evidence(origin="用户陈述", signal="排除", locator="通知")
        ]
        topics[2].prerequisites = ["GDP"]
        paused = mine_past_exams(self.req, [self.paper])
        self.assertEqual(set(paused["paused_topics"]), {"GDP", "增长率"})
        self.assertFalse(paused["can_apply"])
        with self.assertRaises(ValueError):
            apply_mined_signals(self.req, paused)

    def test_incomplete_extraction_cannot_update_profile(self):
        from termfinale.exam_miner import mine_past_exams, apply_mined_signals

        self.paper.write_text("1.（10分）GDP 的定义", encoding="utf-8")
        broken = self.root / "bad.pdf"
        broken.write_bytes(b"not a PDF")
        result = mine_past_exams(self.req, [self.paper, broken])
        self.assertIn(broken.name, result["unreadable_papers"])
        with self.assertRaises(ValueError):
            apply_mined_signals(self.req, result)
        self.req.courses.append(
            self.req.courses[0].model_copy(update=dict(name="数学"))
        )
        with self.assertRaisesRegex(ValueError, "--course"):
            mine_past_exams(self.req, [self.paper])

    def test_oversize_pdf_explains_page_limit(self):
        import io
        import sys
        from contextlib import redirect_stderr, redirect_stdout
        from unittest.mock import patch
        from termfinale.cli import main
        from termfinale.documents import ingest

        f = self.root / "large.pdf"
        f.write_bytes(b"placeholder")
        with patch("pdfplumber.open") as opener:
            opener.return_value.__enter__.return_value.pages = range(1001)
            ledger = ingest([f])
            with (
                patch.object(sys, "argv", ["tf", "ingest", str(f)]),
                redirect_stdout(io.StringIO()),
                redirect_stderr(io.StringIO()),
            ):
                code = main()
        self.assertIn("page_limit", ledger.units[0].flags)
        self.assertEqual(ledger.units[0].state, "failed")
        self.assertIn("1001", ledger.files[0]["error"])
        self.assertEqual(code, 2)
