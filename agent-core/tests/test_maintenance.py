"""Cross-version checks for classroom inputs, saved progress and PDF readiness."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from termfinale.cli import execute
from termfinale.library import SUBJECTS, classify


class Maintenance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_focus_review_before_print(self):
        src = self.root / "课堂.md"
        src.write_text("水跃不考计算，只考判断。动量方程不考虑摩擦。\n\n临界直径不要求计算。", encoding="utf8")
        out = self.root / "核对.md"
        topics = ["水跃", "动量方程", "临界直径", "行列式", "行列式"]
        result = execute(["focus", str(src), *[x for t in topics for x in ("--topic", t)],
                          "--out", str(out)])
        self.assertEqual(result["missing_topics"], ["行列式"])
        self.assertEqual([n["topic"] for n in result["scope_notes"]], ["水跃", "临界直径"])
        self.assertEqual(len(result["topics"]), 4)
        text = out.read_text(encoding="utf8")
        self.assertLess(text.index("优先补查"), text.index("## 水跃"))
        self.assertIn("水跃不考计算", text)

    def test_focus_notes_are_bounded(self):
        src = self.root / "课堂.md"
        src.write_text("。".join(f"导数第{i}题不考" for i in range(13)), encoding="utf8")
        result = execute(["focus", str(src), "--topic", "导数"])
        self.assertEqual(len(result["scope_notes"]), 10)
        self.assertEqual(result["scope_notes_omitted"], 3)

    def test_school_subject(self):
        for sep in ("", " ", "\n", " / ", "-", "　", "—"):
            for stage, subject, body in [
                ("初中", "语文", "阅读理解"), ("高三", "数学", "导数"),
                ("高中", "物理", "牛顿定律"),
            ]:
                with self.subTest(sep=sep, course=subject):
                    result = classify(Path("1.txt"), stage + sep + subject + body, SUBJECTS)
                    self.assertEqual(result[0], stage + subject)
        self.assertEqual(classify(Path("1.txt"), "高中数学与高中物理", SUBJECTS)[0], "待确认")

    def test_course_names(self):
        for title, course in [
            ("模电", "模拟电子技术"), ("数字电子技术", "数字电子技术"),
            ("水力学", "水力学"), ("材料力学", "材料力学"),
            ("高等数学 导数", "高等数学"), ("模拟电子技术与数电", "待确认"),
            ("建模电脑配置", "待确认"), ("物化与导数", "待确认"),
        ]:
            with self.subTest(title=title):
                self.assertEqual(classify(Path("01.txt"), title, SUBJECTS)[0], course)

    def test_small_context(self):
        for n in range(12):
            (self.root / f"{n}.txt").write_text(f"专业课{n} " + "正文" * 100, encoding="utf8")
        result = execute(["library", str(self.root), "--brief"])
        self.assertEqual(result["courses"]["待确认"]["total"], 12)
        self.assertEqual(result["hints"]["omitted"], 2)
        for path, title in result["hints"]["items"]:
            self.assertTrue((self.root / path).exists())
            self.assertTrue(title.startswith("专业课"))
            self.assertLessEqual(len(title), 32)

    def test_toc_is_not_evidence(self):
        p = self.root / "教材.md"
        for marks in ("……", "………", ". . . . .", "·····"):
            with self.subTest(marks=marks):
                p.write_text(f"伯努利方程 {marks} 10", encoding="utf8")
                r = execute(["focus", str(p), "--topic", "伯努利方程"])
                self.assertFalse(r["topics"][0]["evidence"])
        p.write_text("伯努利方程 …… 10\n\n伯努利方程的适用条件见图 10。", encoding="utf8")
        r = execute(["focus", str(p), "--topic", "伯努利方程"])
        self.assertIn("适用条件", r["topics"][0]["evidence"][0]["excerpt"])

    def test_resume(self):
        v = str(self.root / "知识库")
        execute(["vault", v, "--init"])
        cmd = ["start", "--vault", v, "--course", "高数"]
        execute(cmd + ["--choose", "03", "--level", "入门", "--deliver", "讲义",
                       "--progress", "第七章", "--skip"])
        for task in ("03", "07", "02", "08"):
            step = execute(cmd + ["--choose", task])
            self.assertEqual(step["progress"], "第七章")
            self.assertNotIn("deliver", step["answers"])
            self.assertEqual(execute(["start", "--vault", v])["progress"], "第七章")
        other = execute(["start", "--vault", v, "--course", "物化", "--choose", "03"])
        self.assertIsNone(other["progress"])
        self.assertIsNone(execute(cmd + ["--new", "--choose", "03"])["progress"])

    @patch("termfinale.releases.check", return_value=None)
    def test_pdf_diagnostics(self, _check):
        with patch("termfinale.publish.typst_command", return_value=[]):
            self.assertIn("Typst", execute(["doctor"])["pdf_hint"])
        with patch("termfinale.publish.typst_command", return_value=["typst"]), \
             patch("termfinale.publish.font_selection", side_effect=ValueError("缺少中文字体")):
            result = execute(["doctor"])
            self.assertFalse(result["pdf_ready"])
            self.assertIn("中文字体", result["pdf_hint"])
