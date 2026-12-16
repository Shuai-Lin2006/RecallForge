"""Choose only authored, reviewed visuals. Never guess anatomy or page associations."""
from __future__ import annotations

import re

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


def sequence_scene(topic):
    """Reuse short authored steps verbatim, without inferring new causal relationships."""
    if topic.visual_mode != "auto" or any(
        b.kind in ("figure", "diagram") or
        (b.kind == "example" and (b.asset_ids or b.diagram)) for b in topic.blocks
    ) or any(r.crop for r in topic.refs) or any(reviewed_refs(topic)):
        return None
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
    (r"电路|电桥|接线图|circuit", "用核对过的电路原图或电路验证器，注明节点与极性"),
    (r"受力|力矩|自由体|free.body", "用 fbd_forces 或原图标出对象、方向和坐标"),
    (r"剖面|投影图|三视图|几何|结构式|构造图|截面", "用原图或 geometry_vectors 说明空间关系"),
    (r"切线|函数图|渐近线|函数曲线|tangent line", "用 function_plot 标明定义域和关键点"),
    (r"供需|供给曲线|需求曲线|均衡价格|supply and demand", "用 econ_curves 标轴并区分移动与位移"),
    (r"正态分布|概率密度|normal distribution", "用 distribution 说明面积与区间"),
    (r"二叉树|状态机|拓扑排序|遍历|binary tree", "用 tree_graph 标出访问顺序或转移条件"),
    (r"流程|通路|传导路径|反馈回路|作用机制|发病机制|审批程序|pathway", "用 flowchart 标明方向与分支条件"),
    (r"时间轴|历史沿革|事件顺序|chronology", "用 timeline 区分先后与因果"),
]
_LOOK = re.compile(r"如下图|如图所示|见下图|见上图|观察下图|据图回答|根据下图|下图中|图中所示|figure below|diagram below", re.I)


def inspect_visuals(pack, checked, counts, errors, warnings):
    for topic, row in zip(pack.topics, counts):
        refs = list(reviewed_refs(topic))
        seq = sequence_scene(topic)
        assets = len(refs) + sum(bool(r.crop) for r in topic.refs)
        diagrams = int(seq is not None)
        text = [topic.topic, topic.summary or ""]
        for b in topic.blocks:
            assets += b.kind == "figure"
            diagrams += b.kind == "diagram"
            if b.kind == "example":
                assets += len(b.asset_ids)
            for field in ("title", "body", "text", "explanation", "context"):
                text.append(getattr(b, field, None) or "")
        diagrams += sum(bool(c.get("vector_diagram")) + bool(c.get("diagram"))
                        for c in checked.values() if c["slot"] == "example" and c["topic"] == topic.topic)
        row.update(lecture_images=assets, lecture_diagrams=diagrams,
                   auto_visuals=len(refs) + int(seq is not None))
        body = " ".join(text)
        if not assets and re.search(_HINTS[0][0], body, re.I) and diagrams:
            warnings.append(f"{topic.topic} 仅有示意图，形态辨认需核对脱敏原图，不能用步骤图替代")
        if assets + diagrams:
            continue
        if topic.visual_mode == "required":
            errors.append(f"{topic.topic} 约定配图但讲义缺图，请添加 figure 或 diagram；仅引用图片不等于展示")
        if _LOOK.search(body):
            warnings.append(f"{topic.topic} 正文指向图片但本节没有图，请补图或改写指代")
        if topic.visual_mode != "manual":
            for pattern, hint in _HINTS:
                if re.search(pattern, body, re.I):
                    warnings.append(f"{topic.topic} 建议配图：{hint}。缺少可信图源时说明限制")
                    break
            else:
                if any(r.asset_id for r in topic.refs):
                    warnings.append(f"{topic.topic} 已引用图片但未展示。核对后添加 figure 或补充图题和读图说明")


def check_prompt(key, prompt, result, asset_ids, warnings):
    if _LOOK.search(prompt) and not (asset_ids or result.get("diagram") or result.get("vector_diagram")):
        warnings.append(f"{key} 题干指向图片但题目未附图，请检查 asset_ids 或 diagram，避免依赖讲义")
