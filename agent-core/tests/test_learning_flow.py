import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from termfinale.cli import execute
from termfinale.documents import ingest
from termfinale import releases

ROOT = Path(__file__).resolve().parents[1]


class LearningFlow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for module in ("guidance", "releases"):
            ctx = patch(
                f"termfinale.{module}.state_dir", return_value=self.root / "prefs"
            )
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_first_turn_and_choices(self):
        self.assertEqual(execute(["guide"])["field"], "course")
        args = ["guide", "--course", "高数", "--deliver", "PDF"]
        self.assertEqual(execute(args)["field"], "goal")
        self.assertEqual(execute(args + ["--reply", "C"])["field"], "time")
        self.assertEqual(execute(args + ["--reply", "D"])["status"], "diagnose")
        answer = execute(args + ["--reply", "B"])
        self.assertEqual(answer["current"]["deliver"], "PDF")
        self.assertEqual(answer["status"], "ready")
        self.assertEqual(
            execute(args + ["--goal", "学懂", "--reply", "D"])["status"], "ready"
        )
        self.assertEqual(execute(["guide", "--goal", "笔记"])["status"], "ready")
        self.assertEqual(execute(args + ["--skip"])["status"], "ready")
        self.assertFalse((self.root / "prefs").exists())

    def test_switch_and_forget(self):
        args = ["guide", "--goal", "学懂", "--course", "高数"]
        self.assertEqual(execute(args)["field"], "level")
        execute(args + ["--level", "零基础", "--remember"])
        self.assertEqual(execute(args)["status"], "ready")
        self.assertEqual(execute(args[:-1] + ["物化"])["field"], "level")
        self.assertEqual(
            execute(args + ["--level", "熟练"])["current"]["level"], "熟练"
        )
        self.assertEqual(execute(args)["current"]["level"], "零基础")
        execute(args + ["--forget"])
        self.assertEqual(execute(args)["field"], "level")

    def test_index(self):
        for name, body in [
            ("A", "考试重点 吉布斯自由能"),
            ("B", "考试重点 吉布斯自由能"),
            ("C", "导数 和 物理化学"),
            ("D", "汉语语法"),
        ]:
            (self.root / (name + ".txt")).write_text(body, encoding="utf8")
        (self.root / "E.pdf").write_bytes(b"%PDF-broken")
        rows = execute(["library", str(self.root), "--subject", "语文=汉语"])["files"]
        self.assertEqual(rows[0]["subject"], "物理化学")
        self.assertEqual(rows[1]["duplicate_of"], "A.txt")
        self.assertEqual(rows[2]["subject"], "待确认")
        self.assertEqual(rows[3]["subject"], "语文")
        self.assertTrue("review" in rows[4] or "error" in rows[4])

    def test_merge_and_no_false_coverage(self):
        a, b = self.root / "教材.md", self.root / "习题.md"
        a.write_text("导数 . . . . . . . 10\n\n导数是瞬时变化率。", encoding="utf8")
        b.write_text(
            "\n\n".join(f"求导数练习第{i}题" for i in range(30)), encoding="utf8"
        )
        result = execute(
            [
                "focus",
                str(a),
                str(b),
                "--topic",
                "导数",
                "--topic",
                "地质构造",
                "--out",
                str(self.root / "出处.md"),
            ]
        )
        self.assertEqual(result["skipped_toc_locations"], 1)
        self.assertEqual(len(result["topics"][0]["evidence"]), 2)
        self.assertEqual(result["topics"][1]["status"], "未找到直接证据")

    def test_captions(self):
        for ext in ("srt", "vtt"):
            path = self.root / ("课." + ext)
            dest = self.root / (ext + ".md")
            path.write_text(
                ("WEBVTT\n\n" if ext == "vtt" else "")
                + "1\n00:01:02,200 --> 00:01:03,999\n导数的概念\n\n2\n01:04.100 --> 01:05.000\n切线",
                encoding="utf8",
            )
            cmd = ["captions", "--file", str(path), "--out", str(dest)]
            if ext == "srt":
                cmd += [
                    "--url",
                    "https://www.bilibili.com/video/BVabc?p=2&share=secret",
                ]
            self.assertEqual(execute(cmd)["cues"], 2)
            self.assertFalse(ingest([dest]).conflicts)
            if ext == "srt":
                self.assertIn("p=2&t=62", dest.read_text(encoding="utf8"))
                self.assertNotIn("secret", dest.read_text(encoding="utf8"))
            with self.assertRaises(FileExistsError):
                execute(cmd)

    def test_timeout_and_invalid(self):
        out = self.root / "notes.md"
        cmd = ["captions", "--out", str(out), "--url"]
        with self.assertRaises(ValueError):
            execute(cmd + ["https://not-a-video.example/123"])
        with (
            patch("shutil.which", return_value=str(self.root / "yt-dlp")),
            patch(
                "subprocess.run", side_effect=subprocess.TimeoutExpired("yt-dlp", 55)
            ),
        ):
            with self.assertRaisesRegex(ValueError, "超时"):
                execute(cmd + ["https://youtu.be/example"])
        self.assertFalse(out.exists())

    def test_deep_delivery(self):
        course = ROOT / "examples/daoshu"
        result = execute(
            [
                "check",
                *[str(course / f) for f in ("profile.json", "pack.json", "source.md")],
                "--deep",
                "--brief",
            ]
        )
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(result["coverage"]["lesson_review"][0]["sources"], 1)

    @patch("urllib.request.urlopen")
    def test_update_consent_and_cache(self, fetch):
        self.assertIsNone(releases.check())
        fetch.assert_not_called()
        fetch.return_value = io.BytesIO(json.dumps({"tag_name": "v98.0.0"}).encode())
        self.assertTrue(execute(["updates", "on"])["available"])
        self.assertIsNone(releases.check())
        self.assertEqual(fetch.call_count, 1)
        execute(["updates", "off"])
        self.assertIsNone(releases.check())
        self.assertEqual(fetch.call_count, 1)

    @patch("urllib.request.urlopen")
    def test_verified_staging(self, fetch):
        out = self.root / "update.zip"
        doc = dict(
            tag_name="v98.0.0",
            assets=[
                dict(
                    name="RecallForge-98.0.0.zip",
                    size=3,
                    digest="sha256:" + hashlib.sha256(b"abc").hexdigest(),
                )
            ],
        )
        cmd = ["updates", "prepare", "--out", str(out)]
        for data in (b"bad", b"abc"):
            fetch.side_effect = [io.BytesIO(json.dumps(doc).encode()), io.BytesIO(data)]
            execute(cmd)
            self.assertEqual(out.exists(), data == b"abc")

    def test_no_video_guess_on_platform_error(self):
        out = self.root / "empty.md"
        with (
            patch("shutil.which", return_value=str(self.root / "yt-dlp")),
            patch(
                "subprocess.run",
                return_value=subprocess.CompletedProcess(
                    [], 1, stderr=b"Sign in to confirm private-detail"
                ),
            ),
        ):
            with self.assertRaisesRegex(ValueError, "验证") as exc:
                execute(
                    ["captions", "--out", str(out), "--url", "https://youtu.be/sample"]
                )
            self.assertNotIn("private-detail", str(exc.exception))
        self.assertFalse(out.exists())

    def test_portable_has_no_local_tool_assumption(self):
        import sys

        target = self.root / "Kimi.md"
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "adapters/build_skill.py"),
                "--portable",
                str(target),
            ],
            check=True,
        )
        text = target.read_text(encoding="utf8")
        self.assertIn("换课清空", text)
        self.assertNotIn("tf guide", text)
        self.assertNotIn(".agents/skills", text)
        self.assertIn("SRT", text)
