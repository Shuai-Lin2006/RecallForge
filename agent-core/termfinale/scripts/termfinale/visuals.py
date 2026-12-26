"""Use reviewed evidence or bounded teaching diagrams, never guessed source figures."""
from __future__ import annotations

import re

from .analog import LESSONS, analog_diagram
from .circuits import lecture_diagram
from .diagrams import compile_diagram


def reviewed_refs(topic):
    """A caption and a review note together nominate an image for the lecture."""
    if topic.visual_mode == "manual":
        return
    used = {b.asset_id for b in topic.blocks if b.kind in ("figure", "formula")}
    for b in topic.blocks:
        if b.kind == "example":
            used.update(b.asset_ids)
    for ref in topic.refs:
        if (ref.asset_id and ref.asset_id not in used and not ref.crop
                and (ref.caption or "").strip() and len((ref.visual_note or "").strip()) >= 6):
            used.add(ref.asset_id)
            yield ref


_GATES = {"与门":"AND", "或门":"OR", "非门":"NOT", "异或门":"XOR", "与非门":"NAND", "或非门":"NOR", "同或门":"XNOR"}


def supplemental_scene(topic):
    """Use canonical gate combinations or reuse short authored steps verbatim."""
    if topic.visual_mode != "auto" or any(
        b.kind in ("figure", "diagram", "circuit", "analog") or (b.kind == "table" and b.plot) or
        (b.kind == "example" and (b.asset_ids or b.diagram or (b.verification and b.verification.circuit)))
        for b in topic.blocks
    ) or any(r.crop for r in topic.refs) or any(reviewed_refs(topic)):
        return None
    gate = _GATES.get(topic.topic)
    if gate and not any(r.asset_id for r in topic.refs):
        return compile_diagram(dict(kind="timing", gate=gate))
    for b in topic.blocks:
        if b.kind not in ("experiment", "pattern"):
            continue
        steps = b.steps if b.kind == "pattern" else b.procedure
        if 3 <= len(steps) <= 8 and all(0 < len(v.strip()) <= 12 for v in steps):
            return compile_diagram(dict(
                kind="flowchart", direction="TB", caption=b.title + " · 步骤",
                steps=[dict(id=str(i), label=v) for i, v in enumerate(steps)],
                edges=[dict(src=str(i), dst=str(i+1)) for i in range(len(steps)-1)],
            ))
    return None


# Hints only. No diagnosis, no assertion of correctness, no synthetic evidence.
_HINTS = [
    (r"解剖|组织切片|病理切片|影像学|显微结构|anatomy|histology|radiograph", "核对脱敏原图、方位与标记，用 figure 做定位辨认"),
    (r"剖面|投影图|三视图|几何|结构式|构造图|截面", "用原图或 geometry_vectors 说明空间关系"),
    (r"供需|供给曲线|需求曲线|均衡价格|supply and demand", "用 econ_curves 标轴并区分移动与位移"),
    (r"正态分布|概率密度|normal distribution", "用 distribution 说明面积与区间"),
    (r"二叉树|状态机|拓扑排序|遍历|binary tree", "用 tree_graph 标出访问顺序或转移条件"),
    (r"流程|通路|传导路径|反馈回路|作用机制|发病机制|审批程序|pathway", "用 flowchart 标明方向与分支条件"),
    (r"时间轴|历史沿革|事件顺序|chronology", "用 timeline 区分先后与因果"),
]
# A specific drawing task in the heading is stronger than a mention in passing.
_ENGINEERING = [
    (r"触发器", r"触发器时序图", {"flipflop"}, "用 flipflop 指定初态、采样沿和输入序列"),
    (r"卡诺图|组合逻辑|逻辑表达式|真值表", r"卡诺图|逻辑门电路图",
     {"logic"}, "用 logic 根据布尔表达式生成门电路和真值表"),
    (r"共射极|共基极|共集电极|共源极|运放|反相放大|同相放大|整流|稳压管", r"放大电路图|整流电路图",
     {"circuit"}, "用 analog 或已确认的原图，核对输入输出和偏置"),
    (r"简支梁|悬臂梁|剪力图|弯矩图", r"剪力图|弯矩图",
     {"beam"}, "用 beam 或原图核对支座、荷载位置与正负号"),
    (r"逻辑门|时序图|门电路", r"门时序图",
     {"timing"}, "用 timing 或原图标注各时段输入和输出"),
    (r"RC.{0,5}(?:充电|放电|充放电|暂态)", r"RC.{0,5}(?:充电|放电|充放电|暂态)曲线",
     {"rc_response", "function_plot"}, "用 rc_response 核对时间常数和初始电压"),
    (r"标准曲线|线性拟合|散点图", r"散点图",
     {"data_plot", "function_plot"}, "给两列数值表指定 plot，单位放在表头"),
    (r"电路|电桥|接线图|分压器|戴维南|诺顿|电阻的?[串并]联|串联分压|circuit",
     r"电路图|接线图|等效电路|电路分析|电路连接|串并联电路|电桥平衡",
     {"circuit", "logic"}, "用原图 figure 或正文 circuit / analog 块，核对节点与极性"),
    (r"受力|力矩|自由体|free.body", r"受力图|受力分析|自由体图",
     {"fbd_forces", "geometry_vectors", "beam"}, "用 fbd_forces 或原图标出对象、方向和坐标"),
    (r"切线|函数图|渐近线|函数曲线|tangent line", r"函数图[像象]|函数曲线|切线图",
     {"function_plot", "econ_curves", "rc_response", "data_plot"}, "用 function_plot 标明定义域和关键点"),
]
_LOOK = re.compile(r"如下图|如图所示|如图可知|图示电路|下图的|图中电路|由下图|由图可知|下图所示|见右图|见左图|见下图|见上图|观察下图|据图回答|根据下图|下图中|图中所示|figure below|diagram below", re.I)


# Only exact, unambiguous lesson titles may get a generic symbolic example.
# Never infer the wiring of a specific exercise from prose or its numbers.
_BASIC_CIRCUITS = {
    "戴维南等效": "thevenin", "戴维南定理": "thevenin",
    "诺顿等效": "norton", "诺顿定理": "norton",
    "双电阻串联": "series_current", "电阻串联": "series_current", "电阻的串联": "series_current",
    "双电阻并联": "parallel_current", "电阻并联": "parallel_current", "电阻的并联": "parallel_current",
    "串联分压": "voltage_divider", "电阻分压器": "voltage_divider", "电阻分压": "voltage_divider",
    "RC时间常数": "rc_time_constant", "一阶RC串联": "rc_time_constant",
    "惠斯通电桥平衡": "wheatstone_balance", "惠斯通电桥的平衡": "wheatstone_balance",
}


_ANALOG_TITLES = {title: key for key, (title, _) in LESSONS.items() if key != "custom"}
_ANALOG_TITLES.update({
    "共射放大电路": "common_emitter", "共基放大电路": "common_base",
    "射极跟随器": "emitter_follower", "共源极放大电路": "common_source",
    "反相放大器": "inverting", "同相放大器": "noninverting",
    "桥式整流电路": "bridge",
})


def _basic_circuit(title):
    name = re.sub(r"\s+", "", title).upper().removesuffix("电路")
    return _BASIC_CIRCUITS.get(name)


def inspect_visuals(pack, checked, counts, errors, warnings):
    circuits = {}
    for ti, (topic, row) in enumerate(zip(pack.topics, counts)):
        refs = list(reviewed_refs(topic))
        assets = len(refs) + sum(bool(r.crop) for r in topic.refs)
        kinds = []
        text = [topic.topic, topic.summary or "", topic.scaffold or "", topic.extension or "",
                *topic.key_points, *topic.notes, *topic.pitfalls]
        for bi, b in enumerate(topic.blocks):
            if b.kind == "figure":
                assets += 1
            elif b.kind == "table" and b.plot:
                kinds.append("data_plot")
            elif b.kind == "diagram":
                kinds.append(b.spec.kind)
            elif b.kind == "analog":
                try:
                    diagram = analog_diagram(b.preset, b.parts, b.note, b.ohms)
                    circuits[f"{ti}:{bi}"] = diagram
                    if diagram["gains"]:
                        row.setdefault("diagram_readings", []).append(
                            dict(block=bi, kind="analog", ideal_gain=diagram["gains"]))
                    kinds.append("circuit")
                except ValueError as exc:
                    errors.append(f"{topic.topic} 第 {bi+1} 块模电接线：{exc}")
            elif b.kind == "circuit":
                try:
                    circuits[f"{ti}:{bi}"] = lecture_diagram(b.topology, b.values, b.note)
                    kinds.append("circuit")
                except ValueError as exc:
                    errors.append(f"{topic.topic} 第 {bi+1} 块电路图：{exc}")
            elif b.kind == "example":
                assets += len(b.asset_ids)
                continue  # Question references must be satisfied by their own attachments.
            for field in ("title", "body", "text", "explanation", "context", "analysis", "cue"):
                text.append(getattr(b, field, None) or "")
            if b.kind == "pattern":
                text.extend(b.steps)
        for c in checked.values():
            if c["slot"] != "example" or c["topic"] != topic.topic:
                continue
            if c.get("vector_diagram"):
                kinds.append(c["vector_diagram"]["kind"])
            if c.get("diagram"):
                kinds.append("circuit" if c["diagram"].get("origin") == "schemdraw" else "molecule")

        body = " ".join(text)
        points_to_image = bool(_LOOK.search(body))
        auto = 0
        if not assets and not kinds and topic.visual_mode == "auto" and not points_to_image:
            topology = _basic_circuit(topic.topic)
            preset = _ANALOG_TITLES.get(topic.topic)
            if (topology or preset) and not any(r.asset_id for r in topic.refs):
                diagram = analog_diagram(preset) if preset else lecture_diagram(topology, {})
                diagram["caption"] += "（原理示例）"
                circuits[f"{ti}:auto"] = diagram
                kinds.append("circuit")
                auto = 1
            elif scene := supplemental_scene(topic):
                kinds.append(scene["kind"])
                auto = 1
        row.update(lecture_images=assets, lecture_diagrams=len(kinds), auto_visuals=len(refs) + auto)

        if not assets:
            _check_missing(topic, body, points_to_image, set(kinds), errors, warnings)
    return circuits


def _check_missing(topic, body, points_to_image, kinds, errors, warnings):
    if not kinds and topic.visual_mode == "required":
        errors.append(f"{topic.topic} 约定配图但讲义缺图，请添加 figure、circuit 或 diagram；仅引用图片不等于展示")
    if points_to_image and not kinds:
        errors.append(f"{topic.topic} 正文指向图片但本节没有图，请补图或改写为不依赖图片的完整说明")
    if topic.visual_mode == "manual":
        return
    if kinds and re.search(_HINTS[0][0], body, re.I):
        warnings.append(f"{topic.topic} 仅有示意图，形态辨认需核对脱敏原图，不能用步骤图替代")
    for pattern, title, matching, hint in _ENGINEERING:
        if not re.search(pattern, body, re.I) or matching.intersection(kinds):
            continue
        specific = re.search(title, topic.topic) and not re.search("流程|步骤", topic.topic)
        if kinds and not specific and kinds != {"flowchart"}:
            continue
        detail = "仅有流程图，" if kinds == {"flowchart"} else ""
        # Require a relevant visual for an explicit drawing task. Merely mentioning
        # a technical term must not prevent delivery of an unrelated lesson.
        if specific or (kinds and (points_to_image or topic.visual_mode == "required")):
            errors.append(f"{topic.topic} {detail}缺少专业配图：{hint}，见 deliver.md。"
                          "无可靠图源且无法重建时，改为独立文字说明，notes 写明缺口并设 visual_mode=manual")
        elif topic.visual_mode != "required":
            warnings.append(f"{topic.topic} {detail}建议配图：{hint}。缺少可信图源时说明限制")
    if not kinds:
        for pattern, hint in _HINTS:
            if re.search(pattern, body, re.I):
                warnings.append(f"{topic.topic} 建议配图：{hint}。缺少可信图源时说明限制")
                break
        else:
            if any(r.asset_id for r in topic.refs):
                warnings.append(f"{topic.topic} 已引用图片但未展示。核对后添加 figure 或补充图题和读图说明")


def check_prompt(key, prompt, result, asset_ids, errors):
    if _LOOK.search(prompt) and not (asset_ids or result.get("diagram") or result.get("vector_diagram")):
        errors.append(f"{key} 题面指向下图但未附图，请给本题附 asset_ids 或 diagram，避免依赖讲义")
