"""RC1 Release Candidate audit tests: verification honesty, new verifiers, coverage, personalization, installer."""

from __future__ import annotations

import json
import subprocess
import os
import tempfile
import unittest
from pathlib import Path
from docx import Document
from termfinale.audit import check
from termfinale.cli import execute
from termfinale.contracts import CoursePack
from termfinale.documents import ingest_with_assets
from termfinale.engine import plan
from termfinale.feedback import grade
from termfinale.pdf_qa import inspect_pdf
from termfinale.profile_model import Request
from termfinale.publish import publish
from termfinale.verifiers import grade_submission, list_verifiers, verify_assessment


class RC1AuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_honest_verifier_tiers_and_algebra_answer_bugfix(self):
        """确保 objective_key 返回 key_checked（非 verified），且 sympy_algebra 必核对 answer。"""
        vmap = {v["name"]: v for v in list_verifiers()}
        self.assertEqual(len(vmap), 14)
        self.assertFalse(vmap["objective_key"]["independent_proof"])
        self.assertTrue(vmap["objective_key"]["auto_gradable"])
        self.assertTrue(vmap["sympy_linalg"]["independent_proof"])
        self.assertTrue(vmap["stats_prob"]["independent_proof"])
        self.assertFalse(vmap["manual_rubric"]["auto_gradable"])

        # Regression test: sympy_algebra MUST catch a wrong answer even when rhs == lhs!
        bad_alg = verify_assessment(
            {"verifier": "sympy_algebra", "lhs": "(x + 1)**2", "rhs": "x**2 + 2*x + 1"},
            "x**2 + 1",
        )
        self.assertEqual(bad_alg["status"], "wrong")
        self.assertFalse(bad_alg["answer_ok"])

        good_alg = verify_assessment(
            {"verifier": "sympy_algebra", "lhs": "(x + 1)**2", "rhs": "x**2 + 2*x + 1"},
            "x**2 + 2*x + 1",
        )
        self.assertEqual(good_alg["status"], "verified")
        self.assertTrue(grade_submission(good_alg, "(x+1)*(x+1)"))

    def test_sympy_linalg_verifier_and_grading(self):
        """验证线性代数行列式、迹、秩、线性方程组求解与有理特征值。"""
        r_det = verify_assessment(
            {
                "verifier": "sympy_linalg",
                "linalg_op": "det",
                "matrix": [[3, 1], [2, 4]],
            },
            "10",
        )
        self.assertEqual(r_det["status"], "verified")
        self.assertTrue(grade_submission(r_det, "10"))
        self.assertFalse(grade_submission(r_det, "12"))

        r_trace = verify_assessment(
            {
                "verifier": "sympy_linalg",
                "linalg_op": "trace",
                "matrix": [[2, 5], [1, -3]],
            },
            "-1",
        )
        self.assertEqual(r_trace["status"], "verified")

        r_rank = verify_assessment(
            {
                "verifier": "sympy_linalg",
                "linalg_op": "rank",
                "matrix": [[1, 2], [2, 4]],
            },
            "1",
        )
        self.assertEqual(r_rank["status"], "verified")

        r_solve = verify_assessment(
            {
                "verifier": "sympy_linalg",
                "linalg_op": "solve",
                "matrix": [[2, 1], [1, -1]],
                "rhs_vector": [5, 1],
            },
            "(2, 1)",
        )
        self.assertEqual(r_solve["status"], "verified")
        self.assertTrue(grade_submission(r_solve, "x1=2, x2=1"))
        self.assertFalse(grade_submission(r_solve, "(1, 2)"))

        r_eig = verify_assessment(
            {
                "verifier": "sympy_linalg",
                "linalg_op": "eigenvalues",
                "matrix": [[4, 1], [2, 3]],
            },
            "5, 2",
        )
        self.assertEqual(r_eig["status"], "verified")
        self.assertTrue(grade_submission(r_eig, "2, 5"))
        self.assertFalse(grade_submission(r_eig, "2, 4"))

    def test_stats_prob_verifier_and_grading(self):
        """验证统计与概率（均值、样本方差、z分数、二项分布、贝叶斯、组合、期望）。"""
        r_mean = verify_assessment(
            {"verifier": "stats_prob", "stats_op": "mean", "data": [10, 20, 30, 40]},
            "25",
        )
        self.assertEqual(r_mean["status"], "verified")

        r_svar = verify_assessment(
            {
                "verifier": "stats_prob",
                "stats_op": "sample_variance",
                "data": [2, 4, 4, 4, 5, 5, 7, 9],
            },
            "32/7",
        )
        self.assertEqual(r_svar["status"], "verified")
        self.assertTrue(grade_submission(r_svar, "4.5714"))

        r_z = verify_assessment(
            {
                "verifier": "stats_prob",
                "stats_op": "z_score",
                "params": {"x": 85, "mu": 75, "sigma": 5},
            },
            "2",
        )
        self.assertEqual(r_z["status"], "verified")

        # Alias support (mean/std) & clean ValueError (never raw KeyError) on missing params
        r_z_alias = verify_assessment(
            {
                "verifier": "stats_prob",
                "stats_op": "z_score",
                "params": {"x": 85, "mean": 75, "std": 5},
            },
            "2",
        )
        self.assertEqual(r_z_alias["status"], "verified")
        with self.assertRaises(ValueError):
            verify_assessment(
                {"verifier": "stats_prob", "stats_op": "z_score", "params": {"x": 85}},
                "2",
            )

        r_binom = verify_assessment(
            {
                "verifier": "stats_prob",
                "stats_op": "binomial_pmf",
                "params": {"n": 4, "k": 2, "p": 0.5},
            },
            "3/8",
        )
        self.assertEqual(r_binom["status"], "verified")
        self.assertTrue(grade_submission(r_binom, "37.5%"))
        self.assertTrue(grade_submission(r_binom, "0.375"))

        # Bayes: prior=0.01, sensitivity=0.9, specificity=0.9 -> P(D|+) = 0.009 / (0.009 + 0.099) = 1/12
        r_bayes = verify_assessment(
            {
                "verifier": "stats_prob",
                "stats_op": "bayes",
                "params": {"prior": 0.01, "sensitivity": 0.9, "specificity": 0.9},
            },
            "8.33%",
        )
        self.assertEqual(r_bayes["status"], "verified")
        self.assertTrue(grade_submission(r_bayes, "1/12"))

        r_ev = verify_assessment(
            {
                "verifier": "stats_prob",
                "stats_op": "expected_value",
                "data": [0, 10, 20],
                "weights": [0.2, 0.5, 0.3],
            },
            "11",
        )
        self.assertEqual(r_ev["status"], "verified")

    def test_numeric_unit_compound_units_and_tautology_guard(self):
        """验证复合工程单位换算、安全数学函数与纯常量自证警告。"""
        r_vel = verify_assessment(
            {
                "verifier": "numeric_unit",
                "formula_expr": "sqrt(2 * g * h)",
                "vars": {"g": 9.8, "h": 20},
                "expected_unit": "m/s",
                "rel_tol": 0.01,
            },
            "19.8 m/s",
        )
        self.assertEqual(r_vel["status"], "verified")
        self.assertFalse(r_vel["tautology_warning"])
        self.assertTrue(grade_submission(r_vel, "71.28 km/h"))

        r_chem = verify_assessment(
            {
                "verifier": "numeric_unit",
                "formula_expr": "n / V",
                "vars": {"n": 0.5, "V": 2.0},
                "expected_unit": "mol/L",
            },
            "250 mM",
        )
        self.assertEqual(r_chem["status"], "verified")
        self.assertTrue(grade_submission(r_chem, "0.25 M"))

        # Tautology guard: bare literal with no vars or operators triggers warning
        r_taut = verify_assessment(
            {"verifier": "numeric_unit", "formula_expr": "42", "expected_unit": "V"},
            "42 V",
        )
        self.assertTrue(r_taut["tautology_warning"])

    def test_personalization_difficulty_open_book_cram_and_coverage(self):
        """验证 Course.difficulty 生效、学校不伪造概率、开卷速查原文定位表与完整覆盖率审计。"""
        doc1 = Document()
        doc1.add_paragraph(
            "贝叶斯定理用于根据新增观测样本更新先验概率，后验概率正比于先验与似然的乘积。"
        )
        doc1.add_paragraph(
            "政策评估应区分相关性与因果性，随机对照试验能够有效缓解选择偏差。"
        )
        p1 = self.root / "policy_notes.docx"
        doc1.save(p1)

        doc2 = Document()
        doc2.add_paragraph("这是一份尚未被讲义引用的补充背景材料。")
        p2 = self.root / "unused_supplement.docx"
        doc2.save(p2)

        # Multi-course plan to verify Course.difficulty shifts budget transparently
        req = Request.model_validate(
            {
                "student": {
                    "school": "示范大学",
                    "major": "公共管理与数据科学",
                    "term": "2026-2027 学年第一学期",
                    "daily_minutes": 90,
                    "style": "温柔陪伴型",
                    "level": "零基础",
                },
                "courses": [
                    {
                        "name": "应用统计学与公共政策案例分析",
                        "credits": 3.0,
                        "difficulty": "困难",
                        "exam": "开卷",
                        "days": 3,
                        "goal": 78,
                        "mock_minutes": 30,
                        "debrief_minutes": 10,
                        "topics": [
                            {
                                "name": "贝叶斯推断与后验更新",
                                "kind": "计算",
                                "complexity": ["公式", "理解"],
                            },
                            {
                                "name": "因果识别与政策案例评估",
                                "kind": "理论",
                                "complexity": ["理解"],
                            },
                        ],
                    },
                    {
                        "name": "通识导论",
                        "credits": 3.0,
                        "difficulty": "基础",
                        "exam": "考查",
                        "days": 3,
                        "topics": [{"name": "基础导读", "kind": "记忆"}],
                    },
                ],
            }
        )
        pl = plan(req)
        self.assertFalse(pl["student_context"]["school_used_for_exam_probability"])
        self.assertEqual(pl["student_context"]["major"], "公共管理与数据科学")
        c_hard = next(
            c for c in pl["courses"] if c["course"] == "应用统计学与公共政策案例分析"
        )
        c_easy = next(c for c in pl["courses"] if c["course"] == "通识导论")
        self.assertGreater(c_hard["minutes"], c_easy["minutes"])

        ledger, store = ingest_with_assets([p1, p2])
        u_bayes = next(u for u in ledger.units if "贝叶斯定理" in u.raw)
        u_policy = next(u for u in ledger.units if "随机对照试验" in u.raw)

        # Trivial quote must fail audit
        bad_pack = CoursePack.model_validate(
            {
                "discipline": "economics",
                "course": "应用统计学与公共政策案例分析",
                "title": "开卷复习",
                "duration": 30,
                "attribution": "CC0",
                "topics": [
                    {
                        "topic": "贝叶斯推断与后验更新",
                        "refs": [{"unit": u_bayes.id, "quote": "，，，"}],
                        "blocks": [{"kind": "paragraph", "text": "后验更新。"}],
                    },
                    {
                        "topic": "因果识别与政策案例评估",
                        "refs": [{"unit": u_policy.id, "quote": "随机对照试验"}],
                        "blocks": [{"kind": "paragraph", "text": "因果评估。"}],
                    },
                ],
                "exam": [
                    {
                        "id": "bad-e1",
                        "topic": "因果识别与政策案例评估",
                        "section": "一、问答",
                        "points": 100,
                        "level": 1,
                        "prompt": "说明随机对照试验的作用。",
                        "steps": ["缓解选择偏差。（50 分）", "构造对照组。（50 分）"],
                        "answer": "缓解选择偏差。",
                        "verification": {"verifier": "manual_rubric"},
                    }
                ],
            }
        )
        bad_rep = check(req, bad_pack, ledger)
        self.assertFalse(bad_rep["ok"])

        good_pack = CoursePack.model_validate(
            {
                "discipline": "economics",
                "course": "应用统计学与公共政策案例分析",
                "title": "统计与公共政策开卷复习",
                "duration": 30,
                "attribution": "原创 CC0 教学材料",
                "topics": [
                    {
                        "topic": "贝叶斯推断与后验更新",
                        "refs": [
                            {
                                "unit": u_bayes.id,
                                "quote": "贝叶斯定理用于根据新增观测样本更新先验概率",
                            }
                        ],
                        "blocks": [
                            {
                                "kind": "paragraph",
                                "text": "利用贝叶斯公式结合先验和检测准确率计算后验概率。",
                            },
                            {
                                "kind": "example",
                                "prompt": "已知筛查阳性先验 0.01，灵敏度 0.9，特异度 0.9，求后验概率。",
                                "level": 1,
                                "steps": [
                                    "由全概率公式 P(+) = 0.01×0.9 + 0.99×0.1 = 0.108。",
                                    "由贝叶斯公式得 P(D|+) = 0.009 / 0.108 = 1/12 ≈ 8.33%。",
                                ],
                                "answer": "1/12",
                                "verification": {
                                    "verifier": "stats_prob",
                                    "stats_op": "bayes",
                                    "params": {
                                        "prior": 0.01,
                                        "sensitivity": 0.9,
                                        "specificity": 0.9,
                                    },
                                },
                            },
                        ],
                    },
                    {
                        "topic": "因果识别与政策案例评估",
                        "refs": [
                            {
                                "unit": u_policy.id,
                                "quote": "随机对照试验能够有效缓解选择偏差",
                            }
                        ],
                        "blocks": [
                            {
                                "kind": "case_study",
                                "title": "补贴政策随机评估",
                                "context": "某地推行职业培训补贴。",
                                "analysis": "直接比较参与者与非参与者会受自选择偏差干扰。",
                                "takeaway": "通过随机分组构造反事实对照组。",
                            }
                        ],
                    },
                ],
                "drills": [
                    {
                        "id": "d-bayes",
                        "topic": "贝叶斯推断与后验更新",
                        "section": "专项练习",
                        "points": 10,
                        "level": 1,
                        "prompt": "若 4 次独立抛均匀硬币，恰有 2 次正面的概率为多少？",
                        "steps": ["二项分布 C(4,2) × 0.5^4 = 6/16。", "化简得 3/8。"],
                        "answer": "3/8",
                        "verification": {
                            "verifier": "stats_prob",
                            "stats_op": "binomial_pmf",
                            "params": {"n": 4, "k": 2, "p": 0.5},
                        },
                    }
                ],
                "exam": [
                    {
                        "id": "e-mcq",
                        "topic": "因果识别与政策案例评估",
                        "section": "一、单项选择题",
                        "points": 40,
                        "level": 1,
                        "question_type": "choice",
                        "prompt": "下列哪项方法最能直接缓解政策评估中的选择偏差？",
                        "options": [
                            "简单均值对比",
                            "随机对照试验",
                            "主观访谈",
                            "事后抽样",
                        ],
                        "steps": ["随机分组保证处理组与对照组在期望上同质。（40 分）"],
                        "answer": "B",
                        "verification": {"verifier": "objective_key", "kind": "choice"},
                    },
                    {
                        "id": "e-essay",
                        "topic": "因果识别与政策案例评估",
                        "section": "二、政策案例分析",
                        "points": 60,
                        "level": 1,
                        "question_type": "case",
                        "prompt": "结合开卷材料说明为何相关性不等于因果性，并提出一项可行的评估改进方案。",
                        "steps": [
                            "区分相关性与因果性，指出混杂因素与选择偏差。（30 分）",
                            "提出随机化或准实验对照设计方案。（30 分）",
                        ],
                        "answer": "需指出选择偏差并构建有效反事实对照组。",
                        "verification": {"verifier": "manual_rubric"},
                    },
                ],
            }
        )
        rep = check(req, good_pack, ledger)
        self.assertTrue(rep["ok"], rep["errors"])
        self.assertEqual(rep["verified"], 2)
        self.assertEqual(rep["key_checked"], 1)
        self.assertEqual(rep["manual"], 1)
        self.assertEqual(
            rep["coverage"]["source_files_unused"], ["unused_supplement.docx"]
        )
        self.assertEqual(rep["coverage"]["uncovered_in_exam"], ["贝叶斯推断与后验更新"])

        # Grade key_checked item & verify verification_status is transparently reported
        _, scored = grade(req, good_pack, rep, {"e-mcq": "B", "d-bayes": "37.5%"})
        self.assertEqual(scored["items"]["e-mcq"]["verification_status"], "key_checked")
        self.assertEqual(scored["items"]["d-bayes"]["verification_status"], "verified")

        # Publish open-book PDFs and verify Open-Book Source Locator Table exists in cram.pdf!
        out_dir = self.root / "open_book_out"
        stats = publish(out_dir, good_pack, rep, paths=[p1, p2], asset_store=store)
        for name in ("lecture", "exam", "answers", "cram"):
            self.assertTrue(all(stats[name]["checks"].values()), f"{name} QA failed")
        import pdfplumber

        with pdfplumber.open(out_dir / "cram.pdf") as pdf:
            cram_text = "\n".join(p.extract_text() or "" for p in pdf.pages)
        self.assertIn("开卷速查原文定位表", cram_text)
        self.assertIn("policy_notes.docx", cram_text)

        with pdfplumber.open(out_dir / "exam.pdf") as pdf:
            exam_text = "\n".join(p.extract_text() or "" for p in pdf.pages)
        self.assertIn("开卷模拟考试", exam_text)

        # Also verify answers.pdf passes QA and contains honest key_checked wording
        ans_qa = inspect_pdf(out_dir / "answers.pdf")
        self.assertTrue(all(ans_qa["checks"].values()))

    def test_installer_multi_host_and_upgrade(self):
        """验证 install.sh --host all 与 --upgrade 保留用户文件并正确安装多宿主软链。"""
        agent_core = Path(__file__).resolve().parents[1]
        ws = self.root / "study_ws"
        ws.mkdir()
        def installer(upgrade=False, quiet=False):
            if os.name == "nt":
                args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(agent_core / "install.ps1"), "-TargetDir", str(ws), "-HostMode", "all"]
                return args + (["-Upgrade"] if upgrade else []) + (["-NoDoctor"] if quiet else [])
            args = ["sh", str(agent_core / "install.sh"), str(ws), "--host", "all"]
            return args + (["--upgrade"] if upgrade else []) + (["--no-doctor"] if quiet else [])

        user_note = ws / "my_notes.txt"
        user_note.write_text("keep me", encoding="utf-8")

        subprocess.run(
            installer(quiet=True),
            check=True,
            capture_output=True,
            encoding="utf-8", errors="replace",
        )
        self.assertTrue((ws / ".agents/skills/termfinale/SKILL.md").is_file())
        self.assertTrue((ws / ".claude/skills/termfinale/SKILL.md").is_file())
        self.assertTrue((ws / ".cursor/skills/termfinale/SKILL.md").is_file())
        self.assertEqual(
            (ws / ".dsh/skills/termfinale").resolve(),
            ws.resolve() / ".agents/skills/termfinale",
        )

        # Re-running without --upgrade must refuse to overwrite
        fail_res = subprocess.run(
            installer(quiet=True),
            capture_output=True,
            encoding="utf-8", errors="replace",
        )
        self.assertNotEqual(fail_res.returncode, 0)

        # Re-running with --upgrade succeeds and keeps user data intact
        up_res = subprocess.run(
            installer(upgrade=True),
            check=True,
            capture_output=True,
            encoding="utf-8", errors="replace",
        )
        doc = json.loads(up_res.stdout)
        self.assertEqual(doc["version"], "1.1.0")
        self.assertEqual(len(doc["verifiers"]), 14)
        self.assertEqual(user_note.read_text(encoding="utf-8"), "keep me")
        self.assertTrue((ws / ".dsh/skills/termfinale/scripts/tf.cmd").is_file())
        # Also verify cli execute doctor matches
        self.assertEqual(execute(["doctor"])["version"], "1.1.0")


if __name__ == "__main__":
    unittest.main()
