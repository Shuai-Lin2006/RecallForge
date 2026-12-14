import unittest
import tempfile
from pathlib import Path
from termfinale.profile_model import Request
from termfinale.engine import plan
from termfinale.cli import execute
from termfinale.audit import check
from test_pipeline import fixture


class Product(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.req, self.draft, self.source = fixture(self.path)
        self.c = self.req.courses[0]

    def test_reserve(self):
        self.c.note = "每天60分钟，三天，模拟卷40分钟，温柔陪伴型"
        r = plan(self.req)
        self.assertEqual(r["teaching"]["style"], "温柔陪伴型")
        self.assertEqual(
            r["calendar"][-1]["blocks"][0]["tasks"][0],
            {"topic": "整卷模拟", "minutes": 40},
        )
        self.assertEqual(r["courses"][0]["topics"][0]["minutes"], 140)
        self.assertEqual(
            sum(
                t["minutes"]
                for d in r["calendar"]
                for b in d["blocks"]
                for t in b["tasks"]
            ),
            180,
        )

    def test_recover_split_mocks(self):
        self.c.mock_minutes = 50
        second = self.c.model_copy(deep=True)
        second.name = "其他"
        self.req.courses.append(second)
        r = plan(self.req)
        for course in r["courses"]:
            self.assertEqual(course["minutes"], 90)
            self.assertEqual(course["mock_minutes"], 50)
            blocks = [
                b
                for day in r["calendar"]
                for b in day["blocks"]
                if b["course"] == course["course"]
            ]
            self.assertEqual(sum(b["minutes"] for b in blocks), 90)
            self.assertEqual(
                [
                    t["minutes"]
                    for b in blocks
                    for t in b["tasks"]
                    if t["topic"] == "整卷模拟"
                ],
                [50],
            )
        for day in r["calendar"]:
            self.assertEqual(sum(b["minutes"] for b in day["blocks"]), 60)
            for b in day["blocks"]:
                self.assertEqual(sum(t["minutes"] for t in b["tasks"]), b["minutes"])
        self.assertNotIn("连续时段", str(r["alerts"]))

    def test_mock_repair_respects_bookings(self):
        from termfinale.learning import consolidate_mocks

        self.c.mock_minutes, self.c.debrief_minutes = 40, 10
        second = self.c.model_copy(
            update=dict(name="其他", mock_minutes=0, debrief_minutes=0)
        )
        summaries = [dict(days=3, mock_minutes=0), dict(days=2, mock_minutes=0)]
        recall = dict(card="due", topic="幂法则", minutes=2)
        days = [
            dict(
                blocks=[
                    dict(course=self.c.name, minutes=30, tasks=[]),
                    dict(course="其他", minutes=30, tasks=[recall] if i == 1 else []),
                ]
            )
            for i in range(2)
        ]
        days.append(dict(blocks=[dict(course=self.c.name, minutes=20, tasks=[])]))
        consolidate_mocks([self.c, second], summaries, days)
        self.assertEqual(
            [t["minutes"] for t in days[1]["blocks"][0]["tasks"]], [40, 10]
        )
        self.assertEqual(days[1]["blocks"][1]["tasks"], [recall])
        self.assertEqual([b["minutes"] for b in days[0]["blocks"]], [10, 50])
        self.assertEqual([b["course"] for b in days[2]["blocks"]], [self.c.name])

    def test_reservation_impossible(self):
        self.c.mock_minutes = 50
        self.c.debrief_minutes = 11
        second = self.c.model_copy(deep=True)
        second.name = "其他"
        self.req.courses.append(second)
        r = plan(self.req)
        self.assertEqual([c["mock_minutes"] for c in r["courses"]], [0, 0])
        for day in r["calendar"]:
            self.assertEqual([b["minutes"] for b in day["blocks"]], [30, 30])
        self.assertIn("连续时段", str(r["alerts"]))

    def test_stale_anchor(self):
        d = self.req.model_dump()
        d["courses"][0]["topics"][0]["evidence"] = [
            dict(signal="考纲", origin="资料标注", locator="unknown")
        ]
        self.assertFalse(
            check(Request.model_validate(d), self.draft, self.source)["ok"]
        )

    def test_illegal_crop(self):
        self.draft.lessons[0].refs[0].crop = [0.0, -1.0, 1.0, 4.0]
        self.assertFalse(check(self.req, self.draft, self.source)["ok"])

    def test_record(self):
        src = self.path / "p.json"
        src.write_text(self.req.model_dump_json())
        out = self.path / "q.json"
        args = [
            "record",
            str(src),
            "数学",
            "幂法则",
            "练习",
            "2",
            "5",
            "--out",
            str(out),
        ]
        execute(args)
        self.assertEqual(
            execute(["plan", str(out)])["courses"][0]["topics"][0]["observed"], [2, 5]
        )
        with self.assertRaises(FileExistsError):
            execute(args)

    def test_name_stability(self):
        self.req.student.school = "任意高校"
        self.c.credits = 7
        a = plan(self.req)["courses"][0]["topics"]
        self.req.student.school = None
        self.c.credits = 2
        self.assertEqual(a, plan(self.req)["courses"][0]["topics"])

    def test_power_scope(self):
        from termfinale.verify import solve

        q = self.draft.lessons[0].example.model_copy(
            update=dict(expr="((x+1)/(x+2))**2")
        )
        self.assertIn("(frac(x + 1, x + 2))^2", solve(q)["stem"])

    def test_marks(self):
        self.draft.lessons[0].exam.steps.append("结论（3 分）")
        self.assertFalse(check(self.req, self.draft, self.source)["ok"])

    def test_grade(self):
        from termfinale.feedback import grade

        a = check(self.req, self.draft, self.source)
        new, s = grade(self.req, self.draft, a, {"0-exam": "12/2", "0-drill": "999"})
        self.assertEqual(s["plan"]["courses"][0]["topics"][0]["observed"], [1, 2])
        self.assertFalse(self.req.courses[0].topics[0].results)
        for key, value in (("0-example", "2"), ("0-drill", "1/0"), ("9-exam", "5")):
            with self.assertRaises(ValueError):
                grade(new, self.draft, a, {key: value})

    def test_combined_reservation(self):
        self.c.mock_minutes = 40
        self.c.debrief_minutes = 20
        for daily in (15, 60, 91, 120):
            self.req.student.daily_minutes = daily
            result = plan(self.req)
            for slot in result["calendar"]:
                self.assertEqual(
                    sum(t["minutes"] for b in slot["blocks"] for t in b["tasks"]), daily
                )
            c = result["courses"][0]
            self.assertEqual(
                sum(x["minutes"] for x in c["topics"])
                + c["mock_minutes"]
                + c["debrief_minutes"],
                c["minutes"],
            )
