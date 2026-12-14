"""Offline single-file practice, mock exam and explicit recall ratings."""
from __future__ import annotations

import base64
import hashlib
from .math_format import clean_math_for_plain_display as display_math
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
    scale = 3.2
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.2f} {h:.2f}" '
        f'style="width:100%;max-width:{int(w * scale)}px;height:auto;display:block;margin:8px auto">'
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
    b64 = base64.b64encode(raw).decode("ascii")
    cap = html.escape(caption)
    return (
        f'<figure class="fig-box"><img src="data:image/png;base64,{b64}" alt="{cap}" '
        f'style="max-width:100%;max-height:280px;border-radius:4px" />'
        + (f"<figcaption>{cap}</figcaption>" if cap else "")
        + "</figure>"
    )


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


def _lecture_html(pack, report, store):
    """Static reading view. Keep authored text out of JS and review history."""
    esc = html.escape
    digests = {a["id"]: a["sha256"] for a in report["ledger"]["assets"]}
    sources = {u["id"]: u for u in report["ledger"]["units"]}
    out = []

    def paragraph(value, label=""):
        if value:
            out.append(f"<p>{label}{esc(display_math(value))}</p>")

    for ti, topic in enumerate(pack.topics):
        out.append(f'<article class="card"><h2>{esc(topic.topic)}</h2>')
        paragraph(topic.summary)
        if topic.scaffold:
            out.append(f"<details><summary>先修补充</summary><p>{esc(display_math(topic.scaffold))}</p></details>")
        anchors = {a.block: a for a in topic.anchors}
        examples = 0
        for idx, b in enumerate(topic.blocks):
            if idx in anchors:
                a = anchors[idx]
                label = {"paraphrase": "改述", "derivation": "推导", "original": "自拟"}[a.basis]
                out.append(f'<small>{label} · 来源 {", ".join(str(i+1) for i in a.refs)}</small>')
            if getattr(b, "title", None):
                out.append(f"<h3>{esc(b.title)}</h3>")
            if b.kind == "paragraph":
                paragraph(b.text)
            elif b.kind == "concept":
                paragraph(b.body)
            elif b.kind == "formula":
                out.append(f"<p>{esc(display_math(b.expression, formula=True))}</p>")
                paragraph(b.explanation)
            elif b.kind in ("table", "comparison"):
                out.append('<div class="scroll"><table>')
                if b.kind == "table":
                    out.append(f"<caption>{esc(b.caption)}</caption>")
                out.append("<tr>" + "".join(f"<th>{esc(h)}</th>" for h in b.headers) + "</tr>")
                for row in b.rows:
                    out.append("<tr>" + "".join(f"<td>{esc(display_math(c))}</td>" for c in row) + "</tr>")
                out.append("</table></div>")
            elif b.kind == "figure":
                out.append(_checked_image(b.asset_id, store, digests, b.caption))
                paragraph(b.note)
            elif b.kind == "diagram":
                scene = compile_diagram(b.spec.model_dump())
                out.append(_scene_to_svg(scene))
                paragraph(scene["caption"])
                paragraph(b.note)
            elif b.kind == "code":
                out.append(f"<pre><code>{esc(b.source)}</code></pre>")
                paragraph(b.explanation)
            elif b.kind == "experiment":
                paragraph(b.objective, "目标　")
                paragraph(b.setup, "准备　")
                for step in b.procedure:
                    paragraph(step)
                paragraph(b.observation, "观察　")
                paragraph(b.conclusion, "结论　")
            elif b.kind == "case_study":
                for value in (b.context, b.analysis, b.takeaway):
                    paragraph(value)
            elif b.kind == "pattern":
                paragraph(b.cue)
                for step in b.steps:
                    paragraph(step)
                paragraph(b.guard, "适用条件　")
            elif b.kind == "error_clinic":
                paragraph(b.wrong, "错解　")
                paragraph(b.why, "原因　")
                paragraph(b.right, "正解　")
            elif b.kind == "example":
                examples += 1
                key = f"{ti}-example" + (f"-{examples}" if examples > 1 else "")
                checked = report["checked"][key]
                paragraph(checked.get("bound_prompt") or b.prompt, f"例 {examples}　")
                out.append(_checked_media(b, checked, store, digests))
                out.append("<details><summary>查看解法与答案</summary>")
                for step in b.steps:
                    paragraph(step)
                paragraph(b.answer, "参考答案　")
                out.append("</details>")
            else:
                raise ValueError(f"未支持的教学块 {b.kind}")
        for label, values in (("要点", topic.key_points), ("易错", topic.pitfalls), ("补注", topic.notes)):
            for value in values:
                paragraph(value, label + "　")
        if topic.extension:
            out.append(f"<details><summary>进阶拓展</summary><p>{esc(display_math(topic.extension))}</p></details>")
        for i, ref in enumerate(topic.refs, 1):
            source = sources[ref.unit]
            paragraph(f'{source["file"]} · {source["location"]} · {ref.unit}', f"来源 {i}　")
        out.append("</article>")
    for ref in pack.references:
        paragraph(ref)
    paragraph(pack.attribution)
    return "".join(out)


def _build_payload(
    pack,
    report: dict[str, Any],
    asset_store: AssetStore | None = None,
) -> dict[str, Any]:
    cards: list[dict[str, Any]] = []
    digests = {a["id"]:a["sha256"] for a in report["ledger"]["assets"]}
    for tm in pack.topics:
        for blk in tm.blocks:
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
  margin: 0; font-family: -apple-system, "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif;
  background: var(--ivory); color: var(--ink); line-height: 1.6;
}}
header {{
  background: var(--navy); color: #fff; padding: 18px 24px;
  border-bottom: 3px solid var(--crimson);
}}
header .eyebrow {{ font-size: 12px; opacity: 0.8; letter-spacing: 0.06em; }}
header h1 {{ margin: 4px 0 2px; font-size: 22px; font-weight: 700; }}
header .meta {{ font-size: 13px; opacity: 0.9; display: flex; gap: 16px; flex-wrap: wrap; align-items: center; }}
.tabs {{
  display: flex; gap: 8px; padding: 12px 24px; background: var(--paper);
  border-bottom: 1px solid var(--line); position: sticky; top: 0; z-index: 10;
}}
.tab-btn {{
  border: 1px solid var(--line); background: var(--ivory); color: var(--ink);
  padding: 8px 16px; border-radius: 6px; cursor: pointer; font-weight: 600; font-size: 14px;
}}
.tab-btn.active {{ background: var(--navy); color: #fff; border-color: var(--navy); }}
main {{ max-width: 920px; margin: 20px auto; padding: 0 18px 48px; }}
.panel {{ display: none; }}
#tab-lecture {{ overflow-wrap:anywhere; line-height:1.85; }}
#tab-lecture p {{ white-space:pre-wrap; }}
#tab-lecture summary {{ cursor:pointer; color:var(--navy); font-weight:bold; }}
#tab-lecture details {{ padding:12px; background:var(--tint); margin:12px 0; }}
#tab-lecture .scroll, #tab-lecture pre {{ overflow:auto; }}
#tab-lecture table {{ border-collapse:collapse; width:100%; }}
#tab-lecture th, #tab-lecture td {{ border:1px solid var(--line); padding:8px; min-width:7em; }}
.panel.active {{ display: block; }}
.card {{
  background: var(--paper); border: 1px solid var(--line); border-radius: 8px;
  padding: 18px 20px; margin-bottom: 16px; box-shadow: 0 1px 2px rgba(0,0,0,0.03);
}}
.q-head {{ display: flex; justify-content: space-between; gap: 12px; align-items: baseline; margin-bottom: 8px; }}
.badge {{
  display: inline-block; font-size: 11px; padding: 2px 8px; border-radius: 99px;
  background: var(--tint); color: var(--navy); font-weight: 600;
}}
.badge.crimson {{ background: #FBEAEA; color: var(--crimson); }}
.prompt {{ font-size: 15px; margin: 6px 0 12px; white-space: pre-wrap; }}
.fig-box {{
  margin: 10px 0 14px; padding: 10px 12px; background: #fff;
  border: 1px solid var(--line); border-radius: 6px; text-align: center;
}}
.fig-box figcaption {{ font-size: 12px; color: var(--muted); margin-top: 6px; }}
.svg-wrap svg {{ max-width: 100%; height: auto; max-height: 280px; }}
.opt-list {{ display: grid; gap: 6px; margin-bottom: 10px; }}
.opt-list label {{
  display: flex; gap: 8px; padding: 8px 10px; border: 1px solid var(--line);
  border-radius: 6px; cursor: pointer; background: var(--ivory);
}}
input[type="text"], textarea {{
  width: 100%; padding: 9px 12px; border: 1px solid var(--line); border-radius: 6px;
  font-size: 14px; font-family: inherit;
}}
.btn {{
  background: var(--navy); color: #fff; border: none; padding: 8px 14px;
  border-radius: 6px; cursor: pointer; font-size: 13px; font-weight: 600;
}}
.btn.secondary {{ background: var(--ivory); color: var(--navy); border: 1px solid var(--navy); }}
.btn-row {{ display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; align-items: center; }}
.rubric {{
  margin-top: 12px; padding: 12px 14px; background: var(--tint);
  border-left: 3px solid var(--navy); border-radius: 4px; font-size: 13.5px; display: none;
}}
.rubric.show {{ display: block; }}
.result-ok {{ color: #166534; font-weight: 700; }}
.result-err {{ color: var(--crimson); font-weight: 700; }}
.flashcard {{
  min-height: 220px; display: flex; flex-direction: column; justify-content: center;
  text-align: center; cursor: pointer; padding: 28px; border: 2px solid var(--navy);
  background: var(--paper); border-radius: 10px;
}}
.flashcard .front {{ font-size: 18px; font-weight: 700; color: var(--navy); white-space: pre-wrap; }}
.flashcard .back {{
  margin-top: 16px; padding-top: 16px; border-top: 1px dashed var(--line);
  font-size: 15px; color: var(--ink); white-space: pre-wrap; display: none; text-align: left;
}}
.flashcard.flipped .back {{ display: block; }}
.fsrs-bar {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-top: 14px; }}
.fsrs-bar button {{ padding: 10px 6px; border-radius: 6px; border: 1px solid var(--line); font-weight: 700; cursor: pointer; }}
.r-again {{ background: #FDE8E8; color: var(--crimson); }}
.r-hard {{ background: #FEF3C7; color: #92400E; }}
.r-good {{ background: #DCFCE7; color: #166534; }}
.r-easy {{ background: #DBEAFE; color: #1E40AF; }}
.timer {{ font-variant-numeric: tabular-nums; font-weight: 700; background: rgba(255,255,255,0.16); padding: 3px 10px; border-radius: 4px; }}
[hidden] {{display:none!important}}
.tabs {{flex-wrap:wrap;gap:6px;padding:10px 14px}}
.tab-btn {{padding:7px 12px}}
.card, .flashcard {{overflow-wrap:anywhere}}
math {{overflow-x:auto;padding:8px 0;font-size:1.18em}}
.rubric, .back {{white-space:pre-wrap}}
#exam-bar {{position:sticky;top:57px;z-index:2;background:var(--navy);color:white;padding:10px 14px}}
#storage {{font-size:13px}}
@media(max-width:600px) {{
  .tabs {{position:static}}
  #exam-bar {{top:0}}
  .q-head {{flex-wrap:wrap}}
  .fsrs-bar {{grid-template-columns:repeat(2,1fr)}}
}}
</style>
</head>
<body>
<p id="busy" role="status" hidden>另一页正在使用这份复习材料。关闭那一页后，这里会自动载入最新进度。</p>
<div id="workbench" hidden>
<header>
  <div class="eyebrow" id="hdr-course"></div>
  <h1 id="hdr-title"></h1>
  <div class="meta"><span id="hdr-sub"></span><span id="storage" role="status"></span>
  <button class="btn secondary" id="reset">清除本机进度</button></div>
</header>
<nav class="tabs">
  <button class="tab-btn" data-tab="lecture">课程讲义</button>
  <button class="tab-btn" data-tab="drill">专项练习</button>
  <button class="tab-btn" data-tab="exam">限时模考</button>
  <button class="tab-btn" data-tab="cards">回忆卡片</button>
  <button class="tab-btn" data-tab="errors">错题与导出</button>
</nav>
<main>
  <section id="tab-lecture" class="panel">{lecture}</section>
  <section id="tab-drill" class="panel"></section>
  <section id="tab-exam" class="panel">
    <ol id="instructions" hidden></ol>
    <div id="exam-bar"><span id="summary"></span>　<span class="timer" id="timer-box"></span>
    <button class="btn secondary" id="start">开始模考</button>
    <button class="btn secondary" id="finish">交卷并核对</button></div>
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
    payload["instructions"] = [display_math(line) for line in pack.instructions]
    # Keep raw keys and identifiers. Format only the text that the learner reads.
    for card in payload["cards"]:
        card["front"] = display_math(card["front"])
        if "slot" not in card:
            card["back"] = display_math(card["back"])
    authored = {item.id or f"{i}-{slot}": item for slot, items in
                (("drill", pack.drills), ("exam", pack.exam)) for i, item in enumerate(items)}
    units = {u["id"]: u for u in rep["ledger"]["units"]}
    for question in payload["questions"]:
        key = question["id"]
        item = authored[key]
        if item.question_type != "code":
            question["prompt"] = display_math(question["prompt"])
            question["options"] = [display_math(o) for o in question["options"]]
            question["steps"] = [display_math(step) for step in question["steps"]]
            if question["rubric_note"]:
                question["rubric_note"] = display_math(question["rubric_note"])
            if item.verification is None or item.verification.verifier == "manual_rubric":
                question["display_answer"] = display_math(item.answer)
        question["multi"] = item.question_type == "multi_choice"
        question["trap"] = item.trap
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
    html_text = _HTML_TEMPLATE.format(
        client=Path(__file__).with_name("study.js").read_text(encoding="utf-8"),
        fingerprint=fingerprint,
        page_title=html.escape(f"{pack.course} · {pack.title} | RecallForge 离线复习工作台"),
        payload_json=raw,
        lecture=_lecture_html(pack, rep, asset_store),
    )
    with new_file(out_path) as temp:
        temp.write_bytes(html_text.encode("utf-8"))
    return {
        "ok": True,
        "course": pack.course,
        "html": str(out_path),
        "bytes": len(html_text.encode("utf-8")),
        "questions": len(payload["questions"]),
        "exam": rep["exam_summary"],
        "cards": len(payload["cards"]),
        "embedded_figures": sum(q["media_html"].count("<figure") for q in payload["questions"])
        + sum(1 for c in payload["cards"] if c.get("tag") == "图解速记"),
        "warnings": rep.get("warnings", []),
    }
