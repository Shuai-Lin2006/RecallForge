import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from termfinale.cli import execute
from termfinale import share


class Domestic(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.vault = self.base / "本地 知识库"
        self.v = ["vault", str(self.vault)]
        self.s = ["start", "--course", "初中数学"]
        ctx = patch("termfinale.vault.state_dir", return_value=self.base / "prefs")
        ctx.start()
        self.addCleanup(ctx.stop)

    def test_temp_and_context(self):
        a = execute(self.s + ["--choose", "02+05", "--deliver", "讲义"])
        self.assertEqual(a["field"], "time")
        b = execute(self.s + ["--context", a["context"], "--reply", "明天"])
        self.assertEqual(b["field"], "level")
        self.assertEqual(b["answers"]["deliver"], "讲义")
        self.assertFalse(list(self.base.iterdir()))
        other = execute(
            ["start", "--course", "英语", "--context", b["context"], "--choose", "02"]
        )
        self.assertEqual(other["field"], "time")

    def test_workspace_and_routing(self):
        (self.base / "高数.pdf").touch()
        self.assertIn(
            "高数.pdf", execute(["start", "--workspace", str(self.base)])["prompt"]
        )
        self.assertNotIn("复习", execute(["start", "--input", "链接"])["prompt"])
        self.assertIn("精讲", execute(["start", "--input", "无资料"])["prompt"])
        self.assertEqual(execute(["start", "--all"])["prompt"].count("\n- "), 8)

    def test_save_and_edit(self):
        execute(self.v + ["--init", "--remember"])
        args = self.s + ["--resume"]
        self.assertEqual(
            execute(args + ["--choose", "03", "--level", "入门"])["field"], "style"
        )
        self.assertEqual(execute(args + ["--reply", "AB"])["field"], "deliver")
        self.assertEqual(execute(args + ["--back"])["field"], "style")
        self.assertEqual(
            execute(args + ["--style", "例题", "--deliver", "两页讲义"])["status"],
            "confirm",
        )
        self.assertEqual(execute(args + ["--reply", "1"])["status"], "ready")
        execute(args + ["--progress", "第二章结束"])
        self.assertEqual(execute(["start", "--resume"])["progress"], "第二章结束")
        self.assertEqual(execute(args + ["--new", "--choose", "03"])["field"], "level")
        execute(self.v + ["--forget"])
        self.assertEqual(execute(["start", "--resume"])["field"], "resume")
        start_menu = execute(["start"])
        self.assertEqual(start_menu["status"], "menu")
        self.assertEqual(start_menu["prompt"].count("\n- "), 8)
        self.assertIn("### 🎓 RecallForge 复习助手", start_menu["prompt"])

    def test_archive_and_increment(self):
        execute(self.v + ["--init"])
        directory = self.base / "资料"
        directory.mkdir()
        f = directory / "高数 & 物化.md"
        f.write_text("极限", encoding="utf8")
        a = self.v + ["--index", str(directory)]
        self.assertEqual(len(execute(a)["paths"]), 1)
        self.assertFalse(execute(a)["paths"])
        arg = self.v + ["--course", "高数", "--add", str(f)]
        first = execute(arg)["paths"]
        self.assertEqual(execute(arg)["paths"], first)
        f.write_text("换一页", encoding="utf8")
        self.assertNotEqual(execute(arg)["paths"], first)
        self.assertEqual((self.vault / first[0]).read_text(encoding="utf8"), "极限")
        self.assertEqual(execute(self.v + ["--find", "物化"])["matches"], 3)
        self.assertIn(
            "&amp;", (self.vault / "我的知识库.html").read_text(encoding="utf8")
        )
        with self.assertRaises(ValueError):
            execute(self.v + ["--course", "../非法", "--add", str(f)])

    def test_no_overwrite(self):
        self.vault.mkdir()
        (self.vault / "我的知识库.html").write_text("old", encoding="utf8")
        with self.assertRaises(ValueError):
            execute(self.v + ["--init"])
        self.assertEqual(
            (self.vault / "我的知识库.html").read_text(encoding="utf8"), "old"
        )

    def test_pasted_links(self):
        for pasted, kind in [
            ("8.91 复制 https://v.douyin.com/test_12/ 复制链接", "short"),
            ("https://www.douyin.com/note/123456?share=test", "article"),
            ("https://www.douyin.com/video/123456", "video"),
            ("https://b23.tv/abc", "short"),
            ("https://www.bilibili.com/video/BV001?p=3&secret=xx", "video"),
            ("https://www.bilibili.com/opus/123", "article"),
        ]:
            url = share.normalize(pasted)
            self.assertEqual(share.route(url), kind)
            self.assertNotIn("secret", url)
        for url in [
            "https://www.douyin.com.evil.test/video/123",
            "https://127.0.0.1/video/123",
            "https://b23.tv/a https://b23.tv/b",
        ]:
            with self.assertRaises(ValueError):
                share.normalize(url)

    def test_short_link_to_graphic(self):
        page = "<article><p>导数来自差商的极限。计算之前应先检查函数定义域和对应条件。</p><aside>广告</aside><div class='comment'>评论</div></article>"
        out = self.base / "图文"
        with patch(
            "termfinale.share.public_page",
            return_value=("https://www.douyin.com/note/123", page.encode()),
        ):
            a = execute(
                ["capture", "来自分享 https://v.douyin.com/key/", "--out", str(out)]
            )
        text = Path(a["source"]).read_text(encoding="utf8")
        self.assertIn("差商", text)
        self.assertNotIn("评论", text)
        self.assertNotIn("广告", text)

    def test_blocked_post(self):
        with patch(
            "termfinale.share.public_page",
            return_value=(
                "https://www.douyin.com/note/123",
                b"<title>title only</title>",
            ),
        ):
            with self.assertRaises(ValueError):
                execute(
                    [
                        "capture",
                        "https://www.douyin.com/note/123",
                        "--out",
                        str(self.base / "result"),
                    ]
                )
        self.assertFalse((self.base / "result").exists())

    def test_local_cues_and_chapters(self):
        f = self.base / "语音.srt"
        f.write_text(
            "1\n00:00:00,000 --> 00:00:02,000\n极限\n\n2\n00:15:12,000 --> 00:15:14,000\n导数",
            encoding="utf8",
        )
        a = execute(
            [
                "capture",
                "https://www.bilibili.com/video/BV01?p=2",
                "--text",
                str(f),
                "--out",
                str(self.base / "result"),
            ]
        )
        self.assertIn("p=2&t=912", Path(a["source"]).read_text(encoding="utf8"))
        self.assertEqual(a["cues"], 2)

    def test_course2md(self):
        f = self.base / "structured.json"
        f.write_text(
            json.dumps(
                dict(
                    schema=1,
                    sections=[dict(speech=[dict(start=0, end=3, text="测试")])],
                )
            ),
            encoding="utf8",
        )
        res = execute(["capture", str(f), "--out", str(self.base / "result")])
        self.assertEqual(res["cues"], 1)

    def test_share_aliases_and_indexed_picture_order(self):
        for raw, final in [
            ("https://www.iesdouyin.com/share/slides/234/?secret=123", "note/234"),
            ("https://www.douyin.com/discover?modal_id=999", "video/999"),
        ]:
            self.assertEqual(share.normalize(raw), "https://www.douyin.com/" + final)
        gallery = b'<article><img src="https://example.org/1.jpg"><img data-src="//i0.hdslb.com/2.jpg"></article>'
        with patch("termfinale.share.picture", return_value=self.base / "2.png") as get:
            notices = []
            body, pics = share.visible(
                gallery,
                "article",
                "https://www.bilibili.com/opus/123",
                self.base,
                notices,
            )
            self.assertFalse(body)
            self.assertEqual(get.call_count, 1)
            self.assertEqual(pics[0][0], "第 2 张")
            self.assertIn("第 1 张", notices[0])

    def test_bcc_and_sparse_chapters(self):
        f = self.base / "网课.bcc"
        f.write_text(
            json.dumps(
                {
                    "body": [
                        {"from": 3, "to": 4, "content": "导数"},
                        {"from": 7200, "to": 7201, "content": "切线"},
                    ]
                }
            ),
            encoding="utf8",
        )
        r = execute(["capture", str(f), "--out", str(self.base / "out")])
        self.assertEqual(r["chapters"], 2)
        self.assertIn("02:00:00", Path(r["source"]).read_text(encoding="utf8"))

    def test_correction_persists_after_index(self):
        execute(self.v + ["--init"])
        src = self.base / "资料"
        src.mkdir()
        f = src / "高中数学导数.txt"
        f.write_text("导数", encoding="utf8")
        self.assertEqual(
            execute(self.v + ["--index", str(src)])["courses"], ["高中数学"]
        )
        execute(self.v + ["--assign", str(f), "--course", "数学选修"])
        self.assertEqual(
            execute(self.v + ["--index", str(src)])["courses"], ["数学选修"]
        )
        from termfinale.vault import exclusive

        with exclusive(self.vault):
            with self.assertRaisesRegex(ValueError, "其他任务"):
                execute(self.s + ["--vault", str(self.vault), "--choose", "02"])

    def test_speech_resume_with_empty_tail(self):
        import wave
        from termfinale import speech

        f = self.base / "v.mp4"
        f.write_bytes(b"video")
        model = self.base / "m.bin"
        model.write_bytes(b"model")

        def run(cmd, timeout):
            if cmd[0] == "ffprobe":
                return b"605"
            if cmd[0] == "ffmpeg":
                with wave.open(cmd[-1], "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(16000)
                    if cmd[cmd.index("-ss") + 1] != "600":
                        w.writeframes(b"\x01\x02" * 16000)
            else:
                Path(cmd[-1] + ".srt").write_text(
                    "1\n00:00:01,000 --> 00:00:02,000\n导数\n", encoding="utf8"
                )

        with (
            patch.object(speech, "binary", side_effect=lambda x: x),
            patch.object(speech, "run", side_effect=run) as work,
        ):
            args = (f, self.base / "cache", model, "zh")
            notices = []
            cues = speech.speech(*args, notices=notices)
            self.assertEqual([c[0] for c in cues], [1000, 301000])
            self.assertIn("第 3 段", notices[0])
            work.reset_mock()
            self.assertEqual(speech.speech(*args), cues)
            self.assertEqual(work.call_count, 1)

    def test_no_implicit_media_and_bad_course_timing(self):
        model = self.base / "model"
        model.touch()
        with (
            patch("termfinale.captions.download", side_effect=ValueError("字幕不可用")),
            patch("termfinale.speech.fetch_media") as get,
        ):
            with self.assertRaisesRegex(ValueError, "字幕不可用"):
                execute(
                    [
                        "capture",
                        "https://www.bilibili.com/video/BV0123",
                        "--model",
                        str(model),
                        "--out",
                        str(self.base / "b"),
                    ]
                )
            get.assert_not_called()
        f = self.base / "structured.json"
        f.write_text(
            json.dumps(
                dict(
                    schema=1,
                    duration=5,
                    sections=[dict(speech=[dict(start=80, end=90, text="错配")])],
                )
            ),
            encoding="utf8",
        )
        with self.assertRaisesRegex(ValueError, "字幕和视频"):
            execute(["capture", str(f), "--out", str(self.base / "output")])

    def test_new_exam_does_not_keep_old_deadline(self):
        execute(self.v + ["--init"])
        args = self.s + ["--vault", str(self.vault), "--choose", "02"]
        execute(args + ["--time", "明天", "--skip"])
        self.assertEqual(execute(args)["field"], "time")

    def test_prefer_named_original_and_explanation(self):
        text = "[00:00:00] 今天我们来学习导数。\n\n[00:00:02] 导数表示函数在某一点的瞬时变化率。"
        f = self.base / "高数教材.md"
        for path in (f, self.base / "副本.md"):
            path.write_text(text, encoding="utf8")
        scan = execute(["library", str(self.base)])
        self.assertEqual(scan["files"][-1]["duplicate_of"], f.name)
        out = self.base / "来源.md"
        result = execute(["focus", str(f), "--topic", "导数", "--out", str(out)])
        self.assertEqual(result["topics"][0]["evidence"][0]["timestamp"], "00:00:02")
        self.assertIn("瞬时变化率", out.read_text(encoding="utf8"))

    def test_first_local_image_counts_toward_gallery(self):
        from PIL import Image

        files = [self.base / n for n in ("一.png", "二.png")]
        for n, f in enumerate(files):
            Image.new("RGB", (10, 10), (n, 0, 0)).save(f)
        with patch("termfinale.media.run_tesseract_ocr", return_value=None):
            result = execute(
                [
                    "capture",
                    str(files[0]),
                    "--images",
                    str(files[1]),
                    "--ocr",
                    "--out",
                    str(self.base / "图文"),
                ]
            )
        lines = Path(result["source"]).read_text(encoding="utf8")
        self.assertIn("![第 2 张](page-002.png)", lines)
        self.assertIn("第 2 张 无可靠 OCR", lines)

    def test_low_context_summary_preserves_duplicates_and_counts(self):
        for i in range(12):
            (self.base / f"高数{i}.md").write_text(f"导数 第{i}页", encoding="utf8")
        (self.base / "副本.md").write_text("导数 第0页", encoding="utf8")
        out = execute(["library", str(self.base), "--brief"])
        self.assertEqual(out["courses"]["高等数学"]["omitted"], 2)
        self.assertEqual(out["duplicates"]["items"], [["副本.md", "高数0.md"]])
        self.assertNotIn("第0页", json.dumps(out, ensure_ascii=False))

    def test_welcome_is_standalone_across_hosts(self):
        root = Path(__file__).resolve().parents[1]
        for f in (
            "termfinale/SKILL.md",
            "adapters/termfinale/SKILL.md",
            "termfinale/references/workflow.md",
        ):
            welcome = (
                (root / f).read_text(encoding="utf8").split("## 欢迎语")[-1].strip()
            )
            self.assertNotIn("内部", welcome)
            self.assertTrue(welcome.startswith("### 🎓 RecallForge 复习助手"))
            bullet_lines = [ln for ln in welcome.splitlines() if ln.startswith("- ")]
            self.assertEqual(len(bullet_lines), 8)
            for idx in ("01", "02", "03", "04", "05", "06", "07", "08"):
                self.assertIn(f"**`{idx}` ", welcome)
            self.assertIn("随时说 **「菜单」**", welcome)

    def test_active_tab_is_legible_while_hovered(self):
        from termfinale import interactive_export

        sheet = Path(interactive_export.__file__).read_text(encoding="utf8")
        self.assertIn(".tab-btn:hover:not(:disabled):not(.active)", sheet)

    def test_upgrade_environment_reuse(self):
        import runpy

        reuse = runpy.run_path(
            str(Path(__file__).resolve().parents[1] / "setup_skill.py")
        )["_reuse_windows_env"]
        old = self.base / "old"
        stage = self.base / "stage"
        stage.mkdir()
        env = old / ".venv"
        env.mkdir(parents=True)
        (env / "module").write_text("a")
        (stage / "requirements.txt").write_text("x")
        def ready(_):
            return dict(core_ready=True, pdf_ready=True)
        self.assertFalse(reuse(old, stage, ready))
        (old / "requirements.txt").write_text("x")
        self.assertFalse(reuse(old, stage, lambda _: {}))
        self.assertFalse((stage / ".venv").exists())
        self.assertTrue(reuse(old, stage, ready))
        (stage / ".venv/module").write_text("b")
        self.assertEqual((env / "module").read_text(), "a")

    def test_ingest_out_brief_and_srt_content_classification(self):
        note = self.base / "导数笔记.md"
        note.write_text("# 导数\n\n导数是函数在某一点的瞬时变化率。", encoding="utf8")
        ledger_path = self.base / "ledger.json"
        summary = execute(["ingest", str(note), "--out", str(ledger_path)])
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["ledger"], str(ledger_path))
        self.assertGreaterEqual(summary["unit_count"], 1)
        self.assertTrue(ledger_path.is_file())
        full = json.loads(ledger_path.read_text(encoding="utf8"))
        self.assertEqual(len(full["units"]), summary["unit_count"])

        folder = self.base / "字幕分类"
        folder.mkdir()
        (folder / "第1讲.srt").write_text(
            "1\n00:00:00,000 --> 00:00:03,000\n今天讲吉布斯自由能与化学势。\n",
            encoding="utf8",
        )
        scan = execute(["library", str(folder), "--brief"])
        self.assertIn("物理化学", scan["courses"])
        self.assertEqual(scan["courses"]["物理化学"]["items"][0], ["第1讲.srt", "字幕"])
        focused = execute(["focus", str(folder / "第1讲.srt"), "--topic", "吉布斯自由能"])
        self.assertEqual(focused["topics"][0]["evidence"][0]["timestamp"], "00:00:00")

    def test_bilibili_opus_and_douyin_router_data_extraction(self):
        from PIL import Image

        pic = self.base / "sample.png"
        Image.new("RGB", (20, 20), (10, 20, 30)).save(pic)

        # 1. Bilibili opus __INITIAL_STATE__ (text + formula + http->https image upgrade)
        bili_state = {
            "detail": {
                "modules": [
                    {"module_type": "MODULE_TYPE_TITLE", "module_title": {"text": "导数性质总结"}},
                    {"module_type": "MODULE_TYPE_AUTHOR", "module_author": {"name": "数学老师"}},
                    {
                        "module_type": "MODULE_TYPE_CONTENT",
                        "module_content": {
                            "paragraphs": [
                                {
                                    "para_type": 1,
                                    "text": {
                                        "nodes": [
                                            {"word": {"words": "可导必连续，核心公式："}},
                                            {"formula": {"latex_content": "f'(x)=\\lim_{h\\to 0}\\frac{f(x+h)-f(x)}{h}"}},
                                        ]
                                    },
                                },
                                {
                                    "para_type": 2,
                                    "pic": {"pics": [{"url": "http://i0.hdslb.com/bfs/article/test.png"}]},
                                },
                            ]
                        },
                    },
                ]
            }
        }
        bili_html = f"<script>window.__INITIAL_STATE__={json.dumps(bili_state, ensure_ascii=False)};(function(){{}})();</script>"
        with (
            patch("termfinale.share.public_page", return_value=("https://www.bilibili.com/opus/999", bili_html.encode())),
            patch("termfinale.share.picture", return_value=pic),
        ):
            res = execute(["capture", "https://www.bilibili.com/read/cv999", "--out", str(self.base / "bili_out")])
        txt = Path(res["source"]).read_text(encoding="utf8")
        self.assertIn("导数性质总结", txt)
        self.assertIn("可导必连续", txt)
        self.assertEqual(res["images"], 1)

        # 2. Douyin iesdouyin _ROUTER_DATA note/slides (desc + images)
        dy_router = {
            "loaderData": {
                "note_(id)/page": {
                    "videoInfoRes": {
                        "item_list": [
                            {
                                "aweme_id": "123456",
                                "author": {"nickname": "高数讲堂"},
                                "desc": "泰勒展开常见八个核心公式与余项边界条件速记。",
                                "images": [
                                    {"url_list": ["https://p3-sign.douyinpic.com/img1.jpeg"]},
                                    {"url_list": ["https://p3-sign.douyinpic.com/img2.jpeg"]},
                                ],
                            }
                        ]
                    }
                }
            }
        }
        dy_html = f"<script>window._ROUTER_DATA = {json.dumps(dy_router, ensure_ascii=False)}</script>"
        with (
            patch("termfinale.share.public_page", return_value=("https://www.douyin.com/note/123456", dy_html.encode())),
            patch("termfinale.share.picture", return_value=pic),
        ):
            res2 = execute(["capture", "https://www.douyin.com/note/123456", "--out", str(self.base / "dy_note")])
        txt2 = Path(res2["source"]).read_text(encoding="utf8")
        self.assertIn("高数讲堂", txt2)
        self.assertIn("泰勒展开", txt2)
        self.assertEqual(res2["images"], 2)

        # 3. Douyin video without captions or --allow-media stops honestly with verified metadata
        dy_video = {
            "loaderData": {
                "video_(id)/page": {
                    "videoInfoRes": {
                        "item_list": [
                            {
                                "aweme_id": "789",
                                "author": {"nickname": "物理课代表"},
                                "desc": "两分钟讲清麦克斯韦方程组",
                                "video": {"play_addr": {"url_list": ["https://aweme.snssdk.com/aweme/v1/playwm/?a=1"]}},
                            }
                        ]
                    }
                }
            }
        }
        dy_v_html = f"<script>window._ROUTER_DATA = {json.dumps(dy_video, ensure_ascii=False)}</script>"
        with patch("termfinale.share.public_page", return_value=("https://www.douyin.com/video/789", dy_v_html.encode())):
            with self.assertRaisesRegex(ValueError, "物理课代表"):
                execute(["capture", "https://www.douyin.com/video/789", "--out", str(self.base / "dy_vid")])
        self.assertFalse((self.base / "dy_vid").exists())

    def test_pasted_url_trailing_punctuation_and_ps1_bypass(self):
        self.assertEqual(
            share.normalize("看这个视频(https://www.bilibili.com/video/BV1ys411472E?p=2)."),
            "https://www.bilibili.com/video/BV1ys411472E?p=2",
        )
        repo_root = Path(__file__).resolve().parents[2]
        ps_global = (repo_root / "install-global.ps1").read_text(encoding="utf8")
        self.assertIn("-ExecutionPolicy Bypass -File", ps_global)
        self.assertIn("Tls12", ps_global)
        ps_local = (repo_root / "agent-core/install.ps1").read_text(encoding="utf8")
        self.assertIn("-All -CommandType Application", ps_local)
        self.assertIn('$ErrorActionPreference = "Continue"', ps_local)
        self.assertTrue((repo_root / "install-global.ps1").read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertTrue((repo_root / "agent-core/install.ps1").read_bytes().startswith(b"\xef\xbb\xbf"))
        # Windows curl.exe outputs CRLF (\r\n) in -w "\n%{http_code}\n%{redirect_url}".
        import subprocess
        with (
            patch("shutil.which", return_value="/usr/bin/curl"),
            patch(
                "subprocess.run",
                return_value=subprocess.CompletedProcess([], 0, stdout=b"hello\r\n200\r\n"),
            ),
        ):
            st, redir, raw = share._http_get("https://www.bilibili.com/opus/1")
            self.assertEqual(st, "200")
            self.assertEqual(redir, "")
            self.assertEqual(raw.strip(), b"hello")
