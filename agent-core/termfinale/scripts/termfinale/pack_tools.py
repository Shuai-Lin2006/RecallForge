"""Chapter-by-chapter CoursePack merger (`tf merge-packs`).

Allows host Agents or parallel subagents to author large 15–30 topic courses cleanly
one chapter at a time, validate each slice independently, and merge into a unified
CoursePack 2.0 without duplicate exam IDs or lost citations.
"""

from __future__ import annotations

from typing import Any

from .contracts import CoursePack, ensure_course_pack


def merge_course_packs(packs: list[CoursePack]) -> tuple[CoursePack, dict[str, Any]]:
    """Merge 2 or more CoursePacks belonging to the same course into one unified CoursePack."""
    if len(packs) < 2:
        raise ValueError("至少需要 2 份 CoursePack 才能合并")
    normalized = [ensure_course_pack(p) for p in packs]
    base = normalized[0]
    course = base.course

    merged_topics = list(base.topics)
    seen_topics = {t.topic for t in merged_topics}
    merged_drills = list(base.drills)
    merged_exam = list(base.exam)
    seen_exam_ids = {q.id for q in merged_exam if q.id}
    merged_refs = list(base.references)
    merged_instr = list(base.instructions)

    for idx, p in enumerate(normalized[1:], 2):
        if p.course != course:
            raise ValueError(
                f"第 {idx} 份课程包课程名（{p.course}）与首份（{course}）不一致"
            )
        if p.duration != base.duration:
            raise ValueError("各章须指定同一整卷时长，合并前请确认")
        for tm in p.topics:
            if tm.topic in seen_topics:
                raise ValueError(f"合并冲突：考点「{tm.topic}」在多份课程包中重复出现")
            seen_topics.add(tm.topic)
            merged_topics.append(tm)
        merged_drills.extend(p.drills)
        for q in p.exam:
            if q.id:
                if q.id in seen_exam_ids:
                    raise ValueError(f"合并冲突：试卷题号「{q.id}」重复")
                seen_exam_ids.add(q.id)
            merged_exam.append(q)
        for ref in p.references:
            if ref not in merged_refs:
                merged_refs.append(ref)
        for ins in p.instructions:
            if ins not in merged_instr:
                merged_instr.append(ins)

    ids = [item.id or f"{i}-{slot}" for slot, items in
           (("drill", merged_drills), ("exam", merged_exam)) for i, item in enumerate(items)]
    if len(ids) != len(set(ids)):
        raise ValueError("合并后题号重复，请为练习与模拟卷指定唯一 ID")
    merged = base.model_copy(
        update={
            "attribution": "；".join(dict.fromkeys(p.attribution for p in normalized)),
            "topics": merged_topics,
            "drills": merged_drills,
            "exam": merged_exam,
            "references": merged_refs,
            "instructions": merged_instr,
        }
    )
    # Re-validate merged pack against CoursePack contract
    validated = CoursePack.model_validate(merged.model_dump(mode="python"))
    summary = {
        "ok": True,
        "course": course,
        "merged_parts": len(normalized),
        "topics": len(validated.topics),
        "drills": len(validated.drills),
        "exam": len(validated.exam),
    }
    return validated, summary
