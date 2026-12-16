"""Visual regression tests use synthetic course material, never student files."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from termfinale.cli import execute
from termfinale.diagrams import compile_diagram
from termfinale.documents import ingest
from termfinale.verifiers import _numeric_tree


class VisualDelivery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = patch.dict(os.environ, TERMFINALE_CACHE_DIR=str(self.root / "cache"))
        env.start()
        self.addCleanup(env.stop)
        self.source = self.root / "流程.txt"
        self.source.write_text("读取输入后需要检查边界，然后输出结果。", encoding="utf-8")
        self.topic = dict(topic="算法流程", refs=[dict(unit=ingest([self.source]).units[0].id,
                                                      quote="读取输入后需要检查边界")],
                          blocks=[dict(kind="paragraph", text="边界决定了哪些输入需要单独处理。")])
        self.pack = dict(course="算法", title="输入与输出", duration=30, attribution="自编",
                         topics=[self.topic])
        self.profile = self.root / "profile.json"
        self.profile.write_text(json.dumps(dict(courses=[dict(name="算法", topics=[
            dict(name="算法流程", kind="理论")])])), encoding="utf-8")

    def run_tf(self, action, *options):
        draft = self.root / "pack.json"
        draft.write_text(json.dumps(self.pack), encoding="utf-8")
        return execute([action, str(self.profile), str(draft), str(self.source), *options])

    def test_required_and_hints(self):
        r = self.run_tf("check", "--brief")
        self.assertTrue(r["ok"], r["errors"])
        self.assertIn("flowchart", str(r["warnings"]))
        self.topic["visual_mode"] = "required"
        r = self.run_tf("check", "--brief")
        self.assertFalse(r["ok"])
        self.assertIn("约定配图", str(r["errors"]))

    def test_sequence_or_manual(self):
        self.topic["blocks"].append(dict(kind="pattern", title="检查顺序", cue="输入有范围限制",
                                         steps=["读取输入", "检查边界", "输出结果"]))
        web = self.root / "test.html"
        result = self.run_tf("web", "--out", str(web))
        self.assertEqual(result["lecture_figures"], 1)
        self.assertIn("<svg", web.read_text(encoding="utf-8"))
        self.topic["visual_mode"] = "required"
        self.assertFalse(self.run_tf("check", "--brief")["ok"])
        self.topic["visual_mode"] = "manual"
        self.assertEqual(self.run_tf("web", "--out", str(self.root / "text.html"))["lecture_figures"], 0)

    def test_reviewed_source_and_cache(self):
        self.source = self.root / "原图.png"
        Image.new("RGB", (240, 170), "navy").save(self.source)
        directory = self.root / "figures"
        asset = ingest([self.source], assets_dir=directory).assets[0]
        with patch("termfinale.documents._ingest_internal", side_effect=AssertionError("cache miss")):
            again = ingest([self.source], assets_dir=self.root / "again")
            self.assertEqual(again.assets[0].sha256, asset.sha256)
            self.assertEqual((directory / asset.rel_path).read_bytes(),
                             (self.root / "again" / asset.rel_path).read_bytes())
        ref = dict(unit=asset.unit_id, asset_id=asset.id, visual_note="核对矩形范围和颜色")
        self.topic.update(refs=[ref], visual_mode="required")
        self.assertFalse(self.run_tf("check", "--brief")["ok"])
        ref["caption"] = "矩形示例"
        web = self.root / "read.html"
        with patch("termfinale.documents._ingest_internal", side_effect=AssertionError("cache miss")):
            report = self.run_tf("web", "--out", str(web))
        self.assertTrue(report["ok"], report.get("errors"))
        self.assertEqual(web.read_text(encoding="utf-8").count("data:image/png;base64,"), 1)
        self.topic["blocks"].append(dict(kind="figure", asset_id=asset.id, caption="已明确插图"))
        self.assertEqual(self.run_tf("web", "--out", str(self.root / "once.html"))["lecture_figures"], 1)
        with self.assertRaises(ValueError):
            ingest([self.source], assets_dir=directory)

    @unittest.skipUnless(shutil.which("typst"), "Typst fixture")
    def test_source_crop_pdf_and_standalone_html(self):
        src = self.root / "input.typ"
        src.write_text("Boundary check before output\n\n#rect(width: 50pt, height: 30pt)", encoding="utf-8")
        self.source = src.with_suffix(".pdf")
        subprocess.run(["typst", "compile", str(src), str(self.source)], check=True, timeout=20)
        unit = ingest([self.source]).units[0]
        self.topic.update(refs=[dict(unit=unit.id, quote="Boundary check", crop=[0, 0, .5, .4],
                                     caption="输入边界示意", visual_note="矩形表示有效范围")])
        web = self.root / "standalone.html"
        info = self.run_tf("web", "--out", str(web))
        self.assertTrue(info["ok"], info.get("errors"))
        self.assertEqual(info["lecture_figures"], 1)
        out = self.root / "kit"
        info = self.run_tf("export", "--pdf", "lecture", "--with-web", "--out", str(out), "--brief")
        self.assertTrue(info["ok"], info.get("errors"))
        for page in [web, out / "study_app.html"]:
            self.assertIn("data:image/png;base64,", page.read_text(encoding="utf-8"))
        self.assertTrue((out / "assets/src-0-0.png").exists())

    def test_plot_limits_and_cache(self):
        _numeric_tree.cache_clear()
        plot = dict(kind="function_plot", expr="x**2", x_min=-2, x_max=2, tangent_at=1.95)
        scene = compile_diagram(plot)
        self.assertEqual(_numeric_tree.cache_info().misses, 1)
        for prim in scene["primitives"]:
            if prim["op"] == "line" and prim["color"] == "crimson":
                self.assertTrue(0 <= prim["y2"] <= scene["height_mm"])
        for expr in ["abs(x)", "x+", "x^2"]:
            with self.assertRaises(ValueError):
                compile_diagram(dict(plot, expr=expr, tangent_at=0))

    def test_signed_bar_and_long_flow(self):
        scene = compile_diagram(dict(kind="distribution", dist="bar", categories=["甲", "乙"], values=[-3, 2]))
        a, b = [p for p in scene["primitives"] if p["op"] == "rect"]
        self.assertGreater(a["h"], 0)
        self.assertAlmostEqual(a["y"], b["y"] + b["h"], places=1)
        scene = compile_diagram(dict(kind="flowchart", steps=[dict(id=str(i), label="阶段") for i in range(8)],
                                     edges=[dict(src=str(i), dst=str(i+1)) for i in range(7)]))
        boxes = [p for p in scene["primitives"] if p["op"] == "rect"]
        self.assertTrue(all(a["y"]+a["h"] < b["y"] for a,b in zip(boxes,boxes[1:])))
