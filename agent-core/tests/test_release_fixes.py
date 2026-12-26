"""Regression cases from the compat.5 release review."""

import json
from pathlib import Path
import shutil
import tempfile
import unittest

import pdfplumber
from pydantic import ValidationError

from test_pipeline import fixture
from termfinale.assessment import bind_prompt
from termfinale.audit import _quote_matches
from termfinale.cli import execute, read_content
from termfinale.contracts import (
    CodeListingBlock,
    EvidenceRef,
    ProseBlock,
    VerificationSpec,
    ensure_course_pack,
)
from termfinale.mcp_server import _build_argv, handle_request


def long_course(root):
    req, draft, _ = fixture(root)
    pack = ensure_course_pack(draft)
    topic = pack.topics[0]
    prose = "".join(
        f"在第{i}个位置，比较割线斜率与切线斜率，记录步长缩小时两者之差。"
        for i in range(1, 112)
    )
    topic.blocks.insert(0, ProseBlock(text=prose + "正文末段核对"))
    topic.blocks.append(
        CodeListingBlock(
            title="逐点对照",
            source="\n".join(
                f"# sample {i}: compare slope and derivative" for i in range(110)
            )
            + "\n# ENDLISTING",
        )
    )
    q = pack.exam[0]
    q.question_type = "essay"
    q.prompt = prose + "题干末段核对"
    q.steps = [f"在第{i}个位置比较两侧差商。" for i in range(1, 26)]
    q.steps.append("步骤末段核对")
    q.answer = (
        "\n".join(
            f"第{i}组：先固定切点，然后缩小步长，最后比较左右极限。"
            for i in range(1, 115)
        )
        + "\n答案末段核对"
    )
    q.rubric_note = "评分末段核对"
    q.verification = VerificationSpec(
        verifier="manual_rubric", required_points=["切点"]
    )
    (root / "profile.json").write_text(req.model_dump_json(), encoding="utf-8")
    (root / "pack.json").write_text(pack.model_dump_json(), encoding="utf-8")
    return pack


class ReleaseFixes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_learner_preferences_reach_all_entry_points(self):
        root = Path(__file__).resolve().parents[1]
        for path in (
            "termfinale/SKILL.md",
            "termfinale/references/workflow.md",
            "adapters/termfinale/SKILL.md",
        ):
            text = (root / path).read_text(encoding="utf-8")
            self.assertIn("用户明确的教学偏好优先", text[:500])
            self.assertIn("先确认复习目标", text[:1000])
            self.assertIn("等待回复，不运行工具或生成文件", text)
            self.assertIn("仅在用户要求或同意文件交付时", text)
            self.assertIn("来源核验", text)
            self.assertIn("安全", text)
            self.assertNotIn("模拟卷应至少 3 题", text)
            self.assertNotIn("四步人话准则", text)

    def test_guidance_is_consistent_across_hosts(self):
        root = Path(__file__).resolve().parents[1]
        branches = []
        for path in ("termfinale/SKILL.md", "termfinale/references/workflow.md",
                     "adapters/termfinale/SKILL.md"):
            text = (root / path).read_text(encoding="utf-8")
            start = text.index("**先确认复习目标")
            guide = text[start:text.index("\n\n", text.index("按需引导，", start))]
            for rule in ("每轮只问一个问题", "首屏不列知识点表格", "第 1 步", "选成果", "已知不重复问", "直接继续", "格式不明先问", "等作答",
                         "赶考或多门课", "无记录", "不套用旧画像", "不能冒充原文",
                         "不覆盖原件", "生成中断", "人工复核", "导出个人记录"):
                self.assertIn(rule, guide, path)
            branches.append(guide)
        self.assertEqual(len(set(branches)), 1)

    def test_indices_do_not_collapse(self):
        for symbol in ("x₂", "x2", "x³"):
            self.assertFalse(_quote_matches(f"函数为 {symbol}。", "函数为 x²。"))
        self.assertFalse(_quote_matches("水分子 H2O", "水分子 H₂O"))
        self.assertTrue(_quote_matches("目前 a <= b²", "⽬前 𝑎 ⩽ 𝑏²"))

    def test_mcp_partial_failure_retains_diagnostics(self):
        good, bad = self.root / "notes.md", self.root / "broken.pdf"
        good.write_text("课堂记录中的幂法则。", encoding="utf-8")
        bad.write_bytes(b"%PDF-1.4\n")

        def ingest(*paths):
            result = handle_request(
                dict(
                    id=1,
                    jsonrpc="2.0",
                    method="tools/call",
                    params=dict(
                        name="tf_ingest", arguments=dict(files=list(map(str, paths)))
                    ),
                )
            )["result"]
            ledger = json.loads(result["content"][0]["text"])
            return result["isError"], {u["state"] for u in ledger["units"]}

        self.assertEqual(ingest(good), (False, {"ok"}))
        self.assertEqual(ingest(bad), (True, {"failed"}))
        self.assertEqual(ingest(good, bad), (True, {"ok", "failed"}))
        args = _build_argv("tf_ingest", {"files": ["a.pdf"], "pages": "2-3"})
        self.assertEqual(args.count("--pages"), 1)

    def test_schema_and_guards(self):
        schema = Path(__file__).resolve().parents[1] / "docs/pack.schema.json"
        self.assertEqual(
            json.loads(schema.read_text(encoding="utf-8")), execute(["schema", "pack"])
        )
        text = "推导" * 3000
        spec = dict(verifier="numeric_unit", vars={"x": 5}, formula_expr="2*x")
        self.assertEqual(bind_prompt(text + "{{x}}", spec), text + "5")
        with self.assertRaises(ValueError):
            bind_prompt(text + "{{z}}", spec)
        with self.assertRaises(ValidationError):
            ProseBlock(text=text + "<script>")
        with self.assertRaises(ValidationError):
            EvidenceRef(unit="p1", quote=text)
        huge = self.root / "too-big.json"
        huge.write_bytes(b" " * (2 * 1024**2 + 1))
        with self.assertRaisesRegex(ValueError, "2 MiB"):
            read_content(huge)

    @unittest.skipUnless(shutil.which("typst"), "Typst required")
    def test_long_course_survives_export(self):
        pack = long_course(self.root)
        self.assertEqual(read_content(self.root / "pack.json"), pack)
        out = self.root / "print"
        report = execute(
            [
                "export",
                str(self.root / "profile.json"),
                str(self.root / "pack.json"),
                str(self.root / "sample.docx"),
                "--out",
                str(out),
                "--all-outputs",
            ]
        )
        self.assertTrue(report["ok"], report.get("errors"))
        web = (out / "study_app.html").read_text(encoding="utf-8")
        for name, endings in (
            ("lecture", ["正文末段核对", "ENDLISTING"]),
            ("exam", ["题干末段核对"]),
            ("answers", ["步骤末段核对", "答案末段核对", "评分末段核对"]),
        ):
            with pdfplumber.open(out / f"{name}.pdf") as pdf:
                text = "".join("".join(p.extract_text().split()) for p in pdf.pages)
            for ending in endings:
                self.assertIn(ending, web)
                self.assertIn(ending, text)

    def test_v103_onboarding_formulas_and_font_fallback(self):
        from unittest.mock import patch
        from termfinale.math_format import clean_math_for_plain_display, to_typst_math
        from termfinale.publish import font_selection

        root = Path(__file__).resolve().parents[1]
        # 1. Codex openai.yaml proactively guides rather than jumping straight to one question
        oy = (root / "termfinale/agents/openai.yaml").read_text(encoding="utf-8")
        self.assertNotIn("先从最容易出错的一题开始", oy)
        self.assertIn("先提问了解", oy)

        # 2. Formula rendering: \[...\], \(...\), and \; work in BOTH PDF (Typst) and Web/Anki
        t_bracket = to_typst_math(r"\[\int_0^1 x^2 \, dx = \frac{1}{3}\]", allow_atom=True, display_style=True)
        self.assertIsNotNone(t_bracket)
        self.assertIn("integral", t_bracket)
        t_semi = to_typst_math(r"\int_0^1 f(x) \; \mathrm{d}x", allow_atom=True)
        self.assertIsNotNone(t_semi)
        t_eval = to_typst_math(r"\left. F(x) \right|_a^b", allow_atom=True)
        self.assertIsNotNone(t_eval)

        w_bracket = clean_math_for_plain_display(r"\[\int_0^1 x^2 \, \mathrm{d}x = \frac{1}{3}\]", formula=True)
        self.assertNotIn("\\", w_bracket)
        self.assertIn("∫", w_bracket)
        w_inline = clean_math_for_plain_display(
            r"已知 $x \in \mathbb{R},\; f(x) \quad \text{and} \quad \|v\| \ge 0$"
        )
        self.assertNotIn("\\", w_inline)
        self.assertIn("ℝ", w_inline)
        self.assertIn("‖v‖", w_inline)

        # 3. Cross-platform CJK font fallback: open pair -> single open -> macOS/Windows system fallback
        with patch("termfinale.publish.subprocess.check_output", return_value="PingFang SC\nSongti SC\n"):
            self.assertEqual(font_selection(), ("PingFang SC", "Songti SC", False))
        with patch("termfinale.publish.subprocess.check_output", return_value="Microsoft YaHei\nSimSun\n"):
            self.assertEqual(font_selection(), ("Microsoft YaHei", "SimSun", False))
        with patch("termfinale.publish.subprocess.check_output", return_value="Noto Sans CJK SC\n"):
            self.assertEqual(font_selection(), ("Noto Sans CJK SC", "Noto Sans CJK SC", True))

        # 4. doctor reports core_ready, active_fonts, font_source, and v1.4.1
        doc = execute(["doctor"])
        self.assertTrue(doc["core_ready"])
        self.assertEqual(doc["revision"], "v1.4.1")
        self.assertIn("active_fonts", doc)
        self.assertIn("font_source", doc)

    def test_v104_offline_web_rich_math_no_garble_and_onboarding_guide(self):
        from termfinale.interactive_export import export_interactive_html
        from termfinale.math_format import render_rich_html

        # 1. Rich HTML math: stacked fractions, sub/sup, cases, Chinese \text, XSS safe
        h = render_rich_html(
            r"已知 **重点** $u_C(t) = 6 + 6e^{-t/(15\text{ ms})} + \frac{1}{2x}$ 且 $\begin{cases} x, & x\ge 0 \\ -x, & x<0 \end{cases}$ <script>alert(1)</script>"
        )
        self.assertIn("<strong>重点</strong>", h)
        self.assertIn("m-frac", h)
        self.assertIn("<sup>", h)
        self.assertIn("<sub>", h)
        self.assertIn("m-cases", h)
        self.assertNotIn("\\frac", h)
        self.assertNotIn("\\text", h)
        self.assertNotIn("<script>", h)

        # 2. Exported study_app.html formats ALL cards (including drill/exam backs), questions & onboarding guide
        req, draft, source = fixture(self.root)
        pack = ensure_course_pack(draft)
        pack.drills[0].prompt = r"计算 $\frac{1}{2} + \int_0^1 x^2 \, dx$ 并说明原因。"
        pack.drills[0].steps = [r"先由幂法则得 $\frac{1}{3}$。", r"相加得 $\frac{5}{6}$。"]
        pack.drills[0].trap = r"切勿把 $x_1^2$ 算成 $2x_1$。"
        out_html = self.root / "study_v104.html"
        rep = export_interactive_html(req, pack, source, out_html)
        self.assertTrue(rep["ok"], rep.get("errors"))
        raw = out_html.read_text(encoding="utf-8")
        self.assertIn('id="guide-banner"', raw)
        self.assertIn("① 课程讲义", raw)
        self.assertIn("立即开始限时模考", raw)
        data, _ = json.JSONDecoder().raw_decode(raw.split("const DATA = ", 1)[1])
        self.assertEqual(data["topic_count"], len(pack.topics))
        for card in data["cards"]:
            self.assertIn("front_html", card)
            self.assertIn("back_html", card)
            self.assertNotIn("\\frac", card["back_html"])
            self.assertNotIn("\\,", card["back_html"])
        q0 = data["questions"][0]
        self.assertIn("m-frac", q0["prompt_html"])
        self.assertNotIn("\\,", q0["prompt_html"])
        self.assertIn("<sub>", q0["trap_html"])

    def test_v105_global_install_all_hosts_and_intake_guard(self):
        import importlib.util
        from unittest.mock import patch

        agent_core = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("installer_v105", agent_core / "setup_skill.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        fake_home = self.root / "fake_home"
        fake_home.mkdir()
        with (
            patch.object(module.subprocess, "run"),
            patch.object(
                module.subprocess,
                "check_output",
                return_value=b'{"version":"1.0.5","pdf_ready":true,"typst":true}',
            ),
        ):
            module.install(fake_home, "all", True, True, global_install=True)

        canon = (fake_home / ".agents/skills/termfinale").resolve()
        self.assertTrue((canon / "SKILL.md").is_file())
        for rel in (
            ".codex/skills/termfinale",
            ".claude/skills/termfinale",
            ".cursor/skills/termfinale",
            ".dsh/skills/termfinale",
            ".kimi-code/skills/termfinale",
            ".workbuddy/skills/termfinale",
            ".gemini/config/skills/termfinale",
            ".gemini/antigravity/skills/termfinale",
        ):
            alias = fake_home / rel
            self.assertEqual(alias.resolve(), canon, f"missing global link: {rel}")

        # Verify strengthened intake rule & global bridge fallback
        skill_text = (agent_core / "termfinale/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("如果关键定制信息仍有缺失", skill_text)
        bridge_text = (agent_core / "adapters/termfinale/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("~/.agents/skills/termfinale/SKILL.md", bridge_text)

        # Verify v1.0.6 automatic migration of an older project-local install in a course folder
        old_course = self.root / "old_course"
        old_local = old_course / ".agents/skills/termfinale"
        (old_local / "fonts").mkdir(parents=True)
        (old_local / "SKILL.md").write_text("---\nname: termfinale\n---\nold-v102", encoding="utf-8")
        (old_local / "fonts/custom.ttf").write_bytes(b"fontbytes")
        (old_course / ".dsh/skills").mkdir(parents=True)
        (old_course / ".dsh/skills/termfinale").symlink_to(old_local)
        (old_course / "profile.json").write_text('{"courses":[]}', encoding="utf-8")

        with (
            patch.object(module.subprocess, "run"),
            patch.object(
                module.subprocess,
                "check_output",
                return_value=b'{"version":"1.0.6","pdf_ready":true,"typst":true}',
            ),
        ):
            module.install(
                fake_home,
                "all",
                True,
                True,
                global_install=True,
                cleanup_dirs=[old_course],
            )

        # Old local shadow & alias removed, backed up safely, fonts migrated, user files untouched
        self.assertFalse(old_local.exists())
        self.assertFalse((old_course / ".dsh/skills/termfinale").exists())
        self.assertEqual((old_course / "profile.json").read_text(encoding="utf-8"), '{"courses":[]}')
        self.assertTrue((fake_home / ".agents/skills/termfinale/fonts/custom.ttf").is_file())
        backups = list((old_course / ".termfinale").glob("migrated-to-global-*"))
        self.assertEqual(len(backups), 1)
        self.assertIn("old-v102", (backups[0] / "SKILL.md").read_text(encoding="utf-8"))

    def test_v141_resilient_mirror_selection_timeout_fallback_and_non_interactive_install(self):
        import importlib.util
        import subprocess
        from unittest.mock import patch

        agent_core = Path(__file__).resolve().parents[1]
        repo_root = agent_core.parent
        spec = importlib.util.spec_from_file_location("installer_v141", agent_core / "setup_skill.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        # 1. Mirror race picks Tsinghua first when official pypi.org fails to connect
        class _DummySock:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        def fake_connect(addr, timeout=1.5):
            if addr[0] == "pypi.org":
                raise OSError("timeout")
            return _DummySock()

        with patch.dict("os.environ", {}, clear=True), patch("socket.create_connection", side_effect=fake_connect):
            mirrors = module._pick_pypi_mirrors()
        self.assertEqual(mirrors[0][1], module._PYPI_TSINGHUA)
        self.assertIsNone(mirrors[1][1])

        # 2. Explicit PIP_INDEX_URL disables mirror probing
        with patch.dict("os.environ", {"PIP_INDEX_URL": "https://example.invalid/simple"}, clear=True):
            self.assertEqual(module._pick_pypi_mirrors(), [("已配置源", None)])

        # 3. TimeoutExpired on primary PyPI mirror falls back to secondary mirror instead of crashing
        calls = []

        def fake_run(cmd, **kwargs):
            self.assertEqual(kwargs.get("stdin"), subprocess.DEVNULL)
            calls.append(list(map(str, cmd)))
            if "--offline" in cmd:
                raise subprocess.CalledProcessError(1, cmd)
            if "pip" in cmd and "install" in cmd and "--index-url" not in cmd:
                raise subprocess.TimeoutExpired(cmd, 150)
            return subprocess.CompletedProcess(cmd, 0)

        target = self.root / "mirror_fallback_course"
        target.mkdir()
        with (
            patch.object(module, "_find_uv", return_value="/usr/bin/uv"),
            patch.object(module, "_pick_pypi_mirrors", return_value=[("默认源", None), ("清华镜像", module._PYPI_TSINGHUA)]),
            patch.object(module.subprocess, "run", side_effect=fake_run),
            patch.object(
                module.subprocess,
                "check_output",
                return_value=b'{"version":"1.4.1","core_ready":true,"pdf_ready":true,"typst":true}',
            ),
        ):
            module.install(target, "agents", True, True)
        self.assertTrue(any(module._PYPI_TSINGHUA in c for c in calls))

        # 4. Global & local shell/PowerShell installers have retry, UTF-8 console setup, and BOM
        sh_global = (repo_root / "install-global.sh").read_text(encoding="utf-8")
        self.assertIn("download()", sh_global)
        self.assertIn("</dev/null", sh_global)
        ps_global = (repo_root / "install-global.ps1").read_text(encoding="utf-8")
        self.assertIn("Download-WithRetry", ps_global)
        self.assertIn("[Console]::OutputEncoding", ps_global)
        self.assertTrue((repo_root / "install-global.ps1").read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertTrue((agent_core / "install.ps1").read_bytes().startswith(b"\xef\xbb\xbf"))
        # Font download prefers jsDelivr CDN before GitHub raw
        setup_text = (agent_core / "setup_skill.py").read_text(encoding="utf-8")
        self.assertLess(setup_text.index("cdn.jsdelivr.net"), setup_text.index("raw.githubusercontent.com"))
