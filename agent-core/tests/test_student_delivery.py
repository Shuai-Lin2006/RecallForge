"""Student-facing workflows, independent of the host's prompting style."""

import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from termfinale.cli import execute, _read_json_bytes
from termfinale.documents import ingest
from termfinale.math_format import to_typst_math
from termfinale.publish import typst_command

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/daoshu"


class Delivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.data = json.loads((EXAMPLE / "pack.json").read_text(encoding="utf-8"))
        self.pack = self.root / "讲义 草稿.json"
        self.out = self.root / "高数 复习包"
        self.args = [str(EXAMPLE / "profile.json"), str(self.pack), str(EXAMPLE / "source.md")]

    def lecture(self):
        self.data.pop("exam")
        self.data.pop("drills")
        self.data["topics"][0]["blocks"].append({
            "kind": "paragraph",
            "text": r"由 $2ah+h^2$ 得出 $$f'(a)=\lim_{h\to 0}\frac{f(a+h)-f(a)}{h}$$ 再考虑 $|h|/h$。",
        })
        self.pack.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8-sig")

    def test_lecture_without_questions(self):
        self.lecture()
        result = execute(["check", *self.args, "--brief"])
        self.assertTrue(result["ok"], result.get("errors"))
        self.assertFalse(result["coverage"]["uncovered_in_exam"])
        result = execute(["web", *self.args, "--out", str(self.out)])
        self.assertEqual(result["questions"], 0)
        raw = self.out.read_text(encoding="utf-8")
        self.assertIn("导数", raw)
        self.assertNotIn("\ufffd", raw)

    @unittest.skipUnless(typst_command(), "Requires a local PDF renderer")
    def test_display_math_does_not_break_lecture(self):
        self.lecture()
        result = execute(["export", *self.args, "--pdf", "lecture", "--brief", "--out", str(self.out)])
        self.assertTrue(result["ok"], result)
        self.assertNotIn("纯文本", str(result["warnings"]))
        self.assertEqual(set(result["pages"]), {"lecture"})
        self.assertEqual(list(self.out.glob("*.pdf")), [self.out / "lecture.pdf"])
        self.assertGreater(Path(result["pdf_files"][0]).stat().st_size, 1000)

    @unittest.skipUnless(typst_command(), "Requires a local PDF renderer")
    def test_four_deliverables(self):
        self.pack.write_text(json.dumps(self.data), encoding="utf-16")
        result = execute(["export", *self.args, "--pdf", "lecture", "exam", "answers",
                          "--with-web", "--brief", "--out", str(self.out)])
        self.assertTrue(result["ok"], result)
        self.assertEqual({f.name for f in self.out.glob("*.pdf")},
                         {"lecture.pdf", "exam.pdf", "answers.pdf"})
        self.assertTrue(Path(result["web"]["html"]).is_file())
        self.assertFalse((self.out / "deck.apkg").exists())

    def test_refuse_empty_exam(self):
        self.lecture()
        with patch("termfinale.publish.typst_command", return_value=["typst"]):
            with self.assertRaisesRegex(ValueError, "缺少 exam"):
                execute(["export", *self.args, "--pdf", "exam", "answers", "--out", str(self.out)])
        self.assertFalse(self.out.exists())

    def test_broken_and_filler_text(self):
        self.lecture()
        for text in ("导数����公式", "待补充", "本章非常重要，请认真复习。", "解析略"):
            with self.subTest(text=text):
                self.data["topics"][0]["blocks"][-1]["text"] = text
                self.pack.write_text(json.dumps(self.data), encoding="utf-8")
                result = execute(["web", *self.args, "--out", str(self.out)])
                self.assertFalse(result["ok"])
                self.assertIn(".text", str(result["errors"]))
                self.assertFalse(self.out.exists())

    def test_short_substantive_conclusion_allowed(self):
        self.lecture()
        self.data["topics"][0]["blocks"][-1]["text"] = "本章非常重要，可导必连续。"
        self.pack.write_text(json.dumps(self.data), encoding="utf-8")
        self.assertTrue(execute(["check", *self.args, "--brief"])["ok"])

    def test_wrong_counts_do_not_publish(self):
        self.pack.write_text(json.dumps(self.data), encoding="utf-8")
        result = execute(["export", *self.args, "--out", str(self.out), "--study-kit",
                          "--expect-exam", "10", "--expect-drills", "0", "--brief"])
        self.assertFalse(result["ok"])
        self.assertEqual(result["coverage"]["teaching_counts"][0]["exam"], 1)
        self.assertIn("实际 3 题", str(result["errors"]))
        self.assertFalse(self.out.exists())

    @unittest.skipUnless(typst_command(), "Requires a local PDF renderer")
    def test_mcp_study_kit(self):
        from termfinale.mcp_server import handle_request
        self.pack.write_text(json.dumps(self.data), encoding="utf-8")
        args = dict(profile=self.args[0], pack=self.args[1], files=self.args[2:],
                    out=str(self.out), study_kit=True, brief=True, expect_exam=1, expect_drills=3)
        result = handle_request(dict(jsonrpc="2.0", id=3, method="tools/call",
                                     params=dict(name="tf_export", arguments=args)))["result"]
        self.assertFalse(result["isError"], result)
        info = json.loads(result["content"][0]["text"])
        self.assertEqual({Path(f["path"]).name for f in info["delivery"]},
                         {"lecture.pdf", "exam.pdf", "answers.pdf", "study_app.html"})
        for f in info["delivery"]:
            self.assertEqual(Path(f["path"]).stat().st_size, f["bytes"])

    def test_math_grouping(self):
        self.assertIn("a h", to_typst_math("2ah+h^2"))
        self.assertIn("abs(h)/h", to_typst_math("|h|/h"))
        self.assertNotIn("abs", to_typst_math("P(A|B)", allow_atom=True))

    def test_chinese_note_and_windows_redirect(self):
        for encoding in ("gbk", "utf-16", "utf-8-sig"):
            f = self.root / (encoding + ".txt")
            text = "导数与切线"
            f.write_bytes(text.encode(encoding))
            self.assertEqual(ingest([f]).units[0].raw, text)
        self.pack.write_text('{"a":1,"a":2}', encoding="utf-16")
        with self.assertRaisesRegex(ValueError, "重复"):
            _read_json_bytes(self.pack)

    def test_cache_revalidates_input(self):
        source = self.root / "笔记.md"
        source.write_text("导数", encoding="utf-8")
        ingest([source])
        renamed = source.rename(self.root / "原件.md")
        source.symlink_to(renamed)
        with self.assertRaisesRegex(ValueError, "只接受"):
            ingest([source])

    def test_installer_hashes_and_unrelated_alias(self):
        spec = importlib.util.spec_from_file_location("installer", ROOT / "setup_skill.py")
        installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installer)
        skill = self.root / ".agents/skills/termfinale"
        shutil.copytree(ROOT / "termfinale", skill, ignore=shutil.ignore_patterns(".venv", "__pycache__"))
        hashes = installer._check_source(skill)
        self.assertTrue(installer._matches(skill, hashes))
        (skill / "scripts/termfinale/study.js").write_text("truncated", encoding="utf-8")
        self.assertFalse(installer._matches(skill, hashes))
        (skill.parent / "SHA256SUMS").write_text("0  termfinale/SKILL.md\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "校验"):
            installer._check_source(skill)
        alias = self.root / ".claude/skills/termfinale"
        alias.parent.mkdir(parents=True)
        other = self.root / "other/termfinale"
        other.mkdir(parents=True)
        alias.symlink_to(other, target_is_directory=True)
        installer._migrate_local_shadow(self.root, other.parent, other)
        self.assertEqual(alias.resolve(), other)
