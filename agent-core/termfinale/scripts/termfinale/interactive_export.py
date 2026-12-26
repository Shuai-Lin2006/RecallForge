"""Offline single-file practice, mock exam and explicit recall ratings."""
from __future__ import annotations

import base64
import hashlib
from .math_format import clean_math_for_plain_display as display_math, render_rich_html, to_typst_math
from .outputs import new_file
from .question_display import formula
import html
import json
from pathlib import Path
from typing import Any

from .assessment import coursepack_digest
from .assets import AssetStore
from .audit import check
from .contracts import ContentInput, ensure_course_pack
from .diagrams import compile_diagram
from .documents import Ledger
from .visuals import reviewed_refs, supplemental_scene
from .profile_model import Request

_SVG_COLORS: dict[str, str] = {
    "ink": "#1F242A",
    "navy": "#183654",
    "crimson": "#9A2323",
    "muted": "#5A626A",
    "hairline": "#D0D6DC",
    "white": "#FFFFFF",
    "ivory": "#FAF8F2",
    "navy_tint": "#EBF2F8",
}


def _svg_col(name: str | None) -> str:
    if not name:
        return "none"
    return _SVG_COLORS.get(str(name), "none")


def _scene_to_svg(scene: dict[str, Any]) -> str:
    """Convert any native TypstVector diagram scene into a crisp standalone inline <svg>."""
    w = float(scene.get("width_mm") or 120.0)
    h = float(scene.get("height_mm") or 60.0)
    pad = 4.0
    scale = 3.6
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-pad:.2f} {-pad:.2f} {w + 2 * pad:.2f} {h + 2 * pad:.2f}" '
        f'style="width:100%;max-width:{int((w + 2 * pad) * scale)}px;height:auto;display:block;margin:8px auto;'
        f'font-family:-apple-system,\'PingFang SC\',\'Noto Sans CJK SC\',\'Microsoft YaHei\',sans-serif">'
    ]
    for p in scene.get("primitives") or []:
        op = p.get("op")
        col = _svg_col(p.get("color"))
        fill = _svg_col(p.get("fill"))
        sw = float(p.get("stroke") or 0.0) * 0.35
        dash = ' stroke-dasharray="2.0,1.4"' if p.get("dashed") else ""
        if op == "line":
            parts.append(
                f'<line x1="{p["x1"]}" y1="{p["y1"]}" x2="{p["x2"]}" y2="{p["y2"]}" '
                f'stroke="{col}" stroke-width="{max(sw, 0.25):.2f}"{dash} />'
            )
        elif op == "polyline":
            pts = " ".join(f"{pt[0]},{pt[1]}" for pt in (p.get("pts") or []))
            parts.append(
                f'<polyline points="{pts}" fill="none" stroke="{col}" '
                f'stroke-width="{max(sw, 0.25):.2f}"{dash} />'
            )
        elif op == "polygon":
            pts = " ".join(f"{pt[0]},{pt[1]}" for pt in (p.get("pts") or []))
            stroke_attr = f' stroke="{col}" stroke-width="{sw:.2f}"' if sw > 0 and col != "none" else ""
            parts.append(f'<polygon points="{pts}" fill="{fill}"{stroke_attr} />')
        elif op == "rect":
            r = float(p.get("radius") or 0.0)
            rx = f' rx="{r:.2f}" ry="{r:.2f}"' if r > 0 else ""
            stroke_attr = f' stroke="{col}" stroke-width="{sw:.2f}"' if sw > 0 and col != "none" else ""
            parts.append(
                f'<rect x="{p["x"]}" y="{p["y"]}" width="{p["w"]}" height="{p["h"]}"{rx} '
                f'fill="{fill}"{stroke_attr} />'
            )
        elif op == "circle":
            stroke_attr = f' stroke="{col}" stroke-width="{sw:.2f}"' if sw > 0 and col != "none" else ""
            parts.append(
                f'<circle cx="{p["x"]}" cy="{p["y"]}" r="{p["r"]}" fill="{fill}"{stroke_attr} />'
            )
        elif op == "label":
            fs = float(p.get("size") or 8.0) * 0.38
            anc = {"left": "start", "right": "end", "center": "middle"}.get(
                str(p.get("anchor") or "center"), "middle"
            )
            wt = ' font-weight="700"' if p.get("bold") else ""
            txt = html.escape(str(p.get("text") or ""))
            parts.append(
                f'<text x="{p["x"]}" y="{p["y"]}" font-size="{fs:.2f}" fill="{col}" '
                f'text-anchor="{anc}" dominant-baseline="central"{wt}>{txt}</text>'
            )
        elif op == "textbox":
            fs = float(p.get("size") or 7.5) * 0.36
            wt = ' font-weight="700"' if p.get("bold") else ""
            lines = str(p.get("text") or "").splitlines() or [""]
            bx, by, bw, bh = float(p["x"]), float(p["y"]), float(p["w"]), float(p["h"])
            align = str(p.get("align") or "center")
            if align.startswith("left"):
                tx, anc = bx + 0.6, "start"
            else:
                tx, anc = bx + bw / 2.0, "middle"
            lh = fs * 1.32
            start_y = by + fs * 0.9 if align.endswith("top") else by + (bh - (len(lines) - 1) * lh) / 2.0
            for idx, ln in enumerate(lines):
                parts.append(
                    f'<text x="{tx:.2f}" y="{start_y + idx * lh:.2f}" font-size="{fs:.2f}" '
                    f'fill="{col}" text-anchor="{anc}" dominant-baseline="central"{wt}>'
                    f"{html.escape(ln)}</text>"
                )
    parts.append("</svg>")
    return "".join(parts)


def _render_diagram_html(diagram: dict[str, Any]) -> str | None:
    """Render a Schemdraw or RDKit verified diagram dict into inline HTML."""
    try:
        if diagram.get("origin") == "rdkit":
            from .chem_rdkit import render_molecule_svg

            svg_bytes = render_molecule_svg(diagram["smiles"])
        else:
            from .circuits import render

            svg_bytes = render(
                diagram["topology"],
                diagram.get("values"),
                diagram.get("netlist"),
            )
        if hashlib.sha256(svg_bytes).hexdigest() != diagram["sha256"]:
            raise ValueError("生成图形与审计不符")
        svg_str = svg_bytes.decode("utf-8")
        # Strip XML declaration so SVG embeds cleanly in HTML5
        if svg_str.lstrip().startswith("<?xml"):
            svg_str = svg_str.split("?>", 1)[-1]
        cap = html.escape(str(diagram.get("caption") or ""))
        return (
            f'<figure class="fig-box"><div class="svg-wrap">{svg_str}</div>'
            + (f"<figcaption>{cap}</figcaption>" if cap else "")
            + "</figure>"
        )
    except Exception as exc:
        raise ValueError("无法复现题图") from exc


def _render_asset_html(asset_id: str, asset_store: AssetStore | None, caption: str = "") -> str | None:
    if asset_store is None:
        return None
    raw = asset_store.get_bytes(asset_id)
    if not raw:
        return None
    return _png_html(raw, caption)


def _png_html(raw, caption):
    b64 = base64.b64encode(raw).decode("ascii")
    cap = html.escape(caption)
    return (
        f'<figure class="fig-box"><img src="data:image/png;base64,{b64}" alt="{cap}" '
        f'style="max-width:100%;height:auto;max-height:540px;object-fit:contain;border-radius:4px" />'
        + (f"<figcaption>{cap}</figcaption>" if cap else "")
        + "</figure>"
    )


def _formula_fallback_asset_id(block, report: dict[str, Any]) -> str | None:
    asset_id = getattr(block, "asset_id", None)
    if asset_id:
        return asset_id
    source_unit = getattr(block, "source_unit", None)
    if not source_unit:
        return None
    for unit in report.get("ledger", {}).get("units", []):
        if unit.get("id") == source_unit:
            return unit.get("asset_id")
    return None


def _safe_json_for_script(obj: Any) -> str:
    """Safely serialize JSON for inline <script> avoiding </script> breakout."""
    raw = json.dumps(obj, ensure_ascii=False)
    return raw.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _checked_media(item, checked, store, digests):
    parts = [formula(item, checked)]
    if checked.get("diagram"):
        parts.append(_render_diagram_html(checked["diagram"]))
    if checked.get("vector_diagram"):
        scene = checked["vector_diagram"]
        parts.append(f'<figure class="fig-box">{_scene_to_svg(scene)}<figcaption>{html.escape(scene["caption"])}</figcaption></figure>')
    for aid in item.asset_ids:
        parts.append(_checked_image(aid, store, digests))
    return "".join(parts)


def _checked_image(aid, store, digests, caption=None):
    rendered = _render_asset_html(aid, store, caption or f"附图 {aid}")
    if not rendered or hashlib.sha256(store.get_bytes(aid)).hexdigest() != digests.get(aid):
        raise ValueError(f"无法复现题图 {aid}")
    return rendered


def _lecture_html(pack, report, store, crop_reader=None):
    """Static reading view with clean rich HTML math, structured cards, and chapter TOC."""
    esc = html.escape
    digests = {a["id"]: a["sha256"] for a in report["ledger"]["assets"]}
    sources = {u["id"]: u for u in report["ledger"]["units"]}
    out = []

    def paragraph(value, label="", cls=""):
        if value:
            c = f' class="{cls}"' if cls else ""
            lbl = f'<span class="tag-lbl">{esc(label)}</span>' if label else ""
            out.append(f"<p{c}>{lbl}{render_rich_html(value)}</p>")

    if len(pack.topics) > 1:
        toc_links = "".join(
            f'<a class="toc-chip" href="#topic-{ti}">{ti + 1}. {esc(t.topic)}</a>'
            for ti, t in enumerate(pack.topics)
        )
        out.append(f'<nav class="toc-bar" aria-label="讲义目录"><span class="toc-title">本课目录</span>{toc_links}</nav>')

    for ti, topic in enumerate(pack.topics):
        chap = f'<span class="chap-eyebrow">{esc(topic.chapter)}</span>' if getattr(topic, "chapter", None) else ""
        out.append(f'<article class="card lecture-topic" id="topic-{ti}">{chap}<h2>{ti + 1}. {esc(topic.topic)}</h2>')
        paragraph(topic.summary, cls="topic-lead")
        if topic.scaffold:
            out.append(f'<details class="callout-details"><summary>先修补充（基础回顾）</summary><div class="detail-body"><p>{render_rich_html(topic.scaffold)}</p></div></details>')
        for ri, ref in enumerate(topic.refs):
            if ref.crop:
                if crop_reader is None:
                    raise ValueError("原页裁图需要 PDF 原件，请用 tf web 或提供 crop_reader")
                raw = crop_reader(ti, ri, sources[ref.unit], ref.crop)
                out.append(_png_html(raw, ref.caption or f"{topic.topic}原文摘录（{sources[ref.unit]['location']}）"))
                paragraph(ref.visual_note)
        for ref in reviewed_refs(topic):
            out.append(_checked_image(ref.asset_id, store, digests, ref.caption))
            paragraph(ref.visual_note)
        automatic = report.get("lecture_circuits", {}).get(f"{ti}:auto")
        if automatic:
            out.append(_render_diagram_html(automatic))
            paragraph(automatic["note"])
        elif seq := supplemental_scene(topic):
            out.append(f'<figure class="fig-box">{_scene_to_svg(seq)}<figcaption>{esc(seq["caption"])}</figcaption></figure>')
        anchors = {a.block: a for a in topic.anchors}
        examples = 0
        for idx, b in enumerate(topic.blocks):
            anchor_html = ""
            if idx in anchors:
                a = anchors[idx]
                label = {"paraphrase": "原文改述", "derivation": "推导", "original": "自拟"}[a.basis]
                anchor_html = f'<div class="anchor-chip">{label} · 来源 {", ".join(str(i+1) for i in a.refs)}</div>'
            if b.kind == "paragraph":
                if anchor_html:
                    out.append(anchor_html)
                paragraph(b.text)
            elif b.kind == "concept":
                out.append(f'<div class="blk blk-concept">{anchor_html}')
                if getattr(b, "title", None):
                    out.append(f"<h3>{esc(b.title)}</h3>")
                paragraph(b.body)
                out.append("</div>")
            elif b.kind == "formula":
                out.append(f'<div class="blk blk-formula">{anchor_html}')
                if getattr(b, "title", None):
                    out.append(f"<h3>{esc(b.title)}</h3>")
                fallback_id = _formula_fallback_asset_id(b, report)
                if fallback_id and to_typst_math(b.expression, allow_atom=True, display_style=True) is None:
                    out.append(_checked_image(fallback_id, store, digests, b.title or "原式"))
                else:
                    out.append(f'<div class="formula-scroll">{render_rich_html(b.expression, formula=True)}</div>')
                paragraph(b.explanation)
                out.append("</div>")
            elif b.kind in ("table", "comparison"):
                if anchor_html:
                    out.append(anchor_html)
                if getattr(b, "title", None):
                    out.append(f"<h3>{esc(b.title)}</h3>")
                out.append('<div class="scroll"><table>')
                if b.kind == "table" and getattr(b, "caption", None):
                    out.append(f"<caption>{esc(b.caption)}</caption>")
                out.append("<thead><tr>" + "".join(f"<th>{render_rich_html(h)}</th>" for h in b.headers) + "</tr></thead><tbody>")
                for row in b.rows:
                    out.append("<tr>" + "".join(f"<td>{render_rich_html(c)}</td>" for c in row) + "</tr>")
                out.append("</tbody></table></div>")
                if b.kind == "table" and b.plot:
                    from .engineering import table_scene
                    scene = table_scene(b)
                    out.append(f'<figure class="fig-box">{_scene_to_svg(scene)}<figcaption>{esc(scene["caption"])}</figcaption></figure>')
            elif b.kind == "figure":
                if anchor_html:
                    out.append(anchor_html)
                out.append(_checked_image(b.asset_id, store, digests, b.caption))
                paragraph(b.note)
            elif b.kind in ("circuit", "analog"):
                if anchor_html:
                    out.append(anchor_html)
                diagram = report["lecture_circuits"][f"{ti}:{idx}"]
                out.append(_render_diagram_html(diagram))
                paragraph(diagram["note"])
            elif b.kind == "diagram":
                if anchor_html:
                    out.append(anchor_html)
                scene = compile_diagram(b.spec.model_dump())
                out.append(f'<figure class="fig-box">{_scene_to_svg(scene)}<figcaption>{render_rich_html(scene["caption"])}</figcaption></figure>')
                paragraph(b.note)
            elif b.kind == "code":
                if anchor_html:
                    out.append(anchor_html)
                if getattr(b, "title", None):
                    out.append(f"<h3>{esc(b.title)}</h3>")
                out.append(f"<pre><code>{esc(b.source)}</code></pre>")
                paragraph(b.explanation)
            elif b.kind == "experiment":
                out.append(f'<div class="blk blk-case">{anchor_html}')
                if getattr(b, "title", None):
                    out.append(f"<h3>{esc(b.title)}</h3>")
                paragraph(b.objective, "目标")
                paragraph(b.setup, "准备")
                for step in b.procedure:
                    paragraph(step)
                paragraph(b.observation, "观察")
                paragraph(b.conclusion, "结论")
                out.append("</div>")
            elif b.kind == "case_study":
                out.append(f'<div class="blk blk-case">{anchor_html}')
                if getattr(b, "title", None):
                    out.append(f"<h3>{esc(b.title)}</h3>")
                paragraph(b.context, "背景")
                paragraph(b.analysis, "剖析")
                paragraph(b.takeaway, "结论")
                out.append("</div>")
            elif b.kind == "pattern":
                out.append(f'<div class="blk blk-pattern">{anchor_html}')
                if getattr(b, "title", None):
                    out.append(f"<h3>{esc(b.title)}</h3>")
                paragraph(b.cue, "识别信号")
                out.append("<ol class='step-list'>" + "".join(f"<li>{render_rich_html(step)}</li>" for step in b.steps) + "</ol>")
                paragraph(b.guard, "适用条件")
                out.append("</div>")
            elif b.kind == "error_clinic":
                out.append(f'<div class="blk blk-clinic">{anchor_html}')
                if getattr(b, "title", None):
                    out.append(f"<h3>{esc(b.title)}</h3>")
                paragraph(b.wrong, "常见错解")
                paragraph(b.why, "失分原因")
                paragraph(b.right, "正确做法")
                out.append("</div>")
            elif b.kind == "example":
                examples += 1
                key = f"{ti}-example" + (f"-{examples}" if examples > 1 else "")
                checked = report["checked"][key]
                out.append(f'<div class="blk blk-example">{anchor_html}')
                if getattr(b, "title", None):
                    out.append(f"<h3>例 {examples} · {esc(b.title)}</h3>")
                paragraph(checked.get("bound_prompt") or b.prompt, "" if getattr(b, "title", None) else f"例 {examples}")
                out.append(_checked_media(b, checked, store, digests))
                out.append('<details class="solution-details"><summary>查看解法与答案</summary><div class="detail-body">')
                out.append("<ol class='step-list'>" + "".join(f"<li>{render_rich_html(step)}</li>" for step in b.steps) + "</ol>")
                paragraph(b.answer, "参考答案", cls="ans-highlight")
                if getattr(b, "rubric_note", None):
                    paragraph(b.rubric_note, "补充说明")
                if getattr(b, "trap", None):
                    paragraph(b.trap, "易错提醒")
                out.append("</div></details></div>")
            else:
                raise ValueError(f"未支持的教学块 {b.kind}")
        if topic.key_points or topic.pitfalls or topic.notes:
            out.append('<div class="blk blk-summary">')
            for label, values in (("核心要点", topic.key_points), ("高频易错", topic.pitfalls), ("补充说明", topic.notes)):
                for value in values:
                    paragraph(value, label)
            out.append("</div>")
        if topic.extension:
            out.append(f'<details class="callout-details"><summary>进阶拓展</summary><div class="detail-body"><p>{render_rich_html(topic.extension)}</p></div></details>')
        if topic.refs:
            src_items = "".join(
                f'<li><strong>来源 {i}</strong>：{esc(sources[ref.unit]["file"])} · {esc(sources[ref.unit]["location"])}（<code>{esc(ref.unit)}</code>）</li>'
                for i, ref in enumerate(topic.refs, 1)
            )
            out.append(f'<details class="source-details"><summary>查看本节原文出处（{len(topic.refs)} 条）</summary><ul class="source-list">{src_items}</ul></details>')
        out.append("</article>")
    if pack.references or pack.attribution:
        out.append('<footer class="lecture-footer">')
        for ref in pack.references:
            paragraph(ref)
        paragraph(pack.attribution)
        out.append("</footer>")
    return "".join(out)


def _build_payload(
    pack,
    report: dict[str, Any],
    asset_store: AssetStore | None = None,
) -> dict[str, Any]:
    cards: list[dict[str, Any]] = []
    digests = {a["id"]:a["sha256"] for a in report["ledger"]["assets"]}
    for ti, tm in enumerate(pack.topics):
        for bi, blk in enumerate(tm.blocks):
            if blk.kind == "concept":
                cards.append(
                    {
                        "id": f"concept-{len(cards)+1}",
                        "topic": tm.topic,
                        "tag": "核心概念",
                        "front": f"{blk.title}（{tm.topic}）",
                        "back": blk.body,
                        "media_html": "",
                    }
                )
            elif blk.kind == "pattern":
                cards.append(
                    {
                        "id": f"pattern-{len(cards)+1}",
                        "topic": tm.topic,
                        "tag": "题型破题",
                        "front": f"看到什么特征用「{blk.title}」？核心步骤是什么？",
                        "back": f"识别特征：{blk.cue}\n步骤：{' → '.join(blk.steps)}"
                        + (f"\n边界：{blk.guard}" if blk.guard else ""),
                        "media_html": "",
                    }
                )
            elif blk.kind == "error_clinic":
                cards.append(
                    {
                        "id": f"clinic-{len(cards)+1}",
                        "topic": tm.topic,
                        "tag": "易错诊所",
                        "front": f"【纠错】{blk.title}：常见错解「{blk.wrong}」错在哪里？",
                        "back": f"失分根因：{blk.why}\n规范正解：{blk.right}",
                        "media_html": "",
                    }
                )
            elif blk.kind == "case_study":
                cards.append(
                    {
                        "id": f"case-{len(cards)+1}",
                        "topic": tm.topic,
                        "tag": "案例剖析",
                        "front": f"【案例】{blk.title}\n{blk.context}",
                        "back": f"要点剖析：{blk.analysis}\n考场结论：{blk.takeaway}",
                        "media_html": "",
                    }
                )
            elif blk.kind == "comparison":
                rows_txt = "\n".join(" | ".join(r) for r in blk.rows)
                cards.append(
                    {
                        "id": f"cmp-{len(cards)+1}",
                        "topic": tm.topic,
                        "tag": "对照辨析",
                        "front": f"对照记忆：{blk.title}（{' vs '.join(blk.headers)}）",
                        "back": rows_txt,
                        "media_html": "",
                    }
                )
            elif blk.kind in ("circuit", "analog"):
                diagram = report["lecture_circuits"][f"{ti}:{bi}"]
                cards.append(dict(id=f"diag-{len(cards)+1}", topic=tm.topic, tag="电路读图",
                                  front=f"【读图回忆】{diagram['caption']}（{tm.topic}）",
                                  back=diagram["note"], media_html=_render_diagram_html(diagram)))
            elif blk.kind == "diagram":
                scene = compile_diagram(blk.spec.model_dump())
                svg_html = (
                    f'<figure class="fig-box">{_scene_to_svg(scene)}'
                    f'<figcaption>{html.escape(scene["caption"])}</figcaption></figure>'
                )
                cards.append(
                    {
                        "id": f"diag-{len(cards)+1}",
                        "topic": tm.topic,
                        "tag": "图解速记",
                        "front": f"【读图回忆】{scene['caption']}（{tm.topic}）",
                        "back": blk.note or f"结合图示复述「{tm.topic}」的核心机制、关键交点或构成要件。",
                        "media_html": svg_html,
                    }
                )

    questions: list[dict[str, Any]] = []
    for slot, q_list in (("drill", pack.drills), ("exam", pack.exam)):
        for i, q in enumerate(q_list):
            key = q.id or f"{i}-{slot}"
            chk = report.get("checked", {}).get(key, {})
            verif = q.verification.model_dump() if q.verification else {}
            rendered_prompt = chk.get("bound_prompt") or q.prompt
            media_html = _checked_media(q, chk, asset_store, digests)

            questions.append(
                {
                    "id": key,
                    "number": i+1,
                    "slot": slot,
                    "topic": q.topic,
                    "section": q.section,
                    "points": q.points,
                    "level": q.level,
                    "prompt": rendered_prompt,
                    "options": list(q.options),
                    "answer": q.answer,
                    "expected": chk.get("expected") or q.answer,
                    "objective_kind": chk.get("objective_kind"),
                    "steps": list(q.steps),
                    "rubric_note": q.rubric_note,
                    "rel_tol": chk.get("rel_tol", 0),
                    "status": chk.get("status", "manual"),
                    "verifier": verif.get("verifier", "manual_rubric"),
                    "required_points": list(verif.get("required_points") or []),
                    "media_html": media_html,
                }
            )
            cards.append(
                {
                    "id": f"q-{key}",
                    "topic": q.topic,
                    "slot": slot,
                    "tag": "模拟题" if slot == "exam" else "变式训练",
                    "front": rendered_prompt + "".join(f"\n{chr(65 + n)}. {o}" for n, o in enumerate(q.options)),
                    "back": f"参考答案：{q.answer}\n解析：" + "\n".join(q.steps),
                    "media_html": media_html,
                }
            )

    order = {key: i for i, key in enumerate(report["practice_order"])}
    questions.sort(key=lambda q: (q["slot"] == "exam", order.get(q["id"], len(order))))
    for n, q in enumerate(questions, 1):
        if q["slot"] == "drill":
            q["number"] = n
    for card in cards:
        # Position and short question IDs can be reused across packs.
        content = [card[k] for k in ("topic", "front", "back", "media_html")]
        card["id"] = "card-" + hashlib.sha256(json.dumps(content).encode()).hexdigest()[:24]
    return {
        "course": pack.course,
        "title": pack.title,
        "subtitle": pack.subtitle or "",
        "duration": pack.duration,
        "attribution": pack.attribution,
        "points": sum(q.points for q in pack.exam),
        "questions": questions,
        "cards": cards,
    }


_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{page_title}</title>
<style>
:root {{
  --navy: #183654; --crimson: #9A2323; --ink: #1F242A; --muted: #5A626A;
  --ivory: #FAF9F6; --paper: #FFFFFF; --line: #D8DDE3; --tint: #EFF4F9;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0; max-width: 100%; overflow-wrap: anywhere;
  font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif;
  background: var(--ivory); color: var(--ink); line-height: 1.65;
}}
header {{
  background: var(--navy); color: #fff; padding: 18px 24px;
  border-bottom: 3px solid var(--crimson);
}}
header .eyebrow {{ font-size: 12px; opacity: 0.8; letter-spacing: 0.06em; }}
header h1 {{ margin: 4px 0 2px; font-size: 22px; font-weight: 700; }}
header .meta {{ font-size: 13px; opacity: 0.9; display: flex; gap: 16px; flex-wrap: wrap; align-items: center; }}
.tabs {{
  display: flex; gap: 6px; padding: 10px 18px; background: var(--paper);
  border-bottom: 1px solid var(--line); position: sticky; top: 0; z-index: 10;
  flex-wrap: wrap; align-items: center;
}}
.tab-btn {{
  border: 1px solid var(--line); background: var(--ivory); color: var(--ink);
  padding: 7px 13px; border-radius: 7px; cursor: pointer; font-weight: 600; font-size: 13.5px;
  display: inline-flex; align-items: center; gap: 6px; transition: background 0.15s, border-color 0.15s;
}}
.tab-btn:hover:not(:disabled):not(.active) {{ border-color: var(--navy); background: var(--tint); }}
.tab-btn.active {{ background: var(--navy); color: #fff; border-color: var(--navy); }}
.tab-btn .cnt {{
  font-size: 11px; padding: 1px 6px; border-radius: 99px;
  background: rgba(24,54,84,0.1); color: var(--navy); font-weight: 700;
}}
.tab-btn.active .cnt {{ background: rgba(255,255,255,0.22); color: #fff; }}
main {{ max-width: 960px; margin: 18px auto; padding: 0 18px 56px; }}
.panel {{ display: none; }}
.panel.active {{ display: block; }}
.guide-box {{
  background: #F4F8FC; border: 1px solid #C8D8EA; border-radius: 10px;
  padding: 14px 18px; margin-bottom: 18px;
}}
.guide-head {{
  display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap;
}}
.guide-head strong {{ font-size: 15px; color: var(--navy); }}
.guide-steps {{
  display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; margin-top: 12px;
}}
.g-step {{
  background: #fff; border: 1px solid #D8E3EE; border-radius: 8px; padding: 10px 12px;
  font-size: 13px; line-height: 1.5; cursor: pointer; text-align: left; color: var(--ink);
}}
.g-step:hover {{ border-color: var(--navy); box-shadow: 0 1px 4px rgba(24,54,84,0.08); }}
.g-step b {{ display: block; color: var(--navy); margin-bottom: 3px; font-size: 13.5px; }}
.toc-bar {{
  display: flex; flex-wrap: wrap; gap: 8px; align-items: center;
  background: var(--paper); border: 1px solid var(--line); border-radius: 8px;
  padding: 10px 14px; margin-bottom: 16px;
}}
.toc-title {{ font-size: 12.5px; font-weight: 700; color: var(--muted); margin-right: 4px; }}
.toc-chip {{
  font-size: 13px; color: var(--navy); background: var(--tint); text-decoration: none;
  padding: 4px 10px; border-radius: 99px; font-weight: 600;
}}
.toc-chip:hover {{ background: var(--navy); color: #fff; }}
#tab-lecture {{ overflow-wrap: anywhere; line-height: 1.85; }}
#tab-lecture p {{ margin: 8px 0; white-space: pre-wrap; }}
.chap-eyebrow {{ display: inline-block; font-size: 12px; font-weight: 700; color: var(--crimson); letter-spacing: 0.04em; margin-bottom: 2px; }}
.lecture-topic h2 {{ margin: 2px 0 10px; font-size: 20px; color: var(--navy); border-bottom: 2px solid var(--tint); padding-bottom: 6px; }}
.lecture-topic h3 {{ margin: 0 0 8px; font-size: 15.5px; color: var(--navy); }}
.topic-lead {{ font-size: 15px; color: #2D3748; }}
.anchor-chip {{ font-size: 11.5px; color: var(--muted); margin-bottom: 4px; }}
.tag-lbl {{
  display: inline-block; font-size: 12px; font-weight: 700; color: var(--navy);
  background: var(--tint); padding: 1px 7px; border-radius: 4px; margin-right: 7px;
}}
.blk {{ border-radius: 8px; padding: 12px 16px; margin: 12px 0; border-left: 4px solid var(--navy); background: #FAFBFD; }}
.blk-concept {{ border-left-color: var(--navy); background: #F4F7FB; }}
.blk-formula {{ border-left-color: #2B4C7E; background: #F7F9FC; }}
.blk-pattern {{ border-left-color: #166534; background: #F3FAF5; }}
.blk-clinic {{ border-left-color: #B45309; background: #FFFBF2; }}
.blk-case {{ border-left-color: #475569; background: #F8FAFC; }}
.blk-example {{ border-left-color: var(--crimson); background: #FFFCFA; border: 1px solid #F0DFDB; border-left-width: 4px; }}
.blk-summary {{ border-left-color: #4A5568; background: #F7F7F5; }}
.step-list {{ margin: 6px 0 8px 20px; padding: 0; }}
.step-list li {{ margin: 5px 0; }}
.ans-highlight {{ background: #ECFDF5; border: 1px solid #A7F3D0; border-radius: 6px; padding: 8px 12px; font-weight: 600; }}
.formula-scroll {{ overflow-x: auto; padding: 8px 4px; text-align: center; }}
.math-inline {{
  font-family: "Cambria Math", "STIX Two Math", "Latin Modern Math", "Times New Roman", Georgia, serif;
  font-size: 1.04em; padding: 0 2px;
}}
.math-display {{
  display: inline-block; padding: 6px 12px; margin: 4px 0;
  font-family: "Cambria Math", "STIX Two Math", "Latin Modern Math", "Times New Roman", Georgia, serif;
  font-size: 1.15em; line-height: 1.6;
}}
.m-frac {{ display: inline-flex; flex-direction: column; align-items: center; vertical-align: middle; margin: 0 2px; line-height: 1.15; }}
.m-num {{ padding: 0 4px 2px; border-bottom: 1.2px solid currentColor; text-align: center; }}
.m-den {{ padding: 2px 4px 0; text-align: center; }}
.m-nobar .m-num {{ border-bottom: none; }}
.m-rad {{ border-top: 1.2px solid currentColor; padding: 0 3px; }}
.m-bar {{ border-top: 1.2px solid currentColor; padding-top: 1px; }}
.m-ul {{ border-bottom: 1.2px solid currentColor; }}
.m-op, .m-rm {{ font-style: normal; font-family: inherit; }}
.m-cases {{ display: inline-flex; align-items: center; vertical-align: middle; }}
.m-brace {{ font-size: 2.1em; line-height: 1; margin-right: 4px; font-weight: 300; }}
.m-case-rows {{ display: inline-flex; flex-direction: column; text-align: left; gap: 3px; }}
.m-matrix {{ display: inline-flex; align-items: center; vertical-align: middle; gap: 3px; }}
.m-matrix-delim {{ font-size: 2.1em; line-height: 1; font-weight: 300; }}
.m-matrix-row {{ display: flex; gap: 10px; justify-content: center; }}
.m-matrix-cell {{ text-align: center; }}
.inline-code {{ background: #EEF2F6; padding: 1px 5px; border-radius: 4px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.9em; }}
#tab-lecture summary {{ cursor: pointer; color: var(--navy); font-weight: 700; }}
.solution-details, .callout-details, .source-details {{
  padding: 10px 14px; background: var(--tint); border-radius: 6px; margin: 10px 0;
}}
.source-details {{ background: #F6F7F9; font-size: 13px; color: var(--muted); }}
.source-list {{ margin: 8px 0 0 18px; padding: 0; }}
.detail-body {{ margin-top: 8px; }}
#tab-lecture .scroll, #tab-lecture pre {{ overflow-x: auto; -webkit-overflow-scrolling: touch; }}
#tab-lecture pre {{ background: #F4F6F8; padding: 12px; border-radius: 6px; border: 1px solid var(--line); }}
#tab-lecture table {{ border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 14px; }}
#tab-lecture caption {{ font-weight: 700; text-align: left; margin-bottom: 6px; color: var(--navy); }}
#tab-lecture th {{ background: var(--tint); color: var(--navy); font-weight: 700; text-align: left; }}
#tab-lecture th, #tab-lecture td {{ border: 1px solid var(--line); padding: 8px 10px; vertical-align: top; }}
.step-next-bar {{
  display: flex; justify-content: flex-end; align-items: center; gap: 10px; margin-top: 20px; padding-top: 14px;
  border-top: 1px dashed var(--line); flex-wrap: wrap;
}}
.exam-cover {{
  background: var(--paper); border: 1px solid var(--line); border-radius: 10px;
  padding: 24px; text-align: center; margin-top: 12px;
}}
.exam-cover h3 {{ margin: 0 0 8px; color: var(--navy); font-size: 18px; }}
.exam-cover p {{ color: var(--muted); margin: 6px auto 16px; max-width: 560px; font-size: 14px; }}
.card {{
  background: var(--paper); border: 1px solid var(--line); border-radius: 8px;
  padding: 18px 20px; margin-bottom: 16px; box-shadow: 0 1px 2px rgba(0,0,0,0.03);
}}
.q-head {{ display: flex; justify-content: space-between; gap: 12px; align-items: baseline; margin-bottom: 8px; flex-wrap: wrap; }}
.badge {{
  display: inline-block; font-size: 11.5px; padding: 2px 9px; border-radius: 99px;
  background: var(--tint); color: var(--navy); font-weight: 600;
}}
.badge.crimson {{ background: #FBEAEA; color: var(--crimson); }}
.prompt {{ font-size: 15px; margin: 6px 0 12px; white-space: pre-wrap; line-height: 1.75; }}
.fig-box {{
  margin: 10px 0 14px; padding: 12px; background: #fff;
  border: 1px solid var(--line); border-radius: 6px; text-align: center; overflow-x: auto;
}}
#figure-view {{ width:min(96vw,1200px); max-height:94vh; border:0; border-radius:12px; padding:12px; color:var(--ink); }}
#figure-view::backdrop {{ background:rgba(12,27,44,.72); }}
#figure-view .tools {{ display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-bottom:10px; }}
#figure-view .scroll {{ max-height:72vh; overflow:auto; }}
#figure-view .fig-box {{ margin:0; padding:0; border:0; }}
#figure-view svg, #figure-view img {{ display:block; width:100% !important; max-width:none !important; height:auto !important; max-height:none !important; }}
.fig-box img,.fig-box svg {{ cursor:zoom-in; }}
.fig-box figcaption {{ font-size: 12.5px; color: var(--muted); margin-top: 8px; }}
.svg-wrap svg {{ max-width: 100%; height: auto; max-height: 540px; }}
.opt-list {{ display: grid; gap: 6px; margin-bottom: 10px; }}
.opt-list label {{
  display: flex; gap: 8px; align-items: flex-start; padding: 9px 12px; border: 1px solid var(--line);
  border-radius: 6px; cursor: pointer; background: var(--ivory); line-height: 1.6;
}}
.opt-list label:hover {{ border-color: var(--navy); background: var(--tint); }}
input[type="text"], textarea {{
  width: 100%; padding: 9px 12px; border: 1px solid var(--line); border-radius: 6px;
  font-size: 14px; font-family: inherit;
}}
.btn {{
  background: var(--navy); color: #fff; border: none; padding: 8px 15px;
  border-radius: 6px; cursor: pointer; font-size: 13.5px; font-weight: 600;
}}
.btn:hover {{ opacity: 0.92; }}
.btn.secondary {{ background: var(--ivory); color: var(--navy); border: 1px solid var(--navy); }}
.btn-row {{ display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; align-items: center; }}
.rubric {{
  margin-top: 12px; padding: 14px 16px; background: var(--tint);
  border-left: 4px solid var(--navy); border-radius: 6px; font-size: 14px; display: none; line-height: 1.75;
}}
.rubric.show {{ display: block; }}
.rubric .rub-line {{ margin: 5px 0; }}
.rubric .rub-ans {{ font-weight: 700; color: var(--navy); margin-bottom: 8px; }}
.rubric .rub-src {{ font-size: 12.5px; color: var(--muted); margin-top: 8px; }}
.result-ok {{ color: #166534; font-weight: 700; }}
.result-err {{ color: var(--crimson); font-weight: 700; }}
.flashcard {{
  min-height: 220px; display: flex; flex-direction: column; justify-content: center;
  text-align: center; cursor: pointer; padding: 28px; border: 2px solid var(--navy);
  background: var(--paper); border-radius: 10px; width: 100%;
}}
.flashcard .front {{ font-size: 17px; font-weight: 700; color: var(--navy); white-space: pre-wrap; line-height: 1.7; }}
.flashcard .back {{
  margin-top: 16px; padding-top: 16px; border-top: 1px dashed var(--line);
  font-size: 15px; color: var(--ink); white-space: pre-wrap; display: none; text-align: left; line-height: 1.75;
}}
.flashcard.flipped .back {{ display: block; }}
.fsrs-bar {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-top: 14px; }}
.fsrs-bar button {{ padding: 10px 6px; border-radius: 6px; border: 1px solid var(--line); font-weight: 700; cursor: pointer; }}
.r-again {{ background: #FDE8E8; color: var(--crimson); }}
.r-hard {{ background: #FEF3C7; color: #92400E; }}
.r-good {{ background: #DCFCE7; color: #166534; }}
.r-easy {{ background: #DBEAFE; color: #1E40AF; }}
.timer {{ font-variant-numeric: tabular-nums; font-weight: 700; background: rgba(255,255,255,0.18); padding: 3px 10px; border-radius: 4px; }}
[hidden] {{ display: none !important; }}
.card, .flashcard {{ overflow-wrap: anywhere; }}
math {{ overflow-x: auto; padding: 8px 0; font-size: 1.18em; }}
#exam-bar {{
  display: flex; flex-wrap: wrap; align-items: center; gap: 10px; justify-content: space-between;
  background: var(--navy); color: white; padding: 12px 16px; border-radius: 8px; margin-bottom: 14px;
}}
#storage {{ font-size: 12.5px; opacity: 0.92; }}
@media(max-width:720px) {{
  .guide-steps {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .tabs {{ position: static; }}
  .fsrs-bar {{ grid-template-columns: repeat(2, 1fr); }}
}}
@media(max-width:480px) {{
  .guide-steps {{ grid-template-columns: 1fr; }}
  main {{ padding: 0 10px 40px; margin-top: 10px; }}
  header, .card, .guide-box, .flashcard, .blk, .rubric {{ padding: 12px; }}
  .tabs {{ padding: 8px; gap: 4px; }}
  .tab-btn {{ padding: 8px; flex: 1 1 auto; justify-content: center; }}
  .fig-box {{ padding: 4px; }}
  textarea, select {{ font-size: 16px; }}
  .math-display {{ padding-inline: 3px; }}
  header .meta {{ gap: 7px; }}
}}
.lecture-topic {{ scroll-margin-top: 90px; }}
.opt-list, .opt-list label, .opt-list span, .flashcard > *, .btn-row > *, header .meta > * {{
  min-width: 0; max-width: 100%;
}}
.math-inline, .math-display {{ display: inline-block; vertical-align: middle; max-width: 100%; overflow-x: auto; white-space: nowrap; }}
.math-display, math, .formula-scroll, .scroll, pre {{ max-width: 100%; overflow-x: auto; }}
.math-inline, .math-display {{ padding-block: .25em; }}
.m-num, .m-den, .m-matrix-row {{ min-width: max-content; }}
#tab-lecture table :is(td, th) {{ min-width: 6em; }}
#tab-lecture p, .rub-line, .rub-ans {{ white-space: pre-wrap; }}
#tab-lecture img, .fig-box svg {{ max-width: 100%; height: auto; }}
/* The lecture must remain readable in file previews and if JS cannot start. */
#workbench[hidden] {{ display: block !important; }}
#workbench[hidden] header, #workbench[hidden] nav.tabs, #workbench[hidden] #guide-banner,
#workbench[hidden] .step-next-bar, #workbench[hidden] .panel {{ display: none; }}
#workbench[hidden] #tab-lecture {{ display: block; }}
#busy:not([hidden]) + #workbench[hidden] {{ display: none !important; }}
#workbench:not([hidden]) .static-heading {{ display: none; }}
</style>
</head>
<body>
<dialog id="figure-view" aria-label="放大查看图片">
  <div class="tools"><button class="btn secondary" id="figure-close" type="button">关闭</button>
    <button class="btn secondary" id="figure-minus" type="button">缩小</button>
    <output id="figure-scale">100%</output>
    <button class="btn secondary" id="figure-plus" type="button">放大</button></div>
  <div class="scroll" id="figure-scroll"></div>
</dialog>
<noscript><p style="padding:20px;background:#FFF4E5;color:#7C2D12">请开启浏览器的 JavaScript 以使用互动刷题、模考计时与闪卡功能；下方讲义仍可静态阅读。</p></noscript>
<p id="busy" role="status" hidden style="padding:18px 24px;background:#FEF3C7;color:#78350F;margin:0">另一页正在使用这份复习材料。关闭那一页后，这里会自动载入最新进度。</p>
<div id="workbench" hidden>
<header>
  <div class="eyebrow" id="hdr-course"></div>
  <h1 id="hdr-title"></h1>
  <div class="meta"><span id="hdr-sub"></span><span id="storage" role="status"></span>
  <button class="btn secondary" id="reset">清除本机进度</button></div>
</header>
<nav class="tabs" aria-label="复习模块切换">
  <button class="tab-btn" data-tab="lecture">① 课程讲义 <span class="cnt" id="cnt-lecture"></span></button>
  <button class="tab-btn" data-tab="drill">② 专项练习 <span class="cnt" id="cnt-drill"></span></button>
  <button class="tab-btn" data-tab="exam">③ 限时模考 <span class="cnt" id="cnt-exam"></span></button>
  <button class="tab-btn" data-tab="cards">④ 回忆卡片 <span class="cnt" id="cnt-cards"></span></button>
  <button class="tab-btn" data-tab="errors">⑤ 错题与导出 <span class="cnt" id="cnt-errors"></span></button>
</nav>
<main>
  <section class="guide-box" id="guide-banner">
    <div class="guide-head">
      <strong>复习指引</strong>
      <button class="btn secondary" id="toggle-guide" type="button" style="padding:4px 10px;font-size:12px">收起指引</button>
    </div>
    <div class="guide-steps" id="guide-steps">
      <button type="button" class="g-step" data-jump="lecture"><b>① 先读课程讲义</b>按目录看概念、公式、例题和易错诊所，点例题可自测解法。</button>
      <button type="button" class="g-step" data-jump="drill"><b>② 做专项练习</b>逐题输入或勾选答案，点击「核对答案」即时看解析并标错因。</button>
      <button type="button" class="g-step" data-jump="exam"><b>③ 限时全真模考</b>点「开始模考」按考场计时作答，交卷后解锁全套评分细则。</button>
      <button type="button" class="g-step" data-jump="errors"><b>④ 导出学习记录</b>完成练习或卡片自评后，导出记录安排下一轮复习。</button>
    </div>
  </section>
  <section id="tab-lecture" class="panel"><h1 class="static-heading">{page_title}</h1>{lecture}<div class="step-next-bar"><button class="btn" type="button" data-jump="drill">讲义看完了？下一步：去专项练习 →</button></div></section>
  <section id="tab-drill" class="panel"></section>
  <section id="tab-exam" class="panel">
    <ol id="instructions" hidden></ol>
    <div id="exam-bar"><div><span id="summary"></span>　<span class="timer" id="timer-box"></span></div>
    <div><button class="btn secondary" id="start">开始模考</button>
    <button class="btn secondary" id="finish">交卷并核对</button></div></div>
    <div id="paper"></div>
  </section>
  <section id="tab-cards" class="panel"></section>
  <section id="tab-errors" class="panel"></section>
</main>
</div>
<script>
const DATA = {payload_json};
const storageKey = "termfinale-v1-{fingerprint}";
{client}
</script>
</body>
</html>
"""


def export_interactive_html(
    req: Request,
    content: ContentInput,
    ledger: Ledger,
    out_path: Path,
    *,
    asset_store: AssetStore | None = None,
    report: dict[str, Any] | None = None,
    crop_reader=None,
) -> dict[str, Any]:
    """Validate CoursePack and emit a self-contained single-file offline HTML workbench."""
    pack = ensure_course_pack(content)
    rep = report if report is not None else check(req, pack, ledger)
    if not rep["ok"]:
        return {
            "ok": False,
            "errors": rep["errors"],
            "warnings": rep.get("warnings", []),
        }
    payload = _build_payload(pack, rep, asset_store=asset_store)
    # Derived grading hints must not invalidate existing offline answer history.
    # Only the v1 storage identifier needs the old rounded display values.
    legacy = []
    for question in payload["questions"]:
        checked = rep["checked"][question["id"]]
        expected = question["expected"]
        if checked.get("verifier") == "numeric_unit" and checked.get("expected"):
            number, sep, unit = expected.partition(" ")
            try:
                expected = f"{float(number):g}" + sep + unit
            except ValueError:
                pass  # Verified original answer used for an exceptional unit round trip.
        elif "expected_float" in checked:
            expected = f"{checked['expected_float']:.15g}"
        elif "expected_val" in checked and checked.get("verifier") in ("scipy_stats", "finance_accounting"):
            expected = f"{checked['expected_val']:.6g}"
        elif checked.get("chem_op") == "molar_mass":
            expected = f"{checked['expected_val']:.4g} g/mol"
        elif checked.get("verifier") == "organic_chem":
            meta = checked.get("spec_meta", {})
            if meta.get("chem_op") == "isomer" and "formula" in meta:
                expected = f"isomer_of:{meta['smiles']}:{meta['formula']}"
            elif meta.get("chem_op") == "mol_weight":
                expected = f"{float(expected):.2f}"
        legacy.append(dict(question, expected=expected))
    identity = dict(payload, questions=legacy)
    fingerprint = hashlib.sha256(_safe_json_for_script(identity).encode()).hexdigest()
    payload["pack_sha256"] = coursepack_digest(pack)
    payload["topic_count"] = len(pack.topics)
    payload["instructions"] = [display_math(line) for line in pack.instructions]
    # Keep raw keys and identifiers. Format ALL learner-visible text (including drill/exam cards!) into rich HTML math.
    for card in payload["cards"]:
        raw_front = card["front"]
        raw_back = card["back"]
        card["front"] = display_math(raw_front)
        card["back"] = display_math(raw_back)
        card["front_html"] = render_rich_html(raw_front)
        card["back_html"] = render_rich_html(raw_back)
    authored = {item.id or f"{i}-{slot}": item for slot, items in
                (("drill", pack.drills), ("exam", pack.exam)) for i, item in enumerate(items)}
    units = {u["id"]: u for u in rep["ledger"]["units"]}
    for question in payload["questions"]:
        key = question["id"]
        item = authored[key]
        raw_prompt = question["prompt"]
        raw_options = list(question["options"])
        raw_steps = list(question["steps"])
        raw_rubric = question["rubric_note"]
        if item.question_type != "code":
            question["prompt"] = display_math(raw_prompt)
            question["prompt_html"] = render_rich_html(raw_prompt)
            question["options"] = [display_math(o) for o in raw_options]
            question["options_html"] = [render_rich_html(o) for o in raw_options]
            question["steps"] = [display_math(step) for step in raw_steps]
            question["steps_html"] = [render_rich_html(step) for step in raw_steps]
            if raw_rubric:
                question["rubric_note"] = display_math(raw_rubric)
                question["rubric_note_html"] = render_rich_html(raw_rubric)
            question["display_answer"] = display_math(item.answer)
            question["display_answer_html"] = render_rich_html(item.answer)
        else:
            question["prompt_html"] = render_rich_html(raw_prompt)
            question["options_html"] = [html.escape(o) for o in raw_options]
            question["steps_html"] = [render_rich_html(step) for step in raw_steps]
            question["display_answer_html"] = html.escape(item.answer)
        question["multi"] = item.question_type == "multi_choice"
        question["trap"] = display_math(item.trap) if item.trap else None
        question["trap_html"] = render_rich_html(item.trap) if item.trap else None
        question["sources"] = [
            f'{units[uid]["file"]} · {units[uid]["location"]} · {uid}'
            for uid in rep["course_map"]["items"][key]["units"]
        ]
        checked = rep["checked"][question["id"]]
        if checked.get("accepted"):
            question["accepted"] = checked["accepted"]
        if checked.get("probability") or checked.get("stats_op") in ("bayes", "binomial_pmf"):
            question["probability"] = True
        if checked.get("verifier") == "stats_prob" and "expected_int" in checked:
            # expected is already a decimal string. Never round it through JS Number.
            question["count"] = True
    raw = _safe_json_for_script(payload)
    lecture = _lecture_html(pack, rep, asset_store, crop_reader)
    lecture_figures = lecture.count("<figure")
    html_text = _HTML_TEMPLATE.format(
        client=Path(__file__).with_name("study.js").read_text(encoding="utf-8"),
        fingerprint=fingerprint,
        page_title=html.escape(f"{pack.course} · {pack.title} | RecallForge 离线复习工作台"),
        payload_json=raw,
        lecture=lecture,
    )
    with new_file(out_path) as temp:
        size = temp.write_bytes(html_text.encode("utf-8"))
    return {
        "ok": True,
        "course": pack.course,
        "html": str(out_path),
        "bytes": size,
        "questions": len(payload["questions"]),
        "exam": rep["exam_summary"],
        "cards": len(payload["cards"]),
        "coverage": rep["coverage"],
        "lecture_figures": lecture_figures,
        "embedded_figures": lecture_figures + sum(q["media_html"].count("<figure") for q in payload["questions"])
        + sum(1 for c in payload["cards"] if c.get("tag") == "图解速记"),
        "warnings": rep.get("warnings", []),
    }
