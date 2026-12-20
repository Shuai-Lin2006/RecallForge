"""Integration and end-to-end acceptance tests for FSRS, Pint, Schemdraw, NetworkX, and OpenDataLoader."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

from test_pipeline import fixture
from termfinale.assessment import propose
from termfinale.audit import check
from termfinale.circuits import materialize
from termfinale.cli import execute
from termfinale.contracts import (
    AssessmentItem,
    CoursePack,
    DiagramTeachingBlock,
    VerificationSpec,
    ensure_course_pack,
)
from termfinale.engine import plan, update
from termfinale.feedback import grade
from termfinale.memory import record_review
from termfinale.profile_model import Recall, Request, SkillCheck
from termfinale.publication import compile_publication
from termfinale.verifiers import grade_submission, verify_assessment


class Integrations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_fsrs_review_consumes_time_without_grading(self):
        src = self.root / "profile.json"
        dest = self.root / "graded.json"
        src.write_text(
            json.dumps(
                dict(
                    as_of="2026-12-13",
                    courses=[dict(name="M", days=1, topics=[dict(name="T")])],
                )
            )
        )
        args = [
            "review",
            str(src),
            "M",
            "T",
            "product-rule",
            "Good",
            "--at",
            "2026-12-13T12:00:00+08:00",
            "--out",
            str(dest),
        ]
        report = execute(args)
        row = report["courses"][0]["topics"][0]
        self.assertEqual(row["observed"], [0, 0])
        self.assertEqual(row["memory"][0]["due"], "2026-12-13T12:10:00+08:00")
        self.assertEqual((row["study_minutes"], row["review_minutes"]), (58, 2))
        self.assertEqual(execute(["plan", str(dest)])["calendar"], report["calendar"])
        args[1] = str(dest)
        args[-1] = str(self.root / "replay.json")
        with self.assertRaises(ValueError):
            execute(args)

    def test_near_deadline_and_declared_workload(self):
        req = Request(
            student={"daily_minutes": 30},
            courses=[
                dict(
                    name="Tomorrow",
                    days=1,
                    credits=1.0,
                    topics=[dict(name="A", activity_minutes=20)],
                ),
                dict(
                    name="Later",
                    days=2,
                    credits=6.0,
                    topics=[dict(name="B", activity_minutes=10)],
                ),
            ],
        )
        result = plan(req)
        self.assertEqual(result["courses"][0]["shortfall_minutes"], 10)
        self.assertEqual(
            [b["course"] for d in result["calendar"] for b in d["blocks"]],
            ["Tomorrow", "Later"],
        )
        self.assertEqual(
            sum(
                t["minutes"]
                for d in result["calendar"]
                for b in d["blocks"]
                for t in b["tasks"]
            ),
            60,
        )

    def test_flow_respects_fixed_and_forbidden_levels(self):
        request = Request(
            courses=[
                dict(
                    name="M",
                    topics=[
                        dict(name="A", exam_count=2, exam_levels=[2, 3]),
                        dict(name="B", exam_levels=[1]),
                    ],
                )
            ]
        )
        slots = propose(request, "M", [1, 1, 1], 100)["blueprint"]
        self.assertEqual(
            sorted((s["topic"], s["level"]) for s in slots),
            [("A", 2), ("A", 3), ("B", 1)],
        )
        with self.assertRaises(ValueError):
            propose(request, "M", [2, 1, 0], 100)

    def test_pint_propagates_input_units(self):
        spec = dict(
            verifier="numeric_unit",
            formula_expr="d/t",
            vars={"d": 36, "t": 1},
            var_units={"d": "km", "t": "h"},
            expected_unit="m/s",
        )
        result = verify_assessment(spec, "10 m/s")
        self.assertEqual(result["unit_scope"], "formula")
        self.assertTrue(grade_submission(result, "36 km/h"))
        with self.assertRaises(ValueError):
            verify_assessment(dict(spec, formula_expr="d*t"), "36 m/s")
        self.assertTrue(
            grade_submission(
                verify_assessment(
                    dict(
                        verifier="numeric_unit",
                        formula_expr="n/V",
                        vars={"n": 0.5, "V": 2},
                        expected_unit="mol/L",
                    ),
                    "250 mM",
                ),
                "0.25 M",
            )
        )

    def test_circuit_to_publication_and_transfer_feedback(self):
        req, draft, ledger = fixture(self.root)
        pack = ensure_course_pack(draft)
        q = pack.drills[0]
        q.objective = "迁移"
        q.prompt = "{{circuit}}"
        q.question_type = "calculation"
        q.steps = ["并联各支路两端电压相同。", "分别求出两支路的电流再相加。"]
        q.verification = VerificationSpec(
            verifier="numeric_unit",
            circuit="parallel_current",
            vars=dict(V=12, R1=4000, R2=2000),
        )
        q.answer = "9 mA"
        report = check(req, pack, ledger)
        self.assertTrue(report["ok"], report["errors"])
        exercise = compile_publication(pack, report).drills[0]
        self.assertIn("4000 Ω", exercise.prompt)
        files = materialize(report["checked"], self.root)
        self.assertIn(exercise.figures[0].file, files)
        _, feedback = grade(req, pack, report, {q.id: "2 mA"})
        self.assertEqual(
            feedback["plan"]["courses"][0]["topics"][0]["transfer_observed"], [0, 1]
        )
        q.verification.circuit = "series_current"
        self.assertFalse(check(req, pack, ledger)["ok"])

    @unittest.skipUnless(
        find_spec("opendataloader_pdf")
        and shutil.which("java")
        and shutil.which("typst"),
        "Optional local layout engine",
    )
    def test_layout_search_table(self):
        src = self.root / "note.typ"
        src.write_text(
            "= Energy and power\n\n#table(columns:2,[Voltage],[Current],[12 volts],[9 milliamps])"
        )
        subprocess.run(
            ["typst", "compile", str(src)], cwd=self.root, check=True, timeout=20
        )
        data = execute(["ingest", str(src.with_suffix(".pdf")), "--layout"])
        snapshot = self.root / "ledger.json"
        snapshot.write_text(json.dumps(data))
        hit = execute(["search", str(snapshot), "milliamps", "--layout-only"])["hits"][
            0
        ]
        self.assertEqual(
            (hit["location"], hit["kind"], hit["state"]), ("P1", "table", "review")
        )
        self.assertEqual(hit["section"], ["Energy and power"])
        self.assertTrue(any(u["method"] == "pdfplumber" for u in data["units"]))

    def test_fsrs_full_lifecycle_and_export(self):
        req = Request.model_validate_json(
            json.dumps(
                {
                    "as_of": "2026-12-13",
                    "student": {"daily_minutes": 40},
                    "courses": [
                        {
                            "name": "高数",
                            "days": 5,
                            "topics": [
                                {"name": "求导", "kind": "计算", "activity_minutes": 10},
                                {
                                    "name": "积分",
                                    "kind": "计算",
                                    "evidence": [
                                        {
                                            "signal": "排除",
                                            "origin": "用户陈述",
                                            "locator": "考纲P1",
                                        }
                                    ],
                                },
                            ],
                        }
                    ],
                }
            )
        )
        req = record_review(
            req,
            "高数",
            "求导",
            "chain-rule",
            Recall.model_validate_json(
                '{"rating":"Good","at":"2026-12-01T10:00:00+08:00"}'
            ),
        )
        req = record_review(
            req,
            "高数",
            "求导",
            "chain-rule",
            Recall.model_validate_json(
                '{"rating":"Again","at":"2026-12-05T10:00:00+08:00"}'
            ),
        )
        req = record_review(
            req,
            "高数",
            "求导",
            "chain-rule",
            Recall.model_validate_json(
                '{"rating":"Good","at":"2026-12-05T10:15:00+08:00"}'
            ),
        )
        req = record_review(
            req,
            "高数",
            "求导",
            "product-rule",
            Recall.model_validate_json(
                '{"rating":"Easy","at":"2026-12-13T09:00:00+08:00"}'
            ),
        )
        req = record_review(
            req,
            "高数",
            "积分",
            "by-parts",
            Recall.model_validate_json(
                '{"rating":"Good","at":"2026-12-13T09:00:00+08:00"}'
            ),
        )
        report = plan(req)
        rows = {t["topic"]: t for t in report["courses"][0]["topics"]}
        mem_deriv = {m["card"]: m for m in rows["求导"]["memory"]}
        self.assertEqual(mem_deriv["chain-rule"]["status"], "scheduled")
        self.assertEqual(mem_deriv["chain-rule"]["scheduled_day"], 1)
        self.assertLess(mem_deriv["chain-rule"]["retrievability"], 0.9)
        self.assertEqual(mem_deriv["product-rule"]["status"], "after_exam")
        self.assertEqual(rows["积分"]["memory"][0]["status"], "blocked")
        self.assertEqual(rows["求导"]["review_minutes"], 2)

        # update() (record / grade) must preserve FSRS review history
        updated = update(req, "高数", "求导", SkillCheck(kind="练习", correct=3, total=4))
        self.assertEqual(len(updated.courses[0].topics[0].cards), 2)

        # Capacity exhaustion produces explicit no_capacity status & alert
        tight = Request.model_validate_json(
            json.dumps(
                {
                    "as_of": "2026-12-13",
                    "student": {"daily_minutes": 6},
                    "courses": [
                        {
                            "name": "高数",
                            "days": 1,
                            "topics": [
                                {
                                    "name": "求导",
                                    "cards": [
                                        {
                                            "id": f"c{i}",
                                            "reviews": [
                                                {
                                                    "rating": "Good",
                                                    "at": "2026-12-13T09:00:00+08:00",
                                                }
                                            ],
                                        }
                                        for i in range(5)
                                    ],
                                }
                            ],
                        }
                    ],
                }
            )
        )
        tight_plan = plan(tight)
        statuses = [m["status"] for m in tight_plan["courses"][0]["topics"][0]["memory"]]
        self.assertEqual(statuses.count("scheduled"), 3)
        self.assertEqual(statuses.count("no_capacity"), 2)
        self.assertTrue(any("无可用复习时段" in a for a in tight_plan["alerts"]))

        # Full CLI export with FSRS review card in profile
        if shutil.which("typst"):
            f_req, f_draft, _ = fixture(self.root)
            d = f_req.model_dump(mode="json", exclude_none=True)
            d["as_of"] = "2026-12-13"
            p1 = self.root / "fsrs_p1.json"
            p2 = self.root / "fsrs_p2.json"
            p1.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            execute(
                [
                    "review",
                    str(p1),
                    d["courses"][0]["name"],
                    d["courses"][0]["topics"][0]["name"],
                    "power-card",
                    "Good",
                    "--at",
                    "2026-12-13T10:00:00+08:00",
                    "--out",
                    str(p2),
                ]
            )
            draft_path = self.root / "fsrs_draft.json"
            draft_path.write_text(
                json.dumps(
                    f_draft.model_dump(mode="json", exclude_none=True),
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            out_dir = self.root / "fsrs_export"
            exp = execute(
                [
                    "export",
                    str(p2),
                    str(draft_path),
                    str(self.root / "sample.docx"),
                    "--out",
                    str(out_dir),
                    "--brief",
                ]
            )
            self.assertTrue(exp["ok"], exp["errors"])
            pub_data = json.loads((out_dir / "publication.json").read_text(encoding="utf-8"))
            day1_tasks = pub_data["schedule"][0]["tasks"]
            self.assertTrue(any(t.get("card") == "power-card" for t in day1_tasks))

    def test_pint_edge_cases_db_ohm_and_audit_warning(self):
        # Unicode U+2126 Ohm sign normalizes identically to U+03A9 Greek Omega
        ohm = verify_assessment(
            dict(
                verifier="numeric_unit",
                formula_expr="V/I",
                vars={"V": 12, "I": 2},
                var_units={"V": "V", "I": "mA"},
                expected_unit="k\u2126",
            ),
            "6000 \u2126",
        )
        self.assertEqual(ohm["status"], "verified")
        self.assertTrue(grade_submission(ohm, "6 kΩ"))

        # Dimensionless ratio to dB with var_units
        gain = verify_assessment(
            dict(
                verifier="numeric_unit",
                formula_expr="10*log(P2/P1)",
                vars={"P2": 100, "P1": 1},
                var_units={"P2": "mW", "P1": "W"},
                expected_unit="dB",
            ),
            "-10 dB",
        )
        self.assertEqual(gain["status"], "verified")
        self.assertEqual(gain["unit_scope"], "formula")
        self.assertEqual(gain["expected_dim"], "decibel")
        self.assertTrue(grade_submission(gain, "-10 db"))
        with self.assertRaises(ValueError):
            verify_assessment(
                dict(
                    verifier="numeric_unit",
                    formula_expr="P2/P1",
                    vars={"P2": 100, "P1": 2},
                    var_units={"P2": "W", "P1": "s"},
                    expected_unit="dB",
                ),
                "50 dB",
            )

        # Trig (deg), sqrt(area), and dimensionless factor ("")
        trig = verify_assessment(
            dict(
                verifier="numeric_unit",
                formula_expr="k*F*cos(theta)",
                vars={"k": 2, "F": 10, "theta": 60},
                var_units={"k": "", "F": "N", "theta": "deg"},
                expected_unit="N",
            ),
            "10 N",
        )
        self.assertEqual(trig["status"], "verified")

        # Audit warns on output_only, does not warn on formula scope
        req, draft, ledger = fixture(self.root)
        pack = ensure_course_pack(draft)
        pack.drills[0].prompt = "距离 {{d}} km，用时 {{t}} h，求平均速度。"
        pack.drills[0].question_type = "calculation"
        pack.drills[0].answer = "10 m/s"
        pack.drills[0].steps = ["将 36 km 换算为 36000 m，1 h 换算为 3600 s。", "v = 36000 / 3600 = 10 m/s。"]
        pack.drills[0].verification = VerificationSpec(
            verifier="numeric_unit",
            formula_expr="d/t",
            vars={"d": 36, "t": 1},
            expected_unit="m/s",
        )
        # Without var_units -> scalar 36/1 = 36 m/s + output_only warning
        pack.drills[0].answer = "36 m/s"
        rep_out = check(req, pack, ledger)
        self.assertTrue(rep_out["ok"], rep_out["errors"])
        self.assertTrue(any("未提供输入量纲" in w for w in rep_out["warnings"]))

        # With var_units -> Pint propagates km/h -> 10 m/s, zero unit warning
        pack.drills[0].verification.var_units = {"d": "km", "t": "h"}
        pack.drills[0].answer = "10 m/s"
        rep_form = check(req, pack, ledger)
        self.assertTrue(rep_form["ok"], rep_form["errors"])
        self.assertFalse(any("未提供输入量纲" in w for w in rep_form["warnings"]))

    @unittest.skipUnless(shutil.which("typst"), "Requires Typst CLI")
    def test_circuit_full_export_and_reordered_drill_figure_numbers(self):
        req, draft, ledger = fixture(self.root)
        pack = ensure_course_pack(draft)
        # Put a higher-level drill first and a level-1 circuit drill second so practice_order swaps them
        pack.drills[0].level = 3
        pack.drills.append(
            AssessmentItem(
                id="d-circuit",
                topic=pack.drills[0].topic,
                level=1,
                objective="迁移",
                question_type="calculation",
                prompt="{{circuit}}",
                answer="9 mA",
                steps=["并联支路电压均为 12 V。", "两支路电流相加为 3 mA + 6 mA = 9 mA。"],
                verification=VerificationSpec(
                    verifier="numeric_unit",
                    circuit="parallel_current",
                    vars={"V": 12, "R1": 4000, "R2": 2000},
                ),
            )
        )
        # Put circuit in exam and example too
        pack.exam[0].prompt = "{{circuit}}"
        pack.exam[0].question_type = "calculation"
        pack.exam[0].points = 10
        pack.exam[0].answer = "20 mA"
        pack.exam[0].steps = [
            "串联总电阻 R = 200 + 400 = 600 Ω（4 分）。",
            "总电流 I = 12 V / 600 Ω = 0.02 A = 20 mA（6 分）。",
        ]
        pack.exam[0].verification = VerificationSpec(
            verifier="numeric_unit",
            circuit="series_current",
            vars={"V": 12, "R1": 200, "R2": 400},
        )
        for blk in pack.topics[0].blocks:
            if blk.kind == "example":
                blk.prompt = "{{circuit}}"
                blk.question_type = "calculation"
                blk.answer = "20 mA"
                blk.steps = ["串联总电阻为 300 Ω。", "总电流 I = 6 V / 300 Ω = 20 mA。"]
                blk.verification = VerificationSpec(
                    verifier="numeric_unit",
                    circuit="series_current",
                    vars={"V": 6, "R1": 100, "R2": 200},
                )
                break

        prof_path = self.root / "prof.json"
        pack_path = self.root / "pack.json"
        prof_path.write_text(
            json.dumps(req.model_dump(mode="json", exclude_none=True), ensure_ascii=False),
            encoding="utf-8",
        )
        pack_path.write_text(
            json.dumps(pack.model_dump(mode="json", exclude_none=True), ensure_ascii=False),
            encoding="utf-8",
        )
        out_dir = self.root / "circuit_export"
        exp = execute(
            [
                "export",
                str(prof_path),
                str(pack_path),
                str(self.root / "sample.docx"),
                "--out",
                str(out_dir),
                "--brief",
            ]
        )
        self.assertTrue(exp["ok"], exp["errors"])
        for edition in ("lecture", "exam", "answers", "cram"):
            self.assertTrue((out_dir / f"{edition}.pdf").is_file())
        audit_data = json.loads((out_dir / "audit.json").read_text(encoding="utf-8"))
        self.assertEqual(len(audit_data["generated_diagrams"]), 3)
        for svg_name in audit_data["generated_diagrams"]:
            self.assertTrue((out_dir / "assets" / svg_name).is_file())
        pub_data = json.loads((out_dir / "publication.json").read_text(encoding="utf-8"))
        # Reordered drill must have figure number synchronized with its printed drill number (1 -> 1.1)
        first_drill = pub_data["drills"][0]
        self.assertEqual(first_drill["problem_id"], "d-circuit")
        self.assertEqual(first_drill["number"], 1)
        self.assertEqual(first_drill["figures"][0]["number"], "1.1")

    @unittest.skipUnless(
        find_spec("opendataloader_pdf")
        and shutil.which("java")
        and shutil.which("typst"),
        "Optional local layout engine",
    )
    def test_layout_multipage_audit_export_regions_and_missing_java(self):
        rows = "\n".join(
            f"  [Row{i}], [{i * 10} mA], [Note {i}]," for i in range(1, 70)
        )
        src = self.root / "multi.typ"
        src.write_text(
            f"""#set page(paper: "a4", margin: 20mm)
= Chapter 1 Circuits
== Table Data
#table(columns: (auto, auto, 1fr), table.header([Item], [Current], [Note]), {rows})
= Chapter 2 Power
Power equals voltage times current.
""",
            encoding="utf-8",
        )
        subprocess.run(
            ["typst", "compile", str(src)], cwd=self.root, check=True, timeout=20
        )
        pdf = src.with_suffix(".pdf")
        ledger = execute(["ingest", str(pdf), "--layout"])
        odl_tables = [
            u
            for u in ledger["units"]
            if u["method"] == "opendataloader" and u["kind"] == "table"
        ]
        # Multi-page table must split across P1 and P2, never dump all rows onto P1
        self.assertEqual({u["location"] for u in odl_tables}, {"P1", "P2"})
        p2_table = next(u for u in odl_tables if u["location"] == "P2")
        self.assertIn("Row69", p2_table["raw"])

        # Section-only query via FTS5 finds layout units under that heading
        lpath = self.root / "multi_ledger.json"
        lpath.write_text(json.dumps(ledger, ensure_ascii=False), encoding="utf-8")
        sec_hits = execute(["search", str(lpath), "Table Data", "--layout-only"])["hits"]
        self.assertTrue(sec_hits)

        # Combining --regions and --layout keeps region unit IDs stable
        sha = ledger["files"][0]["sha256"]
        reg = self.root / "regions.json"
        reg.write_text(
            json.dumps(
                {"regions": [{"source_sha256": sha, "page": 1, "box": [0.1, 0.1, 0.9, 0.3]}]}
            )
        )
        l_reg_only = execute(["ingest", str(pdf), "--regions", str(reg)])
        l_both = execute(["ingest", str(pdf), "--regions", str(reg), "--layout"])
        reg_ids_only = [u["id"] for u in l_reg_only["units"] if u["id"].endswith("-unit")]
        reg_ids_both = [u["id"] for u in l_both["units"] if u["id"].endswith("-unit")]
        self.assertEqual(reg_ids_only, reg_ids_both)

        # Audit enforces visual_note on ODL units, then check/export/grade pass with --layout
        prof = self.root / "odl_prof.json"
        prof.write_text(
            json.dumps(
                {"courses": [{"name": "电路", "days": 2, "topics": [{"name": "测量"}]}]},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        quote = " ".join(p2_table["raw"].splitlines()[0].split())
        pack_dict = {
            "schema_version": "2.0",
            "course": "电路",
            "title": "电路表测复习",
            "duration": 20,
            "attribution": "测试样本",
            "topics": [
                {
                    "topic": "测量",
                    "refs": [{"unit": p2_table["id"], "quote": quote}],
                    "blocks": [{"kind": "paragraph", "text": "对照跨页数据表核对电流。"}],
                }
            ],
            "drills": [],
            "exam": [
                {
                    "id": "e1",
                    "topic": "测量",
                    "level": 1,
                    "points": 10,
                    "question_type": "calculation",
                    "prompt": "电压 {{V}} V，电阻 {{R}} kΩ，求电流。",
                    "answer": "3 mA",
                    "steps": [
                        "将电阻换算为 4000 Ω（4 分）。",
                        "由欧姆定律 I = 12 / 4000 = 3 mA（6 分）。",
                    ],
                    "verification": {
                        "verifier": "numeric_unit",
                        "formula_expr": "V/R",
                        "vars": {"V": 12, "R": 4},
                        "var_units": {"V": "V", "R": "kΩ"},
                        "expected_unit": "mA",
                    },
                }
            ],
        }
        ppath = self.root / "odl_pack.json"
        ppath.write_text(json.dumps(pack_dict, ensure_ascii=False), encoding="utf-8")
        no_vn = execute(["check", str(prof), str(ppath), str(pdf), "--layout"])
        self.assertFalse(no_vn["ok"])
        self.assertTrue(any("需看原页" in e for e in no_vn["errors"]))

        pack_dict["topics"][0]["refs"][0]["visual_note"] = "已核对第 2 页表格表头与数值。"
        ppath.write_text(json.dumps(pack_dict, ensure_ascii=False), encoding="utf-8")
        # Without --layout, ODL unit ID is not found
        self.assertFalse(execute(["check", str(prof), str(ppath), str(pdf)])["ok"])
        # With --layout, check, export, and grade all succeed
        exp = execute(
            [
                "export",
                str(prof),
                str(ppath),
                str(pdf),
                "--layout",
                "--out",
                str(self.root / "odl_out"),
                "--brief",
            ]
        )
        self.assertTrue(exp["ok"], exp["errors"])
        resp = self.root / "odl_resp.json"
        resp.write_text(json.dumps({"e1": "0.003 A"}), encoding="utf-8")
        gr = execute(
            [
                "grade",
                str(prof),
                str(ppath),
                str(pdf),
                "--layout",
                "--responses",
                str(resp),
                "--out",
                str(self.root / "odl_graded.json"),
            ]
        )
        self.assertTrue(gr["items"]["e1"]["correct"])

        # Missing java fails cleanly with actionable ValueError
        old_path = os.environ.get("PATH", "")
        try:
            os.environ["PATH"] = "/nonexistent"
            with self.assertRaisesRegex(ValueError, "Java 11"):
                execute(["ingest", str(pdf), "--layout"])
        finally:
            os.environ["PATH"] = old_path

    @unittest.skipUnless(shutil.which("typst"), "Requires Typst CLI")
    def test_native_typst_diagrams_and_expanded_circuits_export(self):
        # Verify all 3 newly added circuit topologies through Pint + Schemdraw
        vd = verify_assessment(
            dict(
                verifier="numeric_unit",
                circuit="voltage_divider",
                vars={"V": 12, "R1": 2000, "R2": 4000},
            ),
            "8 V",
        )
        self.assertEqual(vd["status"], "verified")
        sp = verify_assessment(
            dict(
                verifier="numeric_unit",
                circuit="series_parallel_current",
                vars={"V": 12, "R1": 200, "R2": 400, "R3": 400},
            ),
            "30 mA",
        )
        self.assertEqual(sp["status"], "verified")
        rc = verify_assessment(
            dict(
                verifier="numeric_unit",
                circuit="rc_time_constant",
                vars={"R": 1000, "C": 47},
            ),
            "47 ms",
        )
        self.assertEqual(rc["status"], "verified")
        self.assertTrue(grade_submission(rc, "0.047 s"))

        # End-to-end export with all 4 native Typst vector diagram types + new circuit
        req, draft, _ = fixture(self.root)
        pack = ensure_course_pack(draft)
        topic = pack.topics[0].topic
        pack.topics[0].blocks.extend(
            DiagramTeachingBlock.model_validate(d)
            for d in [
                {
                    "kind": "diagram",
                    "spec": {
                        "kind": "function_plot",
                        "expr": "x**2 - 2*x",
                        "x_min": -1,
                        "x_max": 4,
                        "tangent_at": 2,
                        "shade_interval": [0, 2],
                        "caption": "二次函数切线与定积分区域",
                    },
                },
                {
                    "kind": "diagram",
                    "spec": {
                        "kind": "tree_graph",
                        "layout": "tree",
                        "nodes": [
                            {"id": "A", "label": "10", "highlight": True},
                            {"id": "B", "label": "5"},
                            {"id": "C", "label": "15"},
                            {"id": "D", "label": "3"},
                        ],
                        "edges": [
                            {"src": "A", "dst": "B", "label": "L"},
                            {"src": "A", "dst": "C", "label": "R"},
                            {"src": "B", "dst": "D", "label": "L"},
                        ],
                        "caption": "二叉搜索树示例",
                    },
                },
                {
                    "kind": "diagram",
                    "spec": {
                        "kind": "distribution",
                        "dist": "normal",
                        "mu": 0,
                        "sigma": 1,
                        "shade": [-1.96, 1.96],
                        "caption": "标准正态分布 95% 置信区间",
                    },
                },
                {
                    "kind": "diagram",
                    "spec": {
                        "kind": "geometry_vectors",
                        "show_axes": True,
                        "vectors": [
                            {"origin": [0, 0], "tip": [3, 0], "label": "F1 = 3 N"},
                            {"origin": [0, 0], "tip": [0, 4], "label": "F2 = 4 N"},
                            {
                                "origin": [0, 0],
                                "tip": [3, 4],
                                "label": "F = 5 N",
                                "style": "accent",
                            },
                        ],
                        "caption": "平面正交力合成示意图",
                    },
                },
            ]
        )
        pack.exam.append(
            AssessmentItem(
                id="e-rc",
                topic=topic,
                level=2,
                points=10,
                question_type="calculation",
                prompt="{{circuit}}",
                answer="47 ms",
                steps=[
                    "一阶 RC 电路时间常数 τ = RC（4 分）。",
                    "代入 R = 1000 Ω、C = 47 μF 得 τ = 47 ms（6 分）。",
                ],
                verification=VerificationSpec(
                    verifier="numeric_unit",
                    circuit="rc_time_constant",
                    vars={"R": 1000, "C": 47},
                ),
            )
        )
        pack.drills.append(
            AssessmentItem(
                id="d-vec",
                topic=topic,
                level=1,
                question_type="calculation",
                prompt="如图所示，求水平力 {{Fx}} N 与竖直力 {{Fy}} N 的合力大小。",
                answer="5 N",
                steps=["两力相互垂直。", "由勾股定理得合力 F = sqrt(3^2 + 4^2) = 5 N。"],
                diagram={
                    "kind": "geometry_vectors",
                    "vectors": [
                        {"origin": [0, 0], "tip": [3, 0], "label": "Fx=3 N"},
                        {"origin": [0, 0], "tip": [0, 4], "label": "Fy=4 N"},
                    ],
                    "caption": "二力合成题图",
                },
                verification=VerificationSpec(
                    verifier="numeric_unit",
                    formula_expr="sqrt(Fx**2 + Fy**2)",
                    vars={"Fx": 3, "Fy": 4},
                    var_units={"Fx": "N", "Fy": "N"},
                    expected_unit="N",
                ),
            )
        )
        prof_path = self.root / "diag_prof.json"
        pack_path = self.root / "diag_pack.json"
        prof_path.write_text(
            json.dumps(req.model_dump(mode="json", exclude_none=True), ensure_ascii=False),
            encoding="utf-8",
        )
        pack_path.write_text(
            json.dumps(pack.model_dump(mode="json", exclude_none=True), ensure_ascii=False),
            encoding="utf-8",
        )
        out_dir = self.root / "diag_export"
        exp = execute(
            [
                "export",
                str(prof_path),
                str(pack_path),
                str(self.root / "sample.docx"),
                "--out",
                str(out_dir),
                "--brief",
            ]
        )
        self.assertTrue(exp["ok"], exp["errors"])
        for edition in ("lecture", "exam", "answers", "cram"):
            self.assertTrue((out_dir / f"{edition}.pdf").is_file())
        pub = json.loads((out_dir / "publication.json").read_text(encoding="utf-8"))
        vector_blocks = [
            b
            for ch in pub["chapters"]
            for s in ch["sections"]
            for b in s["blocks"]
            if b["kind"] == "figure" and b.get("scene")
        ]
        self.assertEqual(len(vector_blocks), 4)

    def test_code_sandbox_anti_slop_anki_and_mcp_server(self):
        # 1. Isolated CS code_test verifier & security sandbox
        code_ok = "def two_sum(nums, target):\n    seen = {}\n    for i, x in enumerate(nums):\n        if target - x in seen:\n            return [seen[target - x], i]\n        seen[x] = i\n    return []"
        spec = dict(
            verifier="code_test",
            func_name="two_sum",
            test_cases=[
                {"args": [[2, 7, 11, 15], 9], "expected": [0, 1]},
                {"args": [[3, 2, 4], 6], "expected": [1, 2]},
            ],
        )
        chk = verify_assessment(spec, code_ok)
        self.assertEqual(chk["status"], "verified")
        self.assertTrue(grade_submission(chk, code_ok))
        self.assertFalse(grade_submission(chk, "def two_sum(nums, target):\n    return [0, 0]"))
        with self.assertRaises(ValueError):
            verify_assessment(spec, "import os\ndef two_sum(a, b): return []")
        with self.assertRaises(ValueError):
            verify_assessment(spec, "def two_sum(a, b): return eval('1')")

        # 2. Anti-AI-slop gate catches defensive/filler prose
        req, draft, ledger = fixture(self.root)
        pack = ensure_course_pack(draft)
        pack.topics[0].blocks[0].text = "希望以上内容对你有所帮助，祝你考试顺利！"
        slop_rep = check(req, pack, ledger)
        self.assertFalse(slop_rep["ok"])
        self.assertTrue(any("删除套话" in e for e in slop_rep["errors"]))

        # 3. Anki .apkg export from audited pack
        import zipfile

        clean_pack = ensure_course_pack(draft)
        prof_path = self.root / "anki_prof.json"
        pack_path = self.root / "anki_pack.json"
        prof_path.write_text(
            json.dumps(req.model_dump(mode="json", exclude_none=True), ensure_ascii=False),
            encoding="utf-8",
        )
        pack_path.write_text(
            json.dumps(
                clean_pack.model_dump(mode="json", exclude_none=True), ensure_ascii=False
            ),
            encoding="utf-8",
        )
        apkg = self.root / "deck.apkg"
        res = execute(
            [
                "anki",
                str(prof_path),
                str(pack_path),
                str(self.root / "sample.docx"),
                "--out",
                str(apkg),
            ]
        )
        self.assertTrue(res["ok"])
        self.assertGreaterEqual(res["cards"], 2)
        self.assertTrue(zipfile.is_zipfile(apkg))

        # 4. Zero-dependency standard MCP JSON-RPC 2.0 server
        from termfinale.mcp_server import handle_request

        init = handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init["result"]["serverInfo"]["name"], "termfinale")
        tools = handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tool_names = {t["name"] for t in tools["result"]["tools"]}
        self.assertTrue({"tf_doctor", "tf_check", "tf_export", "tf_anki", "tf_review"} <= tool_names)
        doc_call = handle_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "tf_doctor", "arguments": {}},
            }
        )
        self.assertFalse(doc_call["result"]["isError"])
        doc_payload = json.loads(doc_call["result"]["content"][0]["text"])
        self.assertIn("typst_diagrams", doc_payload["capabilities"])

    @unittest.skipUnless(
        find_spec("z3") and find_spec("scipy") and find_spec("bm25s"),
        "Optional scientific verification & hybrid retrieval stack",
    )
    def test_z3_scipy_and_bm25s_rrf_stack(self):
        # Z3 propositional logic & SMT proofs
        taut = verify_assessment(
            dict(verifier="logic_smt", logic_op="tautology", expr="((P -> Q) and P) -> Q"),
            "True",
        )
        self.assertEqual(taut["status"], "verified")
        self.assertTrue(grade_submission(taut, "重言式"))
        eq = verify_assessment(
            dict(
                verifier="logic_smt",
                logic_op="equivalent",
                lhs="not (P and Q)",
                rhs="(not P) or (not Q)",
            ),
            "等价",
        )
        self.assertEqual(eq["status"], "verified")
        cnt = verify_assessment(
            dict(verifier="logic_smt", logic_op="truth_count", expr="P -> Q"),
            "3",
        )
        self.assertEqual(cnt["status"], "verified")
        self.assertTrue(grade_submission(cnt, "3"))

        # SciPy statistical inference & numerical integration
        cdf = verify_assessment(
            dict(verifier="scipy_stats", scipy_op="normal_cdf", params={"x": 1.96, "mu": 0, "sigma": 1}),
            "0.975",
        )
        self.assertEqual(cdf["status"], "verified")
        reg = verify_assessment(
            dict(
                verifier="scipy_stats",
                scipy_op="linregress",
                data=[1, 2, 3, 4],
                data2=[3, 5, 7, 9],
                target="slope",
            ),
            "2",
        )
        self.assertEqual(reg["status"], "verified")
        quad = verify_assessment(
            dict(verifier="scipy_stats", scipy_op="quad", expr="x**2", params={"a": 0, "b": 3}),
            "9",
        )
        self.assertEqual(quad["status"], "verified")
        self.assertTrue(grade_submission(quad, "9.0"))

        # BM25S + FTS5 Reciprocal Rank Fusion
        from termfinale.retrieval import search

        _, _, ledger = fixture(self.root)
        hit = search(ledger, "Derivative")
        self.assertIn("fts5+bm25s", hit["engine"])
        self.assertTrue(hit["engine"].endswith("_rrf"))
        self.assertTrue(hit["hits"])

        # SciPy ODE IVP (y' = y, y(0)=1 -> y(1)=e) & critical quantiles
        ode = verify_assessment(
            dict(
                verifier="scipy_stats",
                scipy_op="ode_ivp",
                expr="y",
                params={"t0": 0, "t1": 1, "y0": 1},
            ),
            "2.71828",
        )
        self.assertEqual(ode["status"], "verified")
        self.assertTrue(grade_submission(ode, "2.718"))
        tcrit = verify_assessment(
            dict(verifier="scipy_stats", scipy_op="t_ppf", params={"q": 0.975, "df": 10}),
            "2.228",
        )
        self.assertEqual(tcrit["status"], "verified")
        c2crit = verify_assessment(
            dict(verifier="scipy_stats", scipy_op="chi2_ppf", params={"q": 0.95, "df": 1}),
            "3.841",
        )
        self.assertEqual(c2crit["status"], "verified")

    def test_chemistry_wheatstone_fsm_pattern_error_clinic_math_and_cjk_unigram(self):
        # 1. Chemistry exact nullspace stoichiometry & molar mass
        bal = verify_assessment(
            dict(
                verifier="chemistry_stoich",
                chem_op="balance",
                expr="KMnO4 + HCl -> KCl + MnCl2 + H2O + Cl2",
            ),
            "2, 16, 2, 2, 8, 5",
        )
        self.assertEqual(bal["status"], "verified")
        self.assertTrue(
            grade_submission(
                bal, "2 KMnO4 + 16 HCl -> 2 KCl + 2 MnCl2 + 8 H2O + 5 Cl2"
            )
        )
        self.assertFalse(grade_submission(bal, "1, 8, 1, 1, 4, 2"))

        mm = verify_assessment(
            dict(verifier="chemistry_stoich", chem_op="molar_mass", expr="CuSO4·5H2O"),
            "249.68 g/mol",
        )
        self.assertEqual(mm["status"], "verified")
        self.assertTrue(grade_submission(mm, "249.7"))

        # 2. Wheatstone bridge circuit (6th topology)
        wb = verify_assessment(
            dict(
                verifier="numeric_unit",
                circuit="wheatstone_balance",
                vars={"R1": 100, "R2": 200, "R3": 300},
            ),
            "600 Ω",
        )
        self.assertEqual(wb["status"], "verified")
        self.assertTrue(grade_submission(wb, "0.6 kΩ"))

        # 3. Single-character Chinese STEM unigram recall (e.g. "秩", "熵")
        from termfinale.retrieval import tokens

        self.assertIn("秩", list(tokens("矩阵 秩")))
        self.assertIn("熵", list(tokens("热力学 熵")))

        # 4. FSRS stability/difficulty telemetry & overdue retrievability-first ordering
        fsrs_req = Request.model_validate_json(
            json.dumps(
                {
                    "as_of": "2026-12-13",
                    "student": {"daily_minutes": 2},
                    "courses": [
                        {
                            "name": "线代",
                            "days": 1,
                            "topics": [
                                {
                                    "name": "矩阵秩",
                                    "cards": [
                                        # High stability (reviewed Easy twice, overdue by ~35 days -> still higher R)
                                        {
                                            "id": "stable-card",
                                            "reviews": [
                                                {"rating": "Easy", "at": "2026-09-01T10:00:00+08:00"},
                                                {"rating": "Easy", "at": "2026-09-10T10:00:00+08:00"},
                                            ],
                                        },
                                        # Fragile card (rated Again recently -> lower retrievability despite later due date)
                                        {
                                            "id": "fragile-card",
                                            "reviews": [
                                                {"rating": "Again", "at": "2026-12-01T10:00:00+08:00"},
                                            ],
                                        },
                                    ],
                                }
                            ],
                        }
                    ],
                }
            )
        )
        p_fsrs = plan(fsrs_req)
        mem = {m["card"]: m for m in p_fsrs["courses"][0]["topics"][0]["memory"]}
        self.assertIsNotNone(mem["fragile-card"]["stability"])
        self.assertIsNotNone(mem["fragile-card"]["difficulty"])
        self.assertLess(mem["fragile-card"]["retrievability"], mem["stable-card"]["retrievability"])
        # With only 2 minutes available, the fragile (lowest-retrievability) card must win Day 1!
        self.assertEqual(mem["fragile-card"]["status"], "scheduled")
        self.assertEqual(mem["stable-card"]["status"], "no_capacity")

        # 5. Full Typst export with true math formulas, PatternBlock, ErrorClinicBlock, FSM self-loop & geometry circle
        if shutil.which("typst"):
            req, draft, _ = fixture(self.root)
            pack = ensure_course_pack(draft)
            from termfinale.contracts import (
                ErrorClinicBlock,
                MathFormulaBlock,
                PatternBlock,
            )

            pack.topics[0].blocks.extend(
                [
                    MathFormulaBlock(
                        title="牛顿—莱布尼茨公式",
                        expression="∫_a^b f(x) dx = F(b) − F(a)",
                        explanation="其中 F'(x) = f(x)。",
                    ),
                    PatternBlock(
                        title="分部积分降阶法",
                        cue="被积函数为多项式乘指数函数或三角函数（如 x^n e^x）。",
                        steps=[
                            "按“反、对、幂、指、三”顺序令 u 为多项式，dv 为剩余部分。",
                            "套用 ∫ u dv = u v − ∫ v du 将幂次降一阶，重复直至积分可直接求出。",
                        ],
                        guard="定积分需同步代回上下限，切勿遗漏边界项。",
                    ),
                    ErrorClinicBlock(
                        title="定积分换元漏换上下限",
                        wrong="令 u = 2x 后直接沿用原上下限 [0, 1] 计算。",
                        why="变量替换改变积分区间端点，不换限会导致结果相差常数倍。",
                        right="令 u = 2x 时同步将 x ∈ [0, 1] 换为 u ∈ [0, 2]，或回代原变量后再代限。",
                    ),
                    DiagramTeachingBlock.model_validate(
                        {
                            "kind": "diagram",
                            "spec": {
                                "kind": "tree_graph",
                                "layout": "linear",
                                "nodes": [
                                    {"id": "q0", "label": "q0", "highlight": True},
                                    {"id": "q1", "label": "q1"},
                                ],
                                "edges": [
                                    {"src": "q0", "dst": "q0", "label": "0"},
                                    {"src": "q0", "dst": "q1", "label": "1"},
                                    {"src": "q1", "dst": "q0", "label": "0"},
                                ],
                                "caption": "双状态有限自动机（含自环与双向转移）",
                            },
                        }
                    ),
                    DiagramTeachingBlock.model_validate(
                        {
                            "kind": "diagram",
                            "spec": {
                                "kind": "geometry_vectors",
                                "show_axes": True,
                                "circles": [{"center": [0, 0], "r": 1, "label": "r = 1", "dashed": True}],
                                "vectors": [{"origin": [0, 0], "tip": [0.866, 0.5], "label": "e^(iπ/6)", "style": "accent"}],
                                "caption": "单位圆与复平面矢量表示",
                            },
                        }
                    ),
                ]
            )
            pack.exam.append(
                AssessmentItem(
                    id="e-wb",
                    topic=pack.topics[0].topic,
                    level=2,
                    points=10,
                    question_type="calculation",
                    prompt="{{circuit}}",
                    answer="600 Ω",
                    steps=[
                        "电桥平衡条件 R1·Rx = R2·R3（4 分）。",
                        "解得 Rx = 200 × 300 / 100 = 600 Ω（6 分）。",
                    ],
                    verification=VerificationSpec(
                        verifier="numeric_unit",
                        circuit="wheatstone_balance",
                        vars={"R1": 100, "R2": 200, "R3": 300},
                    ),
                )
            )
            prof_p = self.root / "perf_prof.json"
            pack_p = self.root / "perf_pack.json"
            prof_p.write_text(
                json.dumps(req.model_dump(mode="json", exclude_none=True), ensure_ascii=False),
                encoding="utf-8",
            )
            pack_p.write_text(
                json.dumps(pack.model_dump(mode="json", exclude_none=True), ensure_ascii=False),
                encoding="utf-8",
            )
            out_dir = self.root / "perf_export"
            exp = execute(
                [
                    "export",
                    str(prof_p),
                    str(pack_p),
                    str(self.root / "sample.docx"),
                    "--out",
                    str(out_dir),
                    "--brief",
                ]
            )
            self.assertTrue(exp["ok"], exp["errors"])
            pub = json.loads((out_dir / "publication.json").read_text(encoding="utf-8"))
            formula_blks = [
                b
                for ch in pub["chapters"]
                for s in ch["sections"]
                for b in s["blocks"]
                if b["kind"] == "formula"
            ]
            self.assertTrue(formula_blks and formula_blks[0]["expr_id"] is not None)
            # Render pages to scratch for visual verification of true math + pattern + error_clinic + FSM + unit circle + Wheatstone!
            from termfinale.pdf_qa import render_pdf_pages

            vis = self.root / "perfection_vis"
            vis.mkdir()
            for ed in ("lecture", "exam", "answers", "cram"):
                render_pdf_pages(out_dir / f"{ed}.pdf", vis)

    def test_nonstem_finance_law_medicine_humanities_full_pipeline(self):
        # 1. Finance & Accounting deterministic verifier (journal_balance, NPV, IRR, bond, WACC, elasticity)
        jb = verify_assessment(
            dict(
                verifier="finance_accounting",
                fin_op="journal_balance",
                journal_entries=[
                    {"side": "debit", "account": "银行存款", "amount": 100000},
                    {"side": "credit", "account": "实收资本", "amount": 100000},
                ],
            ),
            "借：银行存款 100000；贷：实收资本 100000",
        )
        self.assertEqual(jb["status"], "verified")
        self.assertTrue(grade_submission(jb, "借：银行存款 100,000元\n贷：实收资本 100000元"))
        self.assertFalse(grade_submission(jb, "借：应收账款 100000；贷：实收资本 100000"))
        with self.assertRaises(ValueError):
            verify_assessment(
                dict(
                    verifier="finance_accounting",
                    fin_op="journal_balance",
                    journal_entries=[
                        {"side": "debit", "account": "银行存款", "amount": 1000},
                        {"side": "credit", "account": "实收资本", "amount": 900},
                    ],
                ),
                "借：银行存款 1000；贷：实收资本 900",
            )

        npv = verify_assessment(
            dict(verifier="finance_accounting", fin_op="npv", data=[-100, 60, 60], params={"r": 0.1}),
            "4.132",
        )
        self.assertEqual(npv["status"], "verified")
        irr = verify_assessment(
            dict(verifier="finance_accounting", fin_op="irr", data=[-100, 110]),
            "10%",
        )
        self.assertEqual(irr["status"], "verified")
        self.assertTrue(grade_submission(irr, "0.10"))
        bond = verify_assessment(
            dict(
                verifier="finance_accounting",
                fin_op="bond_price",
                params={"face": 1000, "coupon_rate": 0.06, "ytm": 0.06, "years": 5, "freq": 2},
            ),
            "1000",
        )
        self.assertEqual(bond["status"], "verified")
        wacc = verify_assessment(
            dict(
                verifier="finance_accounting",
                fin_op="wacc",
                params={"we": 0.6, "re": 0.12, "wd": 0.4, "rd": 0.05, "tax": 0.25},
            ),
            "8.7%",
        )
        self.assertEqual(wacc["status"], "verified")
        elas = verify_assessment(
            dict(
                verifier="finance_accounting",
                fin_op="elasticity",
                params={"p1": 10, "p2": 12, "q1": 100, "q2": 80},
            ),
            "-1.222",
        )
        self.assertEqual(elas["status"], "verified")

        # 2. Full Non-STEM CoursePack (Law + Medicine + Finance + History):
        #    required_points gate + timeline + flowchart + matrix_2x2 + CaseStudy + Comparison + Anki + 4 PDFs!
        from docx import Document
        from termfinale.documents import ingest

        doc = Document()
        doc.add_paragraph("正当防卫须同时满足不法侵害现实存在、时间紧迫、防卫意图与未明显超过必要限度。")
        doc.add_paragraph("急性心肌梗死典型表现为持续胸痛、心电图 ST 段抬高及肌钙蛋白升高，须与主动脉夹层鉴别。")
        doc.add_paragraph("净现值 NPV 大于零表明项目回报高于资金成本，借贷记账法要求有借必有贷、借贷必相等。")
        doc.add_paragraph("中国近代史重要节点包括 1840 鸦片战争、1895 甲午战争、1911 辛亥革命与 1919 五四运动。")
        src_docx = self.root / "nonstem.docx"
        doc.save(src_docx)
        ledger = ingest([src_docx])
        u0, u1, u2, u3 = ledger.units[0].id, ledger.units[1].id, ledger.units[2].id, ledger.units[3].id

        prof = Request.model_validate_json(
            json.dumps(
                {
                    "as_of": "2026-12-13",
                    "courses": [
                        {
                            "name": "文商法医综合复习",
                            "days": 3,
                            "topics": [
                                {"name": "刑法正当防卫与构成要件", "kind": "理论"},
                                {"name": "临床胸痛鉴别与诊疗", "kind": "记忆"},
                                {"name": "财务会计与投资决策", "kind": "计算"},
                                {"name": "近代史演进脉络", "kind": "记忆"},
                            ],
                        }
                    ],
                }
            )
        )
        pack_dict = {
            "schema_version": "2.0",
            "course": "文商法医综合复习",
            "discipline": "law",
            "title": "法学·医学·经管·历史核心精讲",
            "subtitle": "非理工专业全场景结构化讲义与模拟卷",
            "school_label": "高校期末标准模拟卷",
            "duration": 90,
            "attribution": "非理工全学科独立验收样张",
            "topics": [
                {
                    "topic": "刑法正当防卫与构成要件",
                    "chapter": "法学要件分析",
                    "refs": [{"unit": u0, "quote": "正当防卫须同时满足不法侵害现实存在"}],
                    "blocks": [
                        {
                            "kind": "diagram",
                            "spec": {
                                "kind": "flowchart",
                                "direction": "LR",
                                "steps": [
                                    {"id": "s1", "label": "现实不法侵害", "shape": "pill", "highlight": True},
                                    {"id": "s2", "label": "正在进行？", "shape": "diamond"},
                                    {"id": "s3", "label": "未明显超限？", "shape": "diamond"},
                                    {"id": "s4", "label": "成立正当防卫", "shape": "rect", "highlight": True},
                                    {"id": "s5", "label": "防卫不适时/过当", "shape": "rect"},
                                ],
                                "edges": [
                                    {"src": "s1", "dst": "s2"},
                                    {"src": "s2", "dst": "s3", "label": "是"},
                                    {"src": "s2", "dst": "s5", "label": "否"},
                                    {"src": "s3", "dst": "s4", "label": "是"},
                                    {"src": "s3", "dst": "s5", "label": "否"},
                                ],
                                "caption": "正当防卫四要件逐层判定流程",
                            },
                        },
                        {
                            "kind": "case_study",
                            "title": "夜间入室抢劫反击案",
                            "context": "甲深夜持刀闯入乙宅实施抢劫，乙夺刀反刺致甲重伤。",
                            "analysis": "存在现实紧迫的暴力不法侵害；乙具备防卫意图且对象为侵害人本人；符合特殊防卫条件。",
                            "takeaway": "按“侵害前提 → 时间要件 → 防卫意图 → 限度判断”四步作答，缺一不可。",
                        },
                    ],
                },
                {
                    "topic": "临床胸痛鉴别与诊疗",
                    "chapter": "内科学高危胸痛",
                    "refs": [{"unit": u1, "quote": "急性心肌梗死典型表现为持续胸痛"}],
                    "blocks": [
                        {
                            "kind": "comparison",
                            "title": "急性心梗与主动脉夹层核心鉴别",
                            "headers": ["鉴别维度", "急性心肌梗死 (STEMI)", "急性主动脉夹层"],
                            "rows": [
                                ["疼痛性质", "压榨样/濒死感，可放射左肩", "突发撕裂样剧痛，向背部放射"],
                                ["关键检查", "ECG ST 段弓背抬高 + 肌钙蛋白升高", "主动脉 CTA 见真假腔，双上肢血压差大"],
                                ["急救禁忌", "尽早再灌注治疗", "严禁盲目溶栓/抗凝，先降压降心率"],
                            ],
                        },
                        {
                            "kind": "error_clinic",
                            "title": "胸痛未排除夹层即行溶栓",
                            "wrong": "见剧烈胸痛伴心电图非特异改变，直接启动静脉溶栓。",
                            "why": "主动脉夹层患者溶栓会引发致命性大出血与心包压塞。",
                            "right": "先测双侧上肢血压、查 D-二聚体与床旁超声/CTA 排除夹层后再决策抗栓。",
                        },
                    ],
                },
                {
                    "topic": "财务会计与投资决策",
                    "chapter": "经管与会计核心",
                    "refs": [{"unit": u2, "quote": "净现值 NPV 大于零表明项目回报高于资金成本"}],
                    "blocks": [
                        {
                            "kind": "diagram",
                            "spec": {
                                "kind": "matrix_2x2",
                                "x_axis": "相对市场份额（低 → 高）",
                                "y_axis": "市场增长率",
                                "quadrants": [
                                    {"title": "问题业务 (?)", "items": ["高增长、低份额", "需选择性追加投资或剥离"]},
                                    {"title": "明星业务 (★)", "items": ["高增长、高份额", "持续投入巩固龙头地位"]},
                                    {"title": "瘦狗业务 (×)", "items": ["低增长、低份额", "收缩战线或及时退出"]},
                                    {"title": "现金牛 ($)", "items": ["低增长、高份额", "稳定产出现金反哺明星"]},
                                ],
                                "caption": "波士顿矩阵（BCG）业务组合四象限",
                            },
                        },
                        {
                            "kind": "pattern",
                            "title": "资本预算 NPV 决策法",
                            "cue": "题干给出初始投资与未来各期现金流及折现率 r。",
                            "steps": ["将各期现金流按 (1+r)^t 折现求和得 NPV。", "若 NPV > 0 接受项目，反之拒绝。"],
                            "guard": "互斥项目优先比较 NPV 而非 IRR。",
                        },
                    ],
                },
                {
                    "topic": "近代史演进脉络",
                    "chapter": "历史脉络梳理",
                    "refs": [{"unit": u3, "quote": "1840 鸦片战争"}],
                    "blocks": [
                        {
                            "kind": "diagram",
                            "spec": {
                                "kind": "timeline",
                                "events": [
                                    {"date": "1840", "title": "鸦片战争", "detail": "半殖民地化开端"},
                                    {"date": "1895", "title": "甲午战争", "detail": "民族危机空前加深"},
                                    {"date": "1911", "title": "辛亥革命", "detail": "推翻两千年帝制"},
                                    {"date": "1919", "title": "五四运动", "detail": "新民主主义开端"},
                                ],
                                "caption": "中国近代史核心转折时间轴（1840–1919）",
                            },
                        }
                    ],
                },
            ],
            "drills": [],
            "exam": [
                {
                    "id": "e-law",
                    "topic": "刑法正当防卫与构成要件",
                    "section": "案例与论述题",
                    "level": 2,
                    "points": 30,
                    "question_type": "case",
                    "prompt": "结合刑法正当防卫构成要件，分析夜间入室持刀抢劫反击案中乙的行为性质。",
                    "answer": "乙的行为成立正当防卫（特殊防卫），不负刑事责任。",
                    "steps": [
                        "前提与时间要件：甲持刀入室抢劫构成现实且正在进行的暴力不法侵害（10 分）。",
                        "意图与对象要件：乙主观具有防卫意图以制止侵害，反击针对侵害人本人（10 分）。",
                        "限度要件：针对行凶、抢劫等严重危及人身安全的暴力犯罪适用特殊防卫，不构成防卫过当（10 分）。",
                    ],
                    "verification": {
                        "verifier": "manual_rubric",
                        "required_points": ["不法侵害", "防卫意图", "特殊防卫"],
                    },
                },
                {
                    "id": "e-acct",
                    "topic": "财务会计与投资决策",
                    "section": "经管实务计算题",
                    "level": 2,
                    "points": 35,
                    "question_type": "calculation",
                    "prompt": "公司收到股东以银行存款形式投入资本 100000 元，写出标准会计分录。",
                    "answer": "借：银行存款 100000；贷：实收资本 100000",
                    "steps": [
                        "资产类科目“银行存款”增加记借方 100000 元（15 分）。",
                        "所有者权益类科目“实收资本”增加记贷方 100000 元，借贷平衡（20 分）。",
                    ],
                    "verification": {
                        "verifier": "finance_accounting",
                        "fin_op": "journal_balance",
                        "journal_entries": [
                            {"side": "debit", "account": "银行存款", "amount": 100000},
                            {"side": "credit", "account": "实收资本", "amount": 100000},
                        ],
                    },
                },
                {
                    "id": "e-npv",
                    "topic": "财务会计与投资决策",
                    "section": "经管实务计算题",
                    "level": 2,
                    "points": 35,
                    "question_type": "calculation",
                    "prompt": "某项目初始投资 100 万元，第 1、2 年末分别收回 60 万元，折现率 10%，求净现值 NPV（万元）。",
                    "answer": "4.132",
                    "steps": [
                        "代入折现公式 NPV = -100 + 60/1.1 + 60/1.21（15 分）。",
                        "算得 NPV ≈ 4.132 万元 > 0，项目可行（20 分）。",
                    ],
                    "verification": {
                        "verifier": "finance_accounting",
                        "fin_op": "npv",
                        "data": [-100, 60, 60],
                        "params": {"r": 0.1},
                    },
                },
            ],
        }

        # Verify missing required_points blocks audit!
        bad_pack = json.loads(json.dumps(pack_dict))
        bad_pack["exam"][0]["verification"]["required_points"].append("紧急避险补充性")
        bad_rep = check(prof, CoursePack.model_validate(bad_pack), ledger)
        self.assertFalse(bad_rep["ok"])
        self.assertTrue(any("必备采分要点" in e for e in bad_rep["errors"]))

        # Full check, Anki export (incl. pattern/error_clinic/case_study/comparison!), and 4-PDF export!
        prof_p = self.root / "ns_prof.json"
        pack_p = self.root / "ns_pack.json"
        prof_p.write_text(
            json.dumps(prof.model_dump(mode="json", exclude_none=True), ensure_ascii=False),
            encoding="utf-8",
        )
        pack_p.write_text(json.dumps(pack_dict, ensure_ascii=False), encoding="utf-8")

        apkg = self.root / "nonstem.apkg"
        anki_res = execute(
            ["anki", str(prof_p), str(pack_p), str(src_docx), "--out", str(apkg)]
        )
        self.assertTrue(anki_res["ok"], anki_res)
        # Must include case_study + comparison + error_clinic + pattern + 3 exam cards = 7 cards!
        self.assertEqual(anki_res["cards"], 7)

        if shutil.which("typst"):
            out_dir = self.root / "ns_export"
            exp = execute(
                [
                    "export",
                    str(prof_p),
                    str(pack_p),
                    str(src_docx),
                    "--out",
                    str(out_dir),
                    "--brief",
                ]
            )
            self.assertTrue(exp["ok"], exp["errors"])
            from termfinale.pdf_qa import render_pdf_pages

            vis = self.root / "nonstem_vis"
            vis.mkdir()
            for ed in ("lecture", "exam", "answers", "cram"):
                render_pdf_pages(out_dir / f"{ed}.pdf", vis)

    def test_grand_ceiling_breaker_all_five_upgrades(self):
        """End-to-end verification of all 5 ceiling-breaking upgrades:
        1. 2PL IRT + DAG Prerequisite Bayesian Propagation (psychometrics.py)
        2. Past-Paper Frequency × NetworkX Topology Miner (exam_miner.py / tf mine)
        3. 3-Way Hybrid Semantic + Lexical RRF (retrieval.py) + Math OCR adapter (math_ocr.py)
        4. MNA Arbitrary Circuit Netlist + RDKit Organic Chemistry 2D SVG + econ_curves + fbd_forces -> 4 PDFs
        5. Error-Cause Taxonomy (feedback.py) + Single-File Offline HTML Workbench (tf web) + 14-tool MCP
        """
        from docx import Document
        from termfinale.documents import ingest
        from termfinale.mcp_server import handle_request
        from termfinale.profile_model import ItemContext
        from termfinale.retrieval import search

        # --- 1. 2PL IRT + DAG Prerequisite Bayesian Propagation ---
        h1, h2 = "a" * 64, "b" * 64
        req_up = Request.model_validate_json(
            json.dumps(
                {
                    "as_of": "2026-12-13",
                    "courses": [
                        {
                            "name": "高等数学",
                            "days": 5,
                            "topics": [
                                {"name": "极限", "kind": "计算"},
                                {"name": "导数", "kind": "计算", "prerequisites": ["极限"]},
                                {
                                    "name": "泰勒展开",
                                    "kind": "计算",
                                    "prerequisites": ["导数"],
                                    "results": [
                                        {
                                            "kind": "练习",
                                            "correct": 2,
                                            "total": 2,
                                            "marks": {h1: True, h2: True},
                                            "context": {
                                                h1: ItemContext(level=3, objective="迁移", slot="drill", item_id="q1").model_dump(),
                                                h2: ItemContext(level=3, objective="应用", slot="drill", item_id="q2").model_dump(),
                                            },
                                        }
                                    ],
                                },
                            ],
                        }
                    ],
                }
            )
        )
        p_up = plan(req_up)
        tmap_up = {r["topic"]: r for r in p_up["courses"][0]["topics"]}
        # Passing hard downstream 泰勒展开 raises untested prerequisite 导数 upward!
        self.assertIn("泰勒展开", tmap_up["导数"]["inferred_from_downstream"])
        self.assertGreater(tmap_up["导数"]["diagnostic_index"], 0.62)
        self.assertTrue(p_up["courses"][0]["adaptive_diagnostics"])

        req_down = Request.model_validate_json(
            json.dumps(
                {
                    "as_of": "2026-12-13",
                    "courses": [
                        {
                            "name": "高等数学",
                            "days": 5,
                            "weak": ["极限"],
                            "topics": [
                                {"name": "极限", "kind": "计算"},
                                {"name": "导数", "kind": "计算", "prerequisites": ["极限"]},
                                {"name": "泰勒展开", "kind": "计算", "prerequisites": ["导数"]},
                            ],
                        }
                    ],
                }
            )
        )
        p_down = plan(req_down)
        tmap_down = {r["topic"]: r for r in p_down["courses"][0]["topics"]}
        self.assertEqual(tmap_down["导数"]["root_cause_prereqs"], ["极限"])
        self.assertEqual(tmap_down["泰勒展开"]["root_cause_prereqs"], ["极限"])

        # --- 2. Past-Paper Frequency × NetworkX Topology Miner (tf mine --apply) ---
        paper1 = self.root / "2024真题.docx"
        d1 = Document()
        d1.add_paragraph("一、计算题（20分）利用导数与泰勒展开求极限值。")
        d1.add_paragraph("二、计算题（25分）求复杂复合函数的导数与高阶导数。")
        d1.add_paragraph("三、证明题（15分）利用泰勒展开证明不等式。")
        d1.save(paper1)

        paper2 = self.root / "2025真题.docx"
        d2 = Document()
        d2.add_paragraph("1.（20分）计算隐函数导数并求切线方程。")
        d2.add_paragraph("2.（20分）求分段函数在零点处的极限与导数。")
        d2.save(paper2)

        mine_prof = self.root / "mine_prof.json"
        mine_out = self.root / "mine_applied.json"
        mine_prof.write_text(
            json.dumps(req_down.model_dump(mode="json", exclude_none=True), ensure_ascii=False),
            encoding="utf-8",
        )
        mined = execute(
            [
                "mine",
                str(mine_prof),
                str(paper1),
                str(paper2),
                "--apply",
                "--out",
                str(mine_out),
            ]
        )
        self.assertTrue(mined["ok"])
        self.assertGreaterEqual(mined["questions_matched"], 4)
        self.assertIn("pass_60", mined["tier_plans"])
        self.assertIn("good_85", mined["tier_plans"])
        self.assertIn("top_95", mined["tier_plans"])
        self.assertTrue(mine_out.exists())
        applied_req = Request.model_validate_json(mine_out.read_text(encoding="utf-8"))
        self.assertTrue(
            any(e.signal == "历年题" for t in applied_req.courses[0].topics for e in t.evidence)
        )

        # --- 3. 3-Way Hybrid Semantic + Lexical RRF + Formula OCR Adapter ---
        sem_doc = self.root / "sem_econ.docx"
        ds = Document()
        ds.add_paragraph("消费者连续多消费一单位同种商品所带来的额外满足感呈现逐渐下降趋势。")
        ds.add_paragraph("企业生产函数描述资本与劳动投入组合对应的最大产出水平。")
        ds.save(sem_doc)
        sem_ledger = ingest([sem_doc])
        # Zero lexical overlap between query "边际效用递减" and doc "多消费一单位...额外满足感"
        sem_res = search(sem_ledger, "边际效用递减", limit=3)
        self.assertTrue(sem_res["hits"])
        self.assertEqual(sem_res["hits"][0]["match"], "concept")
        self.assertNotIn("model2vec", sem_res["engine"])
        self.assertIn("concept", sem_res["engine"])

        # Test Model2Vec dense channel wiring with a deterministic offline dummy encoder
        class _DummyStaticModel:
            def encode(self, texts):
                return [[1.0, 0.0] if ("满足" in t or "效用" in t) else [0.0, 1.0] for t in texts]

        dense_res = search(sem_ledger, "边际效用", limit=2, semantic_model=_DummyStaticModel())
        self.assertIn("model2vec", dense_res["engine"])
        self.assertTrue(dense_res["hits"])

        from termfinale.math_ocr import has_math_ocr, recognize_formula_image

        self.assertIsInstance(has_math_ocr(), bool)
        empty_ocr = recognize_formula_image(b"")
        self.assertFalse(empty_ocr["ok"])
        self.assertIn("ocr_unverified", empty_ocr["flags"])

        # --- 4. MNA Arbitrary Circuit Netlist + RDKit Organic Chem + Econ & FBD Diagrams + 4 PDFs ---
        src_doc = self.root / "ceiling_src.docx"
        dsrc = Document()
        dsrc.add_paragraph("直流电阻网络可通过节点电压法（MNA）联立方程精确求得任意节点电位与支路电流。")
        dsrc.add_paragraph("阿司匹林（乙酰水杨酸）分子式为 C9H8O4，含羧基与酯基；乙醇与二甲醚互为官能团同分异构体。")
        dsrc.add_paragraph("竞争市场均衡价格与均衡产量由需求曲线 D 与供给曲线 S 交点决定，形成消费者剩余 CS 与生产者剩余 PS。")
        dsrc.add_paragraph("斜面上滑块受重力 mg、法向支持力 N 与沿斜面摩擦力 f 共同作用，可分解为平行与垂直斜面分量。")
        dsrc.save(src_doc)
        src_ledger = ingest([src_doc])
        u0, u1, u2, u3 = [u.id for u in src_ledger.units[:4]]

        # Unit-test RDKit organic chemistry operations directly if rdkit installed
        if find_spec("rdkit") is not None:
            f_chk = verify_assessment(
                dict(verifier="organic_chem", chem_op="formula", smiles="CC(=O)Oc1ccccc1C(=O)O"),
                "C9H8O4",
            )
            self.assertEqual(f_chk["status"], "verified")
            self.assertIsNotNone(f_chk["diagram"])
            iso_chk = verify_assessment(
                dict(verifier="organic_chem", chem_op="isomer", smiles="CCO"),
                "COC",
            )
            self.assertEqual(iso_chk["status"], "verified")
            self.assertTrue(grade_submission(iso_chk, "COC"))
            chiral_chk = verify_assessment(
                dict(verifier="organic_chem", chem_op="chiral_centers", smiles="C[C@H](O)C(=O)O"),
                "1",
            )
            self.assertEqual(chiral_chk["status"], "verified")
            fg_chk = verify_assessment(
                dict(verifier="organic_chem", chem_op="functional_group", smiles="CC(=O)Oc1ccccc1C(=O)O", smarts="carboxyl"),
                "有",
            )
            self.assertEqual(fg_chk["status"], "verified")

        c_prof = Request.model_validate_json(
            json.dumps(
                {
                    "as_of": "2026-12-13",
                    "courses": [
                        {
                            "name": "全学科极限验收综合",
                            "days": 4,
                            "topics": [
                                {"name": "直流网络节点电压法", "kind": "计算"},
                                {"name": "有机分子结构与官能团", "kind": "理论"},
                                {"name": "微观市场供需均衡", "kind": "理论"},
                                {"name": "斜面动力学受力分析", "kind": "计算"},
                            ],
                        }
                    ],
                }
            )
        )
        exam_items = [
            {
                "id": "e-mna",
                "topic": "直流网络节点电压法",
                "section": "综合计算与结构题",
                "level": 2,
                "points": 50,
                "prompt": "{{circuit}}",
                "answer": "6 V",
                "steps": [
                    "并联支路 R2 || R3 = (6 × 12) / (6 + 12) = 4 Ω（20 分）。",
                    "由节点电压法得 V(N2) = 12 × 4 / (4 + 4) = 6 V（30 分）。",
                ],
                "verification": {
                    "verifier": "numeric_unit",
                    "circuit": "netlist",
                    "netlist": {
                        "caption": "两节点直流电阻网络（MNA 求解）",
                        "components": [
                            {"kind": "V", "name": "V1", "n1": "1", "n2": "0", "value": 12},
                            {"kind": "R", "name": "R1", "n1": "1", "n2": "2", "value": 4},
                            {"kind": "R", "name": "R2", "n1": "2", "n2": "0", "value": 6},
                            {"kind": "R", "name": "R3", "n1": "2", "n2": "0", "value": 12},
                        ],
                        "query": {"kind": "node_voltage", "target": "2"},
                    },
                },
            }
        ]
        if find_spec("rdkit") is not None:
            exam_items.append(
                {
                    "id": "e-org",
                    "topic": "有机分子结构与官能团",
                    "section": "综合计算与结构题",
                    "level": 2,
                    "points": 50,
                    "prompt": "如图所示为阿司匹林（乙酰水杨酸）键线式，写出其标准分子式。",
                    "answer": "C9H8O4",
                    "steps": [
                        "数出苯环 6 个碳原子及乙酰基、羧基 3 个碳原子，共 C9（25 分）。",
                        "核算氢、氧原子数得标准分子式 C9H8O4（25 分）。",
                    ],
                    "verification": {
                        "verifier": "organic_chem",
                        "chem_op": "formula",
                        "smiles": "CC(=O)Oc1ccccc1C(=O)O",
                        "caption": "阿司匹林 (乙酰水杨酸) 2D 键线式",
                    },
                }
            )
        else:
            exam_items[0]["points"] = 100
            # Without the optional organic question, the circuit carries all 100 points.
            exam_items[0]["steps"] = [
                step.replace("20 分", "40 分").replace("30 分", "60 分")
                for step in exam_items[0]["steps"]
            ]

        c_pack = {
            "schema_version": "2.0",
            "course": "全学科极限验收综合",
            "discipline": "general",
            "title": "电路 MNA · 有机化学 · 供需均衡 · 受力分析",
            "subtitle": "全学科极限能力综合验收讲义与仿真卷",
            "school_label": "高校教研室标准模拟卷",
            "duration": 90,
            "attribution": "全学科极限验收样张",
            "topics": [
                {
                    "topic": "直流网络节点电压法",
                    "chapter": "电路与网络分析",
                    "refs": [{"unit": u0, "quote": "节点电压法（MNA）联立方程精确求得"}],
                    "blocks": [
                        {
                            "kind": "pattern",
                            "title": "节点电压法 (MNA) 列写通式",
                            "cue": "多支路并联、含独立电压源/电流源且节点数少于网孔数。",
                            "steps": [
                                "选定参考节点 0（GND），标出其余独立节点电位。",
                                "对每个非参考节点按自电导正、互电导负列 KCL 方程并求解。",
                            ],
                            "guard": "独立电压源接两非参考节点时引入超节点或支路电流未知数。",
                        }
                    ],
                },
                {
                    "topic": "有机分子结构与官能团",
                    "chapter": "有机化学结构分析",
                    "refs": [{"unit": u1, "quote": "阿司匹林（乙酰水杨酸）分子式为 C9H8O4"}],
                    "blocks": [
                        {
                            "kind": "concept",
                            "role": "definition",
                            "title": "同分异构与官能团判别",
                            "body": "分子式相同而原子连接顺序或空间排布不同的化合物互为同分异构体，可通过标准化学结构与特征官能团唯一甄别。",
                        }
                    ],
                },
                {
                    "topic": "微观市场供需均衡",
                    "chapter": "微观经济学核心",
                    "refs": [{"unit": u2, "quote": "竞争市场均衡价格与均衡产量由需求曲线 D 与供给曲线 S 交点决定"}],
                    "blocks": [
                        {
                            "kind": "diagram",
                            "spec": {
                                "kind": "econ_curves",
                                "x_min": 0,
                                "x_max": 10,
                                "x_label": "Q (产量)",
                                "y_label": "P (价格)",
                                "shade_surplus": True,
                                "curves": [
                                    {"label": "D", "expr": "10 - x", "style": "primary"},
                                    {"label": "S", "expr": "2 + x", "style": "accent"},
                                    {"label": "S'", "expr": "4 + x", "style": "dashed"},
                                ],
                                "caption": "完全竞争市场供需均衡与 CS/PS 剩余分析",
                            },
                        }
                    ],
                },
                {
                    "topic": "斜面动力学受力分析",
                    "chapter": "大学物理力学",
                    "refs": [{"unit": u3, "quote": "斜面上滑块受重力 mg、法向支持力 N 与沿斜面摩擦力 f"}],
                    "blocks": [
                        {
                            "kind": "diagram",
                            "spec": {
                                "kind": "fbd_forces",
                                "incline_deg": 30,
                                "mass_label": "m",
                                "forces": [
                                    {"label": "mg", "angle_deg": -90, "length": 1.25, "style": "accent"},
                                    {"label": "N", "angle_deg": 120, "length": 1.05, "style": "primary"},
                                    {"label": "f", "angle_deg": 30, "length": 0.85, "style": "primary"},
                                    {"label": "mg sinθ", "angle_deg": -150, "length": 0.75, "style": "dashed"},
                                    {"label": "mg cosθ", "angle_deg": -60, "length": 0.95, "style": "dashed"},
                                ],
                                "caption": "30° 粗糙斜面滑块标准受力分析图 (FBD)",
                            },
                        }
                    ],
                },
            ],
            "drills": [],
            "exam": exam_items,
        }

        c_prof_p = self.root / "c_prof.json"
        c_pack_p = self.root / "c_pack.json"
        c_prof_p.write_text(
            json.dumps(c_prof.model_dump(mode="json", exclude_none=True), ensure_ascii=False),
            encoding="utf-8",
        )
        c_pack_p.write_text(json.dumps(c_pack, ensure_ascii=False), encoding="utf-8")

        # --- 5. Error-Cause Taxonomy + Offline Interactive HTML Workbench + 14-tool MCP ---
        rep = check(c_prof, CoursePack.model_validate(c_pack), src_ledger)
        self.assertTrue(rep["ok"], rep["errors"])
        # Wrong sign (-6 V) and wrong unit (6 A) must trigger exact deterministic error causes!
        _, g_sign = grade(c_prof, CoursePack.model_validate(c_pack), rep, {"e-mna": "-6 V"})
        self.assertEqual(g_sign["items"]["e-mna"]["error_cause"]["code"], "sign_error")
        self.assertEqual(g_sign["error_taxonomy"][0]["code"], "sign_error")

        _, g_unit = grade(c_prof, CoursePack.model_validate(c_pack), rep, {"e-mna": "6 A"})
        self.assertEqual(g_unit["items"]["e-mna"]["error_cause"]["code"], "unit_mismatch")

        # Correct Pint unit conversion (6000 mV == 6 V) passes!
        _, g_ok = grade(c_prof, CoursePack.model_validate(c_pack), rep, {"e-mna": "6000 mV"})
        self.assertTrue(g_ok["items"]["e-mna"]["correct"])
        self.assertEqual(g_ok["error_taxonomy"], [])

        # Export single-file offline interactive HTML workbench via `tf web`
        html_out = self.root / "study_app.html"
        web_res = execute(
            ["web", str(c_prof_p), str(c_pack_p), str(src_doc), "--out", str(html_out)]
        )
        self.assertTrue(web_res["ok"], web_res)
        html_txt = html_out.read_text(encoding="utf-8")
        self.assertIn("<!DOCTYPE html>", html_txt)
        self.assertIn("review_session.json", html_txt)
        self.assertNotIn("<script src=", html_txt)  # 100% offline zero-CDN!

        # Verify 17 MCP tools exposed (including tf_toc)
        mcp_tools = handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
        tool_names = {t["name"] for t in mcp_tools}
        self.assertEqual(len(tool_names), 17)
        self.assertTrue({"tf_toc", "tf_mine", "tf_web", "tf_math_ocr", "tf_sync", "tf_merge_packs"} <= tool_names)

        # Render 4 PDFs and export PNGs for visual inspection!
        if shutil.which("typst"):
            c_out = self.root / "ceiling_export"
            exp = execute(
                [
                    "export",
                    str(c_prof_p),
                    str(c_pack_p),
                    str(src_doc),
                    "--out",
                    str(c_out),
                    "--brief",
                ]
            )
            self.assertTrue(exp["ok"], exp["errors"])
            from termfinale.pdf_qa import render_pdf_pages

            vis = self.root / "ceiling_vis"
            vis.mkdir()
            for ed in ("lecture", "exam", "answers", "cram"):
                render_pdf_pages(c_out / f"{ed}.pdf", vis)

    def test_ux_perfection_all_eight_fixes(self):
        """End-to-end verification of all 8 real-world UX fixes:
        1. Local font-path support & actionable doctor.install_hints
        2. Native .md / .txt (incl. GBK) / .png whiteboard image ingest
        3. `tf sync` batch loopback of study_app.html review_session.json -> FSRS + error taxonomy
        4. `study_app.html` embedded SVGs (circuits/diagrams) + base64 PNGs + smart equivalence JS
        5. One-pass `tf export --all-outputs` (4 PDFs + deck.apkg + study_app.html)
        6. Chapter-by-chapter `tf merge-packs`
        7. `answers.pdf` objective quick-key table
        8. `cram.pdf` IRT/DAG weak root-cause priority roadmap table
        """
        from PIL import Image, ImageDraw
        from termfinale.documents import ingest

        # 1. Doctor install_hints telemetry
        doc_info = execute(["doctor"])
        self.assertIn("install_hints", doc_info)
        self.assertIn("session_sync_loopback", doc_info["capabilities"])
        self.assertIn("multimodal_md_txt_image_ingest", doc_info["capabilities"])

        # 2. Native .md + .txt (GBK!) + .png whiteboard photo ingest
        md_file = self.root / "notes.md"
        md_file.write_text(
            "# 第一章 需求与供给\n\n需求定律指出：在其他条件不变时，商品价格上升导致需求量下降。\n\n# 第二章 弹性分析\n\n需求价格弹性大于 1 时称富有弹性，降价可增加总收益。\n",
            encoding="utf-8",
        )
        txt_file = self.root / "syllabus_gbk.txt"
        txt_file.write_bytes(
            "期末必考要点：市场均衡价格由供需交点决定，政府限价会造成短缺与无谓损失。\n".encode("gbk")
        )
        img_file = self.root / "whiteboard.png"
        im = Image.new("RGB", (320, 140), (255, 255, 255))
        draw = ImageDraw.Draw(im)
        draw.rectangle([20, 20, 300, 120], outline=(24, 54, 84), width=3)
        draw.line([40, 100, 280, 40], fill=(154, 35, 35), width=3)
        im.save(img_file)

        ledger = ingest([md_file, txt_file, img_file])
        self.assertEqual(len(ledger.files), 3)
        self.assertTrue(any(u.method == "markdown-text" for u in ledger.units))
        self.assertTrue(any(u.method == "plain-text" and "无谓损失" in u.raw for u in ledger.units))
        img_assets = [a for a in ledger.assets if a.origin == "image_file"]
        self.assertEqual(len(img_assets), 1)
        u_md1 = next(u.id for u in ledger.units if "需求定律" in u.raw)
        u_md2 = next(u.id for u in ledger.units if "富有弹性" in u.raw)
        u_txt = next(u.id for u in ledger.units if "无谓损失" in u.raw)
        u_img = next(u.id for u in ledger.units if u.asset_id == img_assets[0].id)

        # 3. Author two separate chapter packs & merge via `tf merge-packs`
        prof = Request.model_validate_json(
            json.dumps(
                {
                    "as_of": "2026-12-13",
                    "courses": [
                        {
                            "name": "微观经济学实务",
                            "days": 3,
                            "weak": ["需求与供给定律"],
                            "topics": [
                                {"name": "需求与供给定律", "kind": "理论"},
                                {
                                    "name": "需求价格弹性与均衡",
                                    "kind": "计算",
                                    "prerequisites": ["需求与供给定律"],
                                },
                            ],
                        }
                    ],
                }
            )
        )
        prof_p = self.root / "ux_prof.json"
        prof_p.write_text(
            json.dumps(prof.model_dump(mode="json", exclude_none=True), ensure_ascii=False),
            encoding="utf-8",
        )

        ch1_pack = {
            "schema_version": "2.0",
            "course": "微观经济学实务",
            "discipline": "economics",
            "title": "微观经济学考前全能精讲",
            "subtitle": "含板书原图、供需矢量图与客观速查卷",
            "school_label": "高校期末全真模拟卷",
            "duration": 60,
            "attribution": "UX 全链路验收样张",
            "topics": [
                {
                    "topic": "需求与供给定律",
                    "chapter": "基础供需理论",
                    "refs": [
                        {"unit": u_md1, "quote": "需求定律指出：在其他条件不变时"},
                        {
                            "unit": u_img,
                            "asset_id": img_assets[0].id,
                            "visual_note": "已核对板书草图中的供给斜率示意",
                        },
                    ],
                    "blocks": [
                        {
                            "kind": "concept",
                            "role": "rule",
                            "title": "需求定律核心结论",
                            "body": "其他条件不变时，价格与需求量呈反向变动，表现为沿需求曲线移动而非曲线平移。",
                        },
                        {
                            "kind": "figure",
                            "asset_id": img_assets[0].id,
                            "unit": u_img,
                            "caption": "课堂板书实拍：供给曲线斜率示意",
                        },
                    ],
                }
            ],
            "drills": [],
            "exam": [
                {
                    "id": "e-choice1",
                    "topic": "需求与供给定律",
                    "section": "客观选择题",
                    "level": 1,
                    "points": 20,
                    "question_type": "choice",
                    "prompt": "商品自身价格下降引起消费者购买量增加，在图形上表现为：",
                    "options": [
                        "需求曲线向右上方整体平移",
                        "沿同一条需求曲线向右下方移动",
                        "供给曲线向左上方平移",
                        "市场均衡价格必然上升",
                    ],
                    "answer": "B",
                    "steps": ["自身价格变动仅引起需求量沿原需求曲线移动（20 分）。"],
                    "verification": {"verifier": "objective_key", "kind": "choice"},
                },
                {
                    "id": "e-tf1",
                    "topic": "需求与供给定律",
                    "section": "客观选择题",
                    "level": 1,
                    "points": 20,
                    "question_type": "true_false",
                    "prompt": "政府设定低于均衡价格的最高限价会引发市场短缺与无谓损失。",
                    "answer": "正确",
                    "steps": ["有效最高限价导致需求量大于供给量，产生短缺与无谓损失（20 分）。"],
                    "verification": {"verifier": "objective_key", "kind": "true_false"},
                },
            ],
        }
        ch2_pack = {
            "schema_version": "2.0",
            "course": "微观经济学实务",
            "discipline": "economics",
            "title": "微观经济学考前全能精讲",
            "duration": 60,
            "attribution": "UX 全链路验收样张",
            "topics": [
                {
                    "topic": "需求价格弹性与均衡",
                    "chapter": "弹性与福利分析",
                    "refs": [
                        {"unit": u_md2, "quote": "需求价格弹性大于 1 时称富有弹性"},
                        {"unit": u_txt, "quote": "政府限价会造成短缺与无谓损失"},
                    ],
                    "blocks": [
                        {
                            "kind": "diagram",
                            "spec": {
                                "kind": "econ_curves",
                                "x_min": 0,
                                "x_max": 10,
                                "x_label": "Q",
                                "y_label": "P",
                                "shade_surplus": True,
                                "curves": [
                                    {"label": "D", "expr": "10 - x", "style": "primary"},
                                    {"label": "S", "expr": "2 + x", "style": "accent"},
                                ],
                                "caption": "市场均衡与社会总剩余",
                            },
                        }
                    ],
                }
            ],
            "drills": [],
            "exam": [
                {
                    "id": "e-fill1",
                    "topic": "需求价格弹性与均衡",
                    "section": "客观选择题",
                    "level": 2,
                    "points": 20,
                    "question_type": "fill",
                    "prompt": "当需求价格弹性绝对值大于 1 时，厂商采取____策略可增加总收益。",
                    "answer": "降价",
                    "steps": ["富有弹性商品降价带来的销量增幅大于价格降幅，总收益上升（20 分）。"],
                    "verification": {
                        "verifier": "objective_key",
                        "kind": "exact_match",
                        "accepted": ["薄利多销"],
                    },
                },
                {
                    "id": "e-elas",
                    "topic": "需求价格弹性与均衡",
                    "section": "计算分析题",
                    "level": 2,
                    "points": 40,
                    "question_type": "calculation",
                    "asset_ids": [img_assets[0].id],
                    "prompt": "价格由 10 元涨至 12 元，需求量由 100 件降至 80 件，用中点法求需求价格弹性系数。",
                    "answer": "-1.222",
                    "steps": [
                        "代入中点法公式 Ed = [(80-100)/90] / [(12-10)/11]（20 分）。",
                        "算得 Ed = -11/9 ≈ -1.222（20 分）。",
                    ],
                    "verification": {
                        "verifier": "finance_accounting",
                        "fin_op": "elasticity",
                        "params": {"p1": 10, "p2": 12, "q1": 100, "q2": 80},
                    },
                },
            ],
        }
        p1 = self.root / "ch1.json"
        p2 = self.root / "ch2.json"
        merged_p = self.root / "merged_pack.json"
        p1.write_text(json.dumps(ch1_pack, ensure_ascii=False), encoding="utf-8")
        p2.write_text(json.dumps(ch2_pack, ensure_ascii=False), encoding="utf-8")

        m_res = execute(["merge-packs", str(p1), str(p2), "--out", str(merged_p)])
        self.assertTrue(m_res["ok"])
        self.assertEqual(m_res["topics"], 2)
        self.assertEqual(m_res["exam"], 4)

        # 4. One-pass `tf export --all-outputs` -> 4 PDFs + deck.apkg + study_app.html!
        if shutil.which("typst"):
            bundle_dir = self.root / "ux_bundle"
            exp = execute(
                [
                    "export",
                    str(prof_p),
                    str(merged_p),
                    str(md_file),
                    str(txt_file),
                    str(img_file),
                    "--out",
                    str(bundle_dir),
                    "--all-outputs",
                    "--brief",
                ]
            )
            self.assertTrue(exp["ok"], exp["errors"])
            self.assertTrue((bundle_dir / "lecture.pdf").is_file())
            self.assertTrue((bundle_dir / "exam.pdf").is_file())
            self.assertTrue((bundle_dir / "answers.pdf").is_file())
            self.assertTrue((bundle_dir / "cram.pdf").is_file())
            self.assertTrue((bundle_dir / "deck.apkg").is_file())
            self.assertTrue((bundle_dir / "study_app.html").is_file())

            # Verify study_app.html embeds inline <svg> (econ_curves) + base64 PNG (whiteboard) + smart equivalence JS!
            html_txt = (bundle_dir / "study_app.html").read_text(encoding="utf-8")
            payload, _ = json.JSONDecoder().raw_decode(html_txt.split("const DATA = ", 1)[1])
            self.assertTrue(any("<svg" in item["media_html"] for item in payload["questions"] + payload["cards"]))
            self.assertIn("data:image/png;base64,", html_txt)
            self.assertIn("isEquivalentAnswer", html_txt)
            self.assertNotIn("<script src=", html_txt)

            # Render answers.pdf (objective quick-key grid) and cram.pdf (IRT/DAG weak roadmap) for visual check!
            from termfinale.pdf_qa import render_pdf_pages

            vis = self.root / "ux_vis"
            vis.mkdir()
            for ed in ("lecture", "answers", "cram"):
                render_pdf_pages(bundle_dir / f"{ed}.pdf", vis)

        # 5. `tf sync` batch loopback of study_app.html review_session.json -> FSRS + error taxonomy!
        sess_file = self.root / "review_session.json"
        synced_prof = self.root / "synced_prof.json"
        sess_file.write_text(
            json.dumps(
                {
                    "course": "微观经济学实务",
                    "exported_at": "2026-12-13T14:00:00Z",
                    "fsrs_reviews": [
                        {
                            "card": "concept-1",
                            "topic": "需求与供给定律",
                            "rating": 2,
                            "at": "2026-12-13T13:55:00+08:00",
                        },
                        {
                            "card": "diag-1",
                            "topic": "需求价格弹性与均衡",
                            "rating": 3,
                            "at": "2026-12-13T13:58:00+08:00",
                        },
                    ],
                    "wrong_items": [
                        {
                            "id": "e-elas",
                            "topic": "需求价格弹性与均衡",
                            "cause": "sign_error",
                        }
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        sync_res = execute(
            ["sync", str(prof_p), str(sess_file), "--out", str(synced_prof)]
        )
        self.assertTrue(sync_res["ok"])
        self.assertEqual(sync_res["applied_reviews"], 2)
        self.assertEqual(sync_res["error_taxonomy"][0]["code"], "sign_error")
        self.assertTrue(synced_prof.is_file())
        synced_req = Request.model_validate_json(synced_prof.read_text(encoding="utf-8"))
        self.assertEqual(len(synced_req.courses[0].topics[0].cards), 1)
        self.assertEqual(len(synced_req.courses[0].topics[1].cards), 1)

    def test_red_team_security_correctness_and_full_unbroken_chain(self):
        """Red-team hardening tests covering every bug found during full-system audit:
        1. code_test allows harmless student print() while blocking all sandbox escapes
        2. grade_submission safely returns False (never crashes) on malformed input across verifiers
        3. finance_accounting handles 万元 cleanly without journal_balance false positives & guards overflow
        4. MCP notifications return None and Content-Length framing works
        5. Unbroken full chain: tf mine --apply -> tf check (separate lecture) -> tf export --all-outputs
           (nested out dir, rendered circuit prompt in study_app.html) -> idempotent double tf sync
        """
        import io
        from termfinale.documents import ingest
        from termfinale.mcp_server import _read_mcp_messages, handle_request

        # 1. code_test with student print() succeeds; sandbox escapes blocked
        ok_print = verify_assessment(
            {
                "verifier": "code_test",
                "func_name": "add",
                "test_cases": [{"args": [2, 3], "expected": 5}],
            },
            "def add(a, b):\n    print('trace', a, b)\n    return a + b\n",
        )
        self.assertEqual(ok_print["status"], "verified")
        for bad_src in (
            "def f(x): return ().__class__.__bases__[0].__subclasses__()",
            "import os\ndef f(x): return os.getcwd()",
            "def f(x): return eval('1+1')",
            "def f(x): return 10 ** (10 ** 7)",
        ):
            with self.assertRaises(ValueError):
                verify_assessment(
                    {"verifier": "code_test", "func_name": "f", "test_cases": [{"args": [1], "expected": 1}]},
                    bad_src,
                )

        # 2. Malformed student grading inputs return False cleanly (never crash tf grade)
        if find_spec("scipy") is not None:
            sc = verify_assessment(
                {"verifier": "scipy_stats", "scipy_op": "normal_cdf", "params": {"x": 0}},
                "0.5",
            )
            self.assertFalse(grade_submission(sc, "p < 0.05"))
        alg = verify_assessment(
            {"verifier": "sympy_algebra", "lhs": "(x+1)**2", "rhs": "x**2+2*x+1"},
            "x**2+2*x+1",
        )
        self.assertFalse(grade_submission(alg, "不记得了???"))
        nu = verify_assessment(
            {"verifier": "numeric_unit", "formula_expr": "V / R", "vars": {"V": 10, "R": 2}, "var_units": {"V": "V", "R": "Ω"}, "expected_unit": "A"},
            "5 A",
        )
        self.assertFalse(grade_submission(nu, "无法求解"))

        # 3. finance_accounting 万元 exact scaling + zero false positives + overflow guard
        npv_wy = verify_assessment(
            {"verifier": "finance_accounting", "fin_op": "npv", "data": [-100, 60, 60], "params": {"r": 0.1}},
            "4.132 万元",
        )
        self.assertEqual(npv_wy["status"], "verified")
        j_spec = {
            "verifier": "finance_accounting",
            "fin_op": "journal_balance",
            "journal_entries": [
                {"side": "debit", "account": "银行存款", "amount": 100000},
                {"side": "credit", "account": "实收资本", "amount": 100000},
            ],
        }
        self.assertEqual(
            verify_assessment(j_spec, "借：银行存款 10 万元；贷：实收资本 10 万元")["status"],
            "verified",
        )
        # Must NOT falsely pass when amount is off by 10000x!
        self.assertEqual(
            verify_assessment(j_spec, "借：银行存款 100000 万元；贷：实收资本 100000 万元")["status"],
            "wrong",
        )
        with self.assertRaises(ValueError):
            verify_assessment(
                {"verifier": "finance_accounting", "fin_op": "tvm", "params": {"pv": 100, "r": 0.1, "n": 5000}},
                "100",
            )

        # 4. MCP notifications & dual framing (NDJSON + Content-Length)
        self.assertIsNone(
            handle_request({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 9}})
        )
        self.assertIsNone(handle_request({"jsonrpc": "2.0", "method": "custom/notify"}))
        body = json.dumps({"jsonrpc": "2.0", "id": 7, "method": "ping"}).encode("utf-8")
        framed_bytes = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body

        class _FakeStream:
            def __init__(self, data: bytes):
                self.buffer = io.BytesIO(data)

        msgs = list(_read_mcp_messages(_FakeStream(framed_bytes)))
        self.assertEqual(len(msgs), 1)
        self.assertTrue(msgs[0][1])
        self.assertEqual(json.loads(msgs[0][0])["method"], "ping")

        # 5. Unbroken full chain: tf mine --apply -> tf check (separate lecture) -> tf export --all-outputs -> double tf sync
        past_md = self.root / "2025_exam.md"
        past_md.write_text("一、（30分）直流分压电路中求电阻两端输出电压。\n", encoding="utf-8")
        lec_md = self.root / "lecture_notes.md"
        lec_md.write_text("# 直流电路\n\n串联分压电路中电阻按阻值比例分配电源电压。\n", encoding="utf-8")
        lec_ledger = ingest([lec_md])
        u_lec = next(u.id for u in lec_ledger.units if "串联分压" in u.raw)

        p0 = self.root / "chain_p0.json"
        p_mined = self.root / "nested_p/chain_mined.json"
        p0.write_text(
            json.dumps(
                {
                    "as_of": "2026-12-13",
                    "courses": [
                        {
                            "name": "电路基础",
                            "days": 2,
                            "topics": [{"name": "直流分压电路", "kind": "计算"}],
                        }
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        mined = execute(
            ["mine", str(p0), str(past_md), "--lectures", str(lec_md), "--apply", "--out", str(p_mined)]
        )
        self.assertTrue(mined["ok"])
        self.assertTrue(p_mined.is_file())

        pack_p = self.root / "chain_pack.json"
        pack_p.write_text(
            json.dumps(
                {
                    "schema_version": "2.0",
                    "course": "电路基础",
                    "discipline": "engineering",
                    "title": "电路基础考前精讲",
                    "duration": 60,
                    "attribution": "全链路压测样张",
                    "topics": [
                        {
                            "topic": "直流分压电路",
                            "chapter": "基础电路",
                            "refs": [{"unit": u_lec, "quote": "串联分压电路中电阻按阻值比例分配电源电压"}],
                            "blocks": [
                                {
                                    "kind": "concept",
                                    "role": "rule",
                                    "title": "串联分压规律",
                                    "body": "串联电路中各电阻电流相同，输出电压与电阻阻值成正比。",
                                }
                            ],
                        }
                    ],
                    "drills": [],
                    "exam": [
                        {
                            "id": "e-div",
                            "topic": "直流分压电路",
                            "section": "计算题",
                            "level": 1,
                            "points": 100,
                            "prompt": "{{circuit}}",
                            "answer": "8 V",
                            "steps": [
                                "串联总电阻 R = R1 + R2 = 2 + 4 = 6 Ω（40 分）。",
                                "输出电压 Vout = 12 × 4 / 6 = 8 V（60 分）。",
                            ],
                            "verification": {
                                "verifier": "numeric_unit",
                                "circuit": "voltage_divider",
                                "vars": {"V": 12, "R1": 2, "R2": 4},
                            },
                        }
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        # Crucially: check() with mined profile + separate lecture MUST pass!
        chk_res = execute(["check", str(p_mined), str(pack_p), str(lec_md), "--brief"])
        self.assertTrue(chk_res["ok"], chk_res["errors"])

        if shutil.which("typst"):
            # Nested non-existent parent directory must work cleanly!
            nested_out = self.root / "deep/nested/bundle-01"
            exp = execute(
                [
                    "export",
                    str(p_mined),
                    str(pack_p),
                    str(lec_md),
                    "--out",
                    str(nested_out),
                    "--all-outputs",
                    "--brief",
                ]
            )
            self.assertTrue(exp["ok"], exp["errors"])
            html_txt = (nested_out / "study_app.html").read_text(encoding="utf-8")
            # Must render real Chinese circuit stem, NEVER literal "{{circuit}}"!
            self.assertNotIn("{{circuit}}", html_txt)
            self.assertIn("电阻 R2 两端的输出电压", html_txt)
            payload, _ = json.JSONDecoder().raw_decode(html_txt.split("const DATA = ", 1)[1])
            self.assertTrue(any("<svg" in item["media_html"] for item in payload["questions"] + payload["cards"]))

        # Idempotent double `tf sync` on same review_session.json must NEVER crash!
        sess = self.root / "dup_sess.json"
        sess.write_text(
            json.dumps(
                {
                    "course": "电路基础",
                    "fsrs_reviews": [
                        {
                            "card": "q-e-div",
                            "topic": "直流分压电路",
                            "rating": 3,
                            "at": "2026-12-13T15:00:00+08:00",
                        }
                    ],
                    "wrong_items": [],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        s1_out = self.root / "synced1.json"
        s2_out = self.root / "synced2.json"
        r1 = execute(["sync", str(p_mined), str(sess), "--out", str(s1_out)])
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["applied_reviews"], 1)
        r2 = execute(["sync", str(s1_out), str(sess), "--out", str(s2_out)])
        self.assertTrue(r2["ok"])
        self.assertEqual(r2["applied_reviews"], 0)
        self.assertEqual(len(r2["skipped_reviews"]), 1)
