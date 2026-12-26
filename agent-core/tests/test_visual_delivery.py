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

    def set_lesson(self, title, text):
        self.source.write_text(text, encoding="utf-8")
        self.topic.update(topic=title, refs=[dict(unit=ingest([self.source]).units[0].id, quote=text)],
                          blocks=[dict(kind="paragraph", text=text)])
        self.pack.update(course="工科", title="读图")
        self.profile.write_text(json.dumps(dict(courses=[dict(name="工科", topics=[
            dict(name=title, kind="理论")])])), encoding="utf-8")

    def test_empty_reference_and_flowchart_do_not_pass_for_wiring(self):
        self.set_lesson("电路分析", "如图所示，电路中有两支路，求端口电压。")
        self.topic["blocks"].append(dict(kind="pattern", title="解题顺序", cue="端口电压",
                                         steps=["断开负载", "标注电势", "计算电压"]))
        for mode in ("auto", "manual", "required"):
            self.topic["visual_mode"] = mode
            r = self.run_tf("check", "--brief")
            self.assertFalse(r["ok"])
            self.assertIn("正文指向图片", str(r["errors"]))
        self.topic["visual_mode"] = "auto"
        self.topic["blocks"][0]["text"] = "电路中有两支路，求端口电压。"
        r = self.run_tf("check", "--brief")
        self.assertFalse(r["ok"])
        self.assertIn("仅有流程图", str(r["errors"]))
        self.topic["blocks"].append(dict(kind="circuit", topology="parallel_current"))
        self.assertTrue(self.run_tf("check", "--brief")["ok"])

    def test_symbolic_fallback_is_bounded_and_respects_text_only(self):
        self.set_lesson("电阻并联", "并联的两支路接在相同的两个节点上。")
        self.topic["blocks"].append(dict(kind="pattern", title="解题顺序", cue="并联",
                                         steps=["定位节点", "比较电压", "计算电流"]))
        r = self.run_tf("check")
        self.assertEqual(r["lecture_circuits"]["0:auto"]["values"], {})
        self.assertEqual(r["coverage"]["teaching_counts"][0]["auto_visuals"], 1)
        web = self.root / "parallel.html"
        self.assertEqual(self.run_tf("web", "--out", str(web))["lecture_figures"], 1)
        self.assertIn("原理示例", web.read_text(encoding="utf-8"))
        self.topic["visual_mode"] = "manual"
        self.assertEqual(self.run_tf("web", "--out", str(self.root / "text.html"))["lecture_figures"], 0)
        self.topic["visual_mode"] = "auto"
        self.set_lesson("复杂桥式网络", "含受控源的电路不能只凭元件数量推断连接关系。")
        r = self.run_tf("check")
        self.assertFalse(r["lecture_circuits"])
        self.assertIn("建议配图", str(r["warnings"]))

    def test_equivalent_circuit_is_not_an_exercise_attachment(self):
        self.set_lesson("戴维南等效电路", "先断开负载，计算端口开路电压。")
        r = self.run_tf("check")
        self.assertEqual(r["lecture_circuits"]["0:auto"]["topology"], "thevenin")
        self.pack["drills"] = [dict(id="D1", topic=self.topic["topic"], points=5,
                                    prompt="观察下图，说明负载的位置。", answer="接在端口两端。",
                                    steps=["定位输出端口。", "沿导线找到负载。"],
                                    verification=dict(verifier="manual_rubric"))]
        self.assertIn("未附图", str(self.run_tf("check", "--brief")["errors"]))

    def test_force_and_curve_need_relevant_artwork(self):
        for name, spec in [
            ("斜面受力分析", dict(kind="fbd_forces", incline_deg=30, forces=[
                dict(label="mg", angle_deg=-90), dict(label="N", angle_deg=120)])),
            ("函数图像", dict(kind="function_plot", expr="x**2", x_min=-2, x_max=2)),
        ]:
            self.set_lesson(name, "先找到研究对象与坐标方向，再判断变化。")
            self.topic["blocks"].append(dict(kind="circuit", topology="series_current"))
            self.assertIn("缺少专业配图", str(self.run_tf("check", "--brief")["errors"]))
            self.topic["blocks"][-1] = dict(kind="diagram", spec=spec)
            self.assertTrue(self.run_tf("check", "--brief")["ok"])

    def test_circuit_schematics_and_invalid_values(self):
        from typing import get_args
        from termfinale.contracts import CircuitTeachingBlock
        self.set_lesson("电路图", "先沿导线确定各个元件两端的节点。")
        for topology in get_args(CircuitTeachingBlock.model_fields["topology"].annotation):
            self.topic["blocks"].append(dict(kind="circuit", topology=topology))
        r = self.run_tf("check")
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(len({d["sha256"] for d in r["lecture_circuits"].values()}), 8)
        self.topic["blocks"][1]["values"] = dict(V=12, R1=10)
        self.assertIn("R2", str(self.run_tf("check")["errors"]))
        for invalid in (0, -1, True, "100 Ω", float("inf")):
            with self.assertRaises(ValueError):
                CircuitTeachingBlock(topology="series_current", values=dict(V=12, R1=10, R2=invalid))

    @unittest.skipUnless(shutil.which("typst"), "Typst fixture")
    def test_lecture_circuit_pdf_and_web(self):
        self.set_lesson("串联分压", "分压输出端接在下方电阻的两端。")
        self.topic.update(visual_mode="required")
        self.topic["blocks"].append(dict(kind="circuit", topology="voltage_divider",
                                         values=dict(V=4.5, R1=1000, R2=2000), note="观察两个开口端。"))
        out = self.root / "divider"
        info = self.run_tf("export", "--pdf", "lecture", "--with-web", "--out", str(out), "--brief")
        self.assertTrue(info["ok"], info.get("errors"))
        svg, = (out / "assets").glob("diagram-*.svg")
        html = (out / "study_app.html").read_text(encoding="utf-8")
        for data in (html, svg.read_text(encoding="utf-8")):
            self.assertIn("Vout", data)
            self.assertIn("4.5 V", data)
        import pdfplumber
        with pdfplumber.open(out / "lecture.pdf") as pdf:
            page = pdf.pages[0]
            self.assertIn("双电阻串联分压电路", page.extract_text())
            self.assertIn("观察两个开口端", page.extract_text())
            self.assertTrue(page.curves or page.lines)

    def test_gate_fallback_and_experiment_feedback(self):
        self.set_lesson("异或门", "两路输入相同则输出为零，不同则输出为一。")
        web = self.root / "gate.html"
        self.assertEqual(self.run_tf("web", "--out", str(web))["lecture_figures"], 1)
        self.assertIn("XOR", web.read_text(encoding="utf-8"))
        self.set_lesson("标准曲线", "把已知浓度和吸光度作为坐标，再根据未知样读数反求。")
        table = dict(kind="table", caption="标定数据", headers=["浓度", "吸光度"],
                     rows=[["0","0.1"],["1","0.3"],["2","0.5"]], plot="linear", inverse_y=0.4)
        self.topic["blocks"].append(table)
        report = self.run_tf("check", "--brief")
        row = report["coverage"]["teaching_counts"][0]
        self.assertEqual(row["lecture_diagrams"], 1)
        self.assertAlmostEqual(row["diagram_readings"][0]["inverse_x"], 1.5)
        table["inverse_y"] = 2
        self.assertIn("标定区间", str(self.run_tf("check", "--brief")["errors"]))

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

    def test_same_slide_crops_and_exact_evidence(self):
        from PIL import ImageDraw
        from pptx import Presentation
        from pptx.util import Inches
        picture = self.root / "both.png"
        image = Image.new("RGB", (320, 120), "red")
        ImageDraw.Draw(image).rectangle((160, 0, 319, 119), fill="blue")
        image.save(picture)
        self.source = self.root / "课件.pptx"
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_picture(str(picture), 0, 0).crop_right = .5
        slide.shapes.add_picture(str(picture), Inches(4), 0).crop_left = .5
        deck.save(self.source)
        directory = self.root / "assets"
        red, blue = ingest([self.source], assets_dir=directory).assets
        for rec, rgb in [(red,(255,0,0)), (blue,(0,0,255))]:
            with Image.open(directory / rec.rel_path) as im:
                self.assertEqual(im.size, (160,120))
                self.assertEqual(im.getcolors(), [(19200, rgb)])
        ref = dict(unit=red.unit_id, asset_id=blue.id, visual_note="已确认左半图为红色")
        self.topic.update(refs=[ref])
        self.assertIn("图片错配", str(self.run_tf("check","--brief")["errors"]))
        ref["asset_id"] = red.id
        block = dict(kind="figure", asset_id=red.id, caption="左图", unit=blue.unit_id)
        self.topic["blocks"].append(block)
        self.assertIn("插图对象错配", str(self.run_tf("check","--brief")["errors"]))
        block["unit"] = red.unit_id
        self.assertTrue(self.run_tf("check","--brief")["ok"])
        self.topic["anchors"] = [dict(block=1, refs=[0], basis="paraphrase")]
        block.update(unit=blue.unit_id,asset_id=blue.id)
        self.assertIn("绑定的图片不一致", str(self.run_tf("check","--brief")["errors"]))

    def test_rotated_phone_photo(self):
        self.source = self.root / "board.jpg"
        photo = Image.new("RGB", (200,100), "white")
        exif = photo.getexif()
        exif[274] = 6
        photo.save(self.source, exif=exif)
        asset = ingest([self.source]).assets[0]
        self.assertEqual((asset.width, asset.height), (100,200))

    def test_reflow_and_unsafe_plot(self):
        flow = dict(kind="flowchart", steps=[dict(id="a", label="先检查信息是否完整再开始"),dict(id="b", label="继续")],
                    edges=[dict(src="a",dst="b")])
        scene = compile_diagram(flow)
        labels = [p["text"] for p in scene["primitives"] if p["op"]=="textbox"]
        self.assertIn("\n", labels[0])
        self.assertEqual(labels[0].replace("\n",""),flow["steps"][0]["label"])
        flow["steps"][0]["label"] = "超出框高"*20
        with self.assertRaisesRegex(ValueError,"缩短标签"):
            compile_diagram(flow)
        with self.assertRaisesRegex(ValueError,"标记点"):
            compile_diagram(dict(kind="function_plot",expr="x**2",points=[dict(x=8,y=64)]))
        with self.assertRaisesRegex(ValueError,"阴影"):
            compile_diagram(dict(kind="function_plot",expr="1/x",shade_interval=[-1,1]))

    @unittest.skipUnless(shutil.which("typst"), "Typst fixture")
    def test_exam_caption_and_review_separation(self):
        import pdfplumber
        self.source = self.root / "原图.png"
        Image.new("RGB", (240, 170), "navy").save(self.source)
        asset = ingest([self.source]).assets[0]
        ref = dict(unit=asset.unit_id, asset_id=asset.id, visual_note="核对矩形范围和颜色")
        self.topic.update(refs=[ref])
        self.topic["blocks"].append(dict(kind="figure",asset_id=asset.id,caption="泄题测试专用图注"))
        self.pack["exam"] = [dict(id="Q1",topic="算法流程",points=10,prompt="请说明下图的外形及其颜色。",
                                  answer="深蓝色矩形",steps=["观察四条边与四个直角，确定为矩形（5 分）","观察内部填色为深蓝色（5 分）"],
                                  asset_ids=[asset.id],verification=dict(verifier="manual_rubric"))]
        out = self.root / "kit"
        r = self.run_tf("export","--study-kit","--preview","--out",str(out),"--brief")
        self.assertTrue(r["ok"], r.get("errors"))
        self.assertEqual(len(r["delivery"]),4)
        self.assertEqual(set(r["review_sheets"]),{"lecture","exam","answers"})
        for name, sheets in r["review_sheets"].items():
            with Image.open(sheets[0]) as sheet:
                self.assertGreaterEqual(sheet.width,500)
            with pdfplumber.open(out/(name+".pdf")) as doc:
                text = "".join(p.extract_text() for p in doc.pages)
                self.assertEqual("泄题测试专用图注" in text,name=="lecture")
