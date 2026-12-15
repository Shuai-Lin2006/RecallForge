"""Export verified CoursePack study items and FSRS recall cards to Anki (.apkg)."""

from __future__ import annotations

import hashlib
import html
import tempfile
from .math_format import clean_math_for_plain_display, to_typst_math
from .outputs import new_file
from .question_display import formula
from pathlib import Path
from typing import Any

from .contracts import ContentInput, ensure_course_pack
from .profile_model import Request


def _stable_id(seed: str) -> int:
    # Deterministic positive 31-bit integer in Anki's preferred ID range
    raw = int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8], 16)
    return 1_000_000_000 + (raw % 1_000_000_000)


def _esc(text: str, *, formula: bool = False) -> str:
    return html.escape(clean_math_for_plain_display(text, formula=formula)).replace("\n", "<br>")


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


def export_anki(
    out: Path,
    profile: Request,
    content: ContentInput,
    report: dict[str, Any],
    *, asset_store=None,
) -> dict[str, Any]:
    """Generate an Anki .apkg deck from an audited CoursePack."""
    if not report.get("ok"):
        raise ValueError("未通过校验的课程包不可导出 Anki 牌组")
    if out.exists() or out.is_symlink():
        raise ValueError("请指定全新的 .apkg 输出路径")
    if out.suffix.lower() != ".apkg":
        raise ValueError("Anki 牌组输出文件须以 .apkg 结尾")

    try:
        import genanki
    except ImportError as exc:
        raise ValueError("缺少 genanki 依赖，请重新运行安装脚本") from exc

    pack = ensure_course_pack(content)
    units = {u["id"]: u for u in report["ledger"]["units"]}
    plan_course = report.get("course") or {}
    topic_rows = {t["topic"]: t for t in plan_course.get("topics", [])}

    model = genanki.Model(
        _stable_id("termfinale-anki-model-v1"),
        "TermFinale 学术复习卡",
        fields=[
            {"name": "Topic"},
            {"name": "Front"},
            {"name": "Back"},
            {"name": "Source"},
            {"name": "Meta"},
        ],
        templates=[
            {
                "name": "Recall",
                "qfmt": (
                    '<div class="tf-tag">{{Topic}}</div>'
                    '<div class="tf-front">{{Front}}</div>'
                ),
                "afmt": (
                    "{{FrontSide}}<hr id=answer>"
                    '<div class="tf-back">{{Back}}</div>'
                    '<div class="tf-src">{{Source}}</div>'
                    '<div class="tf-meta">{{Meta}}</div>'
                ),
            }
        ],
        css=(
            ".card{font-family:'Source Han Serif SC','Noto Serif CJK SC',Georgia,serif;"
            "font-size:16px;line-height:1.75;color:#141414;background:#ffffff;text-align:left;"
            "max-width:640px;margin:0 auto;padding:14px;}"
            ".tf-tag{font-family:'Source Han Sans SC',sans-serif;font-size:12px;"
            "color:#1b365d;font-weight:700;margin-bottom:8px;letter-spacing:0.04em;}"
            ".tf-front{font-size:17px;margin-bottom:10px;}"
            ".tf-back{font-size:15.5px;}"
            ".tf-src{margin-top:12px;font-size:12px;color:#5e5e5e;border-top:1px solid #d8d8d8;padding-top:6px;}"
            ".tf-meta{margin-top:4px;font-size:11.5px;color:#7a7a7a;}"
            "pre{background:#f5f6f8;padding:8px 10px;border-radius:3px;overflow-x:auto;font-size:13px;}"
        ),
    )

    deck_name = f"TermFinale::{pack.course}::{pack.title}"
    media = {}
    digests = {a["id"]: a["sha256"] for a in report["ledger"]["assets"]}
    deck = genanki.Deck(_stable_id(deck_name), deck_name)
    cards_meta: list[dict[str, str]] = []

    def add_note(
        guid_seed: str,
        topic: str,
        front: str,
        back: str,
        source: str,
        meta: str,
        tags: list[str],
    ) -> None:
        note = genanki.Note(
            model=model,
            guid=genanki.guid_for("termfinale", deck_name, guid_seed, front),
            fields=[_esc(topic), front, back, _esc(source), _esc(meta)],
            tags=[t.replace(" ", "_") for t in tags if t],
        )
        deck.add_note(note)
        cards_meta.append(dict(id=guid_seed, topic=topic, meta=meta))

    # 1. Concept definitions, theorems, key points, pitfalls & FSRS memory cards per topic
    for tm in pack.topics:
        if tm.topic not in topic_rows:
            continue
        row = topic_rows[tm.topic]
        locs = sorted(
            {
                f"{units[r.unit]['file']} {units[r.unit]['location']}"
                for r in tm.refs
                if r.unit in units
            }
        )
        src_text = "原文：" + "、".join(locs) if locs else ""
        fsrs_summary = ""
        if row.get("memory"):
            due_str = ", ".join(
                f"{m['card']}(下次 {m['due'][:10]})" for m in row["memory"]
            )
            fsrs_summary = f"FSRS 记忆追踪：{due_str}"

        for idx, blk in enumerate(tm.blocks):
            if blk.kind == "concept":
                add_note(
                    f"concept:{tm.topic}:{idx}:{blk.title}",
                    tm.topic,
                    _esc(f"【概念复述】{blk.title} 的核心内容与适用条件是什么？"),
                    _esc(blk.body),
                    src_text,
                    fsrs_summary or f"复习状态：{row.get('mastery', '未知')}",
                    [pack.course, tm.topic, "concept"],
                )
            elif blk.kind == "formula":
                prompt_f = (
                    f"【核心公式】写出「{blk.title}」的表达式及含义。"
                    if blk.title
                    else f"【核心公式】默写「{tm.topic}」的关键公式并说明适用条件。"
                )
                back_f = f"<b>{_esc(blk.expression, formula=True)}</b>"
                fallback_id = _formula_fallback_asset_id(blk, report)
                if fallback_id and to_typst_math(blk.expression, allow_atom=True, display_style=True) is None:
                    raw = asset_store.get_bytes(fallback_id) if asset_store else None
                    if not raw or hashlib.sha256(raw).hexdigest() != digests.get(fallback_id):
                        raise ValueError(f"Anki 公式回退图缺失或校验失败 {fallback_id}")
                    filename = f"tf-formula-{hashlib.sha256(raw).hexdigest()[:16]}.png"
                    media[filename] = raw
                    back_f = f'<img src="{filename}">'
                if blk.explanation:
                    back_f += f"<br>{_esc(blk.explanation)}"
                add_note(
                    f"formula:{tm.topic}:{idx}",
                    tm.topic,
                    _esc(prompt_f),
                    back_f,
                    src_text,
                    fsrs_summary or "核心公式卡",
                    [pack.course, tm.topic, "formula"],
                )
            elif blk.kind == "pattern":
                steps_h = "<br>".join(
                    f"{si}. {_esc(st)}" for si, st in enumerate(blk.steps, 1)
                )
                guard_h = (
                    f"<br><br><i>适用边界：{_esc(blk.guard)}</i>" if blk.guard else ""
                )
                add_note(
                    f"pattern:{tm.topic}:{idx}:{blk.title}",
                    tm.topic,
                    _esc(f"【题型破题】{blk.title}\n遇到「{blk.cue}」时，标准解题步骤是什么？"),
                    f"{steps_h}{guard_h}",
                    src_text,
                    fsrs_summary or "题型破题卡",
                    [pack.course, tm.topic, "pattern"],
                )
            elif blk.kind == "error_clinic":
                add_note(
                    f"error_clinic:{tm.topic}:{idx}:{blk.title}",
                    tm.topic,
                    _esc(f"【易错诊所】{blk.title}\n下列写法错在哪里？请给出规范正解：\n{blk.wrong}"),
                    f"<b>规范正解：</b>{_esc(blk.right)}<br><br><b>失分根因：</b>{_esc(blk.why)}",
                    src_text,
                    fsrs_summary or "易错诊所卡",
                    [pack.course, tm.topic, "error_clinic"],
                )
            elif blk.kind == "case_study":
                add_note(
                    f"case:{tm.topic}:{idx}:{blk.title}",
                    tm.topic,
                    _esc(f"【案例/病例剖析】{blk.title}\n{blk.context}\n请归纳核心剖析与考场结论。"),
                    f"<b>要点剖析：</b>{_esc(blk.analysis)}<br><br><b>考场结论：</b>{_esc(blk.takeaway)}",
                    src_text,
                    fsrs_summary or "案例/病例卡",
                    [pack.course, tm.topic, "case_study"],
                )
            elif blk.kind == "comparison":
                hdr = " | ".join(blk.headers)
                body_rows = "<br>".join(
                    " | ".join(_esc(cell) for cell in row) for row in blk.rows
                )
                add_note(
                    f"comparison:{tm.topic}:{idx}:{blk.title}",
                    tm.topic,
                    _esc(f"【对比辨析】{blk.title}\n按「{hdr}」维度比较各项核心差异。"),
                    body_rows,
                    src_text,
                    fsrs_summary or "对比辨析卡",
                    [pack.course, tm.topic, "comparison"],
                )

        for pi, pitfall in enumerate(tm.pitfalls):
            add_note(
                f"pitfall:{tm.topic}:{pi}",
                tm.topic,
                _esc(f"【易错辨析】「{tm.topic}」中常见的解题误区是什么？如何避免？"),
                _esc(pitfall),
                src_text,
                fsrs_summary or "易错警示卡",
                [pack.course, tm.topic, "pitfall"],
            )

    # 2. Drills & Exam items with verified answers and step-by-step solutions
    for slot_name, items in (("drill", pack.drills), ("exam", pack.exam)):
        for i, item in enumerate(items):
            key = item.id or f"{i}-{slot_name}"
            chk = report["checked"].get(key, {})
            prompt_text = chk.get("bound_prompt") or item.prompt
            front_html = _esc(prompt_text) + formula(item, chk)
            from .interactive_export import _render_diagram_html, _scene_to_svg
            images = []
            if chk.get("diagram"):
                rendered = _render_diagram_html(chk["diagram"])
                images.append(("svg", rendered[rendered.index("<svg"):rendered.index("</svg>")+6].encode()))
            if chk.get("vector_diagram"):
                images.append(("svg", _scene_to_svg(chk["vector_diagram"]).encode()))
            for aid in item.asset_ids:
                raw = asset_store.get_bytes(aid) if asset_store else None
                if not raw or hashlib.sha256(raw).hexdigest() != digests.get(aid):
                    raise ValueError(f"Anki 题图缺失或校验失败 {aid}")
                images.append(("png", raw))
            for ext, raw in images:
                filename = f"tf-{hashlib.sha256(raw).hexdigest()}.{ext}"
                media[filename] = raw
                front_html += f'<br><img src="{filename}">'
            if item.options:
                letters = "ABCDEF"
                opts = "<br>".join(
                    f"{letters[oi]}. {_esc(o)}" for oi, o in enumerate(item.options[:6])
                )
                front_html += f"<br><br>{opts}"
            if item.question_type == "code" or (
                item.verification and item.verification.verifier == "code_test"
            ):
                ans_html = f"<pre>{html.escape(item.answer)}</pre>"
            else:
                ans_html = f"<b>答案：{_esc(item.answer)}</b>"
            steps_html = "<br>".join(
                f"{si}. {_esc(s)}" for si, s in enumerate(item.steps, 1)
            )
            back_html = f"{ans_html}<br><br>{steps_html}"
            if item.rubric_note:
                back_html += "<br>" + _esc(item.rubric_note)
            if item.trap:
                back_html += "<br>易错点　" + _esc(item.trap)
            status = chk.get("status", "manual")
            verifier = chk.get("verifier", "manual_rubric")
            used_refs = item.refs or next(
                (tm.refs for tm in pack.topics if tm.topic == item.topic), []
            )
            locs = sorted(
                {
                    f"{units[r.unit]['file']} {units[r.unit]['location']}"
                    for r in used_refs
                    if r.unit in units
                }
            )
            src_text = "原文：" + "、".join(locs) if locs else ""
            add_note(
                f"{slot_name}:{key}",
                item.topic,
                front_html,
                back_html,
                src_text,
                f"题号 {key} · 难度 L{item.level} · 校验 {status} ({verifier})",
                [pack.course, item.topic, slot_name, status],
            )

    with new_file(out) as temp, tempfile.TemporaryDirectory() as folder:
        package = genanki.Package(deck)
        paths = []
        for filename, raw in media.items():
            path = Path(folder, filename)
            path.write_bytes(raw)
            paths.append(str(path))
        package.media_files = paths
        package.write_to_file(str(temp))
    return dict(
        ok=True,
        deck=deck_name,
        file=str(out),
        cards=len(cards_meta),
        sha256=hashlib.sha256(out.read_bytes()).hexdigest(),
    )
