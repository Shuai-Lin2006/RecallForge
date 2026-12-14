"""A derived join of the profile, CoursePack and source ledger. No second authoring format."""

from __future__ import annotations


def build_map(pack, rows, checked, assets, errors, warnings):
    topics = {}
    questions = {}
    figures = []
    seen = {}
    repeats = []

    def link(key, name, item, refs):
        direct = getattr(item, "refs", [])
        used = direct or refs
        result = checked.get(key, {})
        questions[key] = dict(
            topic=name,
            level=item.level,
            objective=getattr(item, "objective", None),
            slot=result.get("slot"),
            units=[r.unit for r in used],
            inherited=not direct,
            assets=item.asset_ids,
            status=result.get("status"),
        )
        evidence = {r.asset_id for r in direct if r.asset_id}
        if evidence and item.asset_ids and not set(item.asset_ids) <= evidence:
            errors.append(f"{key} 题图与显式图片证据不符")
        for aid in item.asset_ids:
            if aid in assets:
                a = assets[aid]
                figures.append(
                    dict(
                        item=key,
                        asset=aid,
                        unit=a.unit_id,
                        file=a.source_file,
                        location=a.source_location,
                        sha256=a.sha256,
                        explicitly_cited=any(r.asset_id == aid for r in used),
                    )
                )
        if result.get("diagram"):
            questions[key]["generated_figure"] = result["diagram"]["sha256"]
            figures.append(dict(item=key, **result["diagram"]))
        if result.get("vector_diagram"):
            vd = result["vector_diagram"]
            questions[key]["generated_figure"] = vd["sha256"]
            figures.append(
                dict(
                    item=key,
                    origin="typst_vector",
                    kind=vd["kind"],
                    sha256=vd["sha256"],
                    caption=vd["caption"],
                )
            )
        digest = result.get("task_sha256")
        if digest and digest in seen:
            repeats.append([seen[digest], key])
            warnings.append(
                f"{key} 与 {seen[digest]} 复算输入相同，请确认是否泄题或重复训练"
            )
        elif digest:
            seen[digest] = key

    refs = {tm.topic: tm.refs for tm in pack.topics}
    for i, tm in enumerate(pack.topics):
        if tm.topic not in rows:
            continue
        blocks = []
        anchors = {a.block: a for a in tm.anchors}
        examples = 0
        for j, block in enumerate(tm.blocks):
            anchor = anchors.get(j)
            block_refs = [tm.refs[k] for k in anchor.refs] if anchor else tm.refs
            node = dict(
                index=j,
                kind=block.kind,
                units=[r.unit for r in block_refs],
                declared_basis=anchor.basis if anchor else None,
            )
            if block.kind == "concept":
                node["role"] = block.role
            elif block.kind == "figure":
                node["asset"] = block.asset_id
            elif block.kind == "example":
                examples += 1
                key = f"{i}-example" + (f"-{examples}" if examples > 1 else "")
                node["item"] = key
                link(key, tm.topic, block, block_refs)
            blocks.append(node)
        topics[tm.topic] = dict(
            chapter=tm.chapter,
            prerequisites=rows[tm.topic]["prerequisites"],
            units=[r.unit for r in tm.refs],
            blocks=blocks,
        )
    for slot, items in (("drill", pack.drills), ("exam", pack.exam)):
        for i, item in enumerate(items):
            link(item.id or f"{i}-{slot}", item.topic, item, refs.get(item.topic, []))
    return dict(
        topics=topics, items=questions, figures=figures, repeated_inputs=repeats
    )


def practice_order(pack, rows, checked, course):
    """Use the calendar's first visits, prefer fresh verified items at the target level."""
    histories = {
        t.name: {key for b in t.results for key in b.marks} for t in course.topics
    }
    positions = {name: i for i, name in enumerate(rows)}

    def rank(pair):
        i, item = pair
        row = rows.get(item.topic, {})
        chk = checked.get(item.id or f"{i}-drill", {})
        return (
            not row.get("study_minutes"),
            chk.get("task_sha256") in histories.get(item.topic, set()),
            positions.get(item.topic, len(rows)),
            row.get("transfer_gap", False) and item.objective != "迁移",
            abs(item.level - (row.get("practice_level") or 1)),
            chk.get("status") != "verified",
        )

    order = []
    next_drill = None
    for i, item in sorted(enumerate(pack.drills), key=rank):
        key = item.id or f"{i}-drill"
        order.append(key)
        if (
            next_drill is None
            and key in checked
            and rows.get(item.topic, {}).get("study_minutes")
            and checked[key].get("task_sha256") not in histories.get(item.topic, set())
        ):
            next_drill = key
    return order, next_drill
