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
            for rule in ("已知不重复问", "直接继续", "格式不明先问", "等作答",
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
