"""Index locally with the existing content cache. Only short excerpts reach the host."""

from html import escape
import hashlib
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from .documents import ingest, _validate_sources
from .retrieval import search
from .outputs import new_file

SUBJECTS = {
    "高等数学": "高数 高等数学 导数 微积分 定积分 极限 洛必达",
    "线性代数": "线性代数 矩阵 特征值 行列式",
    "物理化学": "物化 物理化学 吉布斯 化学势 焓变",
    "环境工程": "环境工程 污水处理 活性污泥",
    "英语": "英语 四六级 长难句 听力 阅读理解",
    "模拟电子技术": "模拟电子技术 模电",
    "数字电子技术": "数字电子技术 数电",
    "材料力学": "材料力学",
    "水力学": "水力学",
    "考研政治": "考研政治",
    "程序设计": "程序设计 python 编程 算法设计",
}


def classify(path, body, rules):
    text = (path.stem + " " + body[:6000]).casefold()
    # Explicit school-level course names take precedence over generic terms such as 导数.
    school = re.findall(
        r"(小学|初中|高中|高考|中考|高[一二三]|初[一二三])[\s/－—-]{0,4}(数学|物理|化学|语文|生物|英语|地理|历史|政治)",
        text,
    )
    matched = [
        name
        for name, words in rules.items()
        if any(
            re.search(r"(?:^|[\s_（(【\d和与、/，,＋+&-])" + w, text)
            if w in ("数电", "模电") else w.casefold() in text
            for w in words.split()
        )
    ]
    role = next(
        (
            role
            for role, pattern in [
                ("答案", "参考答案|答案解析"),
                ("试卷", "真题|试卷|考试时间"),
                ("重点", "考试范围|考试重点|复习重点"),
                ("视频", "字幕时间轴"),
                ("课件", "课件|幻灯片"),
                ("教材", "教材|教科书|第.章"),
            ]
            if re.search(pattern, text)
        ),
        "课件" if path.suffix.lower() == ".pptx" else "笔记/其他",
    )
    if school:
        return ("".join(school[0]) if len(set(school)) == 1 else "待确认"), role
    return (matched[0] if len(matched) == 1 else "待确认"), role


def files(root):
    if (
        root.is_symlink()
        or not root.is_dir()
        or root.resolve() in (Path.home(), Path(root.resolve().anchor))
    ):
        raise ValueError("请选择具体资料目录，不要选主目录或链接")

    def failed(error):
        raise error

    for parent, dirs, names in os.walk(root, onerror=failed):
        dirs[:] = sorted(
            d
            for d in dirs
            if not d.startswith(".")
            and d not in ("node_modules", "__pycache__")
            and not (Path(parent) / d).is_symlink()
        )
        # Keep a useful canonical name if a copy appears first in directory order.
        for name in sorted(
            names,
            key=lambda n: (
                bool(re.search(r"副本|拷贝|\bcopy\b|[(（]\d+[)）]\.", n, re.I)),
                n,
            ),
        ):
            if not name.startswith((".", "~$")):
                yield Path(parent) / name


def scan(a):
    rules = SUBJECTS.copy()
    for rule in a.subject:
        name, _, words = rule.partition("=")
        if not name.strip() or not words.strip():
            raise ValueError("--subject 格式为 课程名=关键词1 关键词2")
        rules[name] = words
    rows, seen = [], {}
    for path in files(a.folder):
        item = dict(path=path.relative_to(a.folder).as_posix())
        rows.append(item)
        try:
            if path.is_symlink() or path.resolve() != a.folder.resolve() / item["path"]:
                raise ValueError("跳过链接")
            ext = path.suffix.lower()
            if ext in (
                ".mp4",
                ".mov",
                ".webm",
                ".mkv",
                ".mp3",
                ".m4a",
                ".wav",
                ".bcc",
                ".srt",
                ".vtt",
            ):
                if not path.is_file():
                    raise ValueError("跳过非普通文件")
                sample_text = ""
                if ext in (".srt", ".vtt", ".bcc") and path.stat().st_size <= 8 * 1024**2:
                    try:
                        sample_text = path.read_text(encoding="utf-8-sig", errors="ignore")[:6000]
                    except OSError:
                        sample_text = ""
                subject, _ = classify(path, sample_text, rules)
                with path.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                if digest in seen:
                    item.update(duplicate_of=seen[digest])
                else:
                    entry = dict(
                        subject=subject,
                        role="字幕" if ext in (".srt", ".vtt", ".bcc") else "音视频/字幕",
                        sha256=digest,
                    )
                    if not sample_text:
                        entry["review"] = ["仅按文件名识别，选中后再解析"]
                    item.update(entry)
                    seen[digest] = item["path"]
                continue
            _validate_sources([path])
            with path.open("rb") as f:
                key = hashlib.file_digest(f, "sha256").hexdigest()
            if key in seen:
                item.update(duplicate_of=seen[key])
                continue
            print("读取", item["path"], file=sys.stderr, flush=True)
            ledger = ingest([path], render_native_shapes=False)
            body = "\n".join(
                u.raw for u in ledger.units if u.state in ("ok", "review") and u.raw
            )
            subject, role = classify(path, body, rules)
            item.update(subject=subject, role=role, sample=body[:130], sha256=key)
            issues = [
                u.location for u in ledger.units if u.state in ("failed", "empty")
            ]
            if issues or not body.strip():
                item.update(
                    review=issues[:10] or ["无可检索文字，请核对原件或按章指定页码"]
                )
            seen[key] = item["path"]
        except Exception as exc:
            item.update(error=str(exc)[:180] or type(exc).__name__)
    return dict(files=rows, total=len(rows), unique_readable=len(seen))


TIMECODE = re.compile(r"^\[(\d{2,3}:\d{2}:\d{2})\](?:\([^)]*\))?\s*")


def evidence_rank(hit, topic):
    # Among comparable hits prefer definitions to opening remarks and short headings.
    text = TIMECODE.sub("", hit["excerpt"]).strip()
    intro = bool(
        re.search(
            r"^(?:大家好|欢迎|今天|接下来|本节课|这节课|下面).{0,16}(?:学习|介绍|来讲|复习|了解)",
            text,
        )
    )
    definition = bool(
        re.search(
            r"定义|是指|表示|称为|等于|意味着|如果|当且仅当|因此|因为|[=＝]", text
        )
    )
    return (
        topic.casefold() not in text.casefold(),
        hit["state"] != "ok",
        intro and not definition,
        len(text) < 8,
        not definition,
    )


_SCOPE_NOTE = re.compile(r"不考(?!虑)|不要求计算|不在考试范围|只考(?:选择|判断|概念)")


def _scope_notes(units, topics):
    """Flag scope wording independently of retrieval rank. Never exclude a topic."""
    for u in units:
        if not _SCOPE_NOTE.search(u.raw):
            continue
        for line in re.split(r"[。！？；\n]", u.raw):
            match = _SCOPE_NOTE.search(line)
            if not match:
                continue
            excerpt = line[max(0, match.start() - 48):match.end() + 48].strip()
            for topic in topics:
                if topic.casefold() in excerpt.casefold():
                    yield dict(topic=topic, file=u.file, location=u.location,
                               unit=u.id, excerpt=excerpt)


def focus(a):
    if not 1 <= len(a.topic) <= 40:
        raise ValueError("每批处理 1–40 个重点")
    ledger = ingest(a.sources, pages=a.pages)
    # Search per source so a long textbook cannot displace shorter papers.
    sources = defaultdict(list)
    toc = set()
    for unit in ledger.units:
        if re.search(r"(?:(?:[.·…][ \t]*){5}|(?:…[ \t]*){2})\d+[ \t]*$", unit.raw):
            toc.add((unit.sha256, unit.location))
        sources[unit.sha256].append(unit)
    groups = []
    for topic in dict.fromkeys(a.topic):
        selected = []
        for digest, units in sources.items():
            body = [u for u in units if (digest, u.location) not in toc]
            if not body:
                continue
            subset = ledger.model_copy(update={"units": body})
            hits = search(subset, topic, limit=4)["hits"]
            if not hits:
                continue
            hit = min(hits, key=lambda h: evidence_rank(h, topic))
            # A small table label often ranks above the textbook definition on its page.
            for u in body:
                if (
                    u.location != hit["location"]
                    or u.kind != "text"
                    or len(u.raw) <= len(hit["excerpt"])
                ):
                    continue
                pos = u.raw.casefold().find(topic.casefold())
                if pos >= 0:
                    hit.update(
                        unit=u.id,
                        excerpt=u.raw[max(0, pos - 60) : pos + 180],
                        state=u.state,
                        conflict=any(u.id in c["units"] for c in ledger.conflicts),
                    )
                    break
            timecode = TIMECODE.match(hit["excerpt"])
            selected.append(
                dict(
                    timestamp=timecode[1] if timecode else None,
                    literal=topic.casefold() in hit["excerpt"].casefold(),
                    **{
                        k: hit[k]
                        for k in (
                            "file",
                            "unit",
                            "location",
                            "section",
                            "excerpt",
                            "state",
                            "conflict",
                        )
                    },
                )
            )
        ranked = sorted(selected, key=lambda h: (not h["literal"], h["state"] != "ok"))
        groups.append(
            dict(
                topic=topic,
                evidence=ranked[:6],
                omitted=max(0, len(ranked) - 6),
                status="待核对"
                if any(h["literal"] for h in ranked)
                else "未找到直接证据",
            )
        )
    issues = [
        dict(file=u.file, location=u.location, state=u.state)
        for u in ledger.units
        if u.state in ("failed", "empty")
    ]
    missing = [g["topic"] for g in groups if g["status"] == "未找到直接证据"]
    notes = []
    omitted = 0
    for note in _scope_notes(ledger.units, [g["topic"] for g in groups]):
        if len(notes) < 10:
            notes.append(note)
        else:
            omitted += 1
    if a.out:
        lines = ["# 讲义来源核对单", "", "仅供核对。命中关键词不代表已经讲解或核实。"]
        lines += ["", f"本批核对 {len(groups)} 项，未找到直接证据 {len(missing)} 项。"]
        if missing:
            lines += ["", "## 优先补查"] + ["- " + escape(t) for t in missing]
        if notes:
            lines += ["", "## 考试范围提示", "请核对原文和题型，勿据此整项删题。"]
            for note in notes:
                text = escape(note["excerpt"]).replace("[", "［").replace("]", "］")
                lines.append(f"- {escape(note['topic'])} · {note['file']} · {note['location']} · {text}")
            if omitted:
                lines.append(f"另有 {omitted} 条提示，请缩小范围复核。")
        for group in groups:
            lines += ["", "## " + group["topic"] + " · " + group["status"]]
            for h in group["evidence"]:
                lines.append(
                    "- "
                    + h["file"]
                    + " · "
                    + h["location"]
                    + " · "
                    + (h["timestamp"] + " · " if h["timestamp"] else "")
                    + h["unit"]
                    + ("（相关候选）" if not h["literal"] else "")
                )
                excerpt = TIMECODE.sub("", h["excerpt"]).replace("\n", " ")[:120]
                # Plain-text preview, with no embedded Markdown links or images.
                lines.append(
                    "  > " + escape(excerpt).replace("[", "［").replace("]", "］")
                )
        lines += (
            ["", "## 缺页或读取异常"]
            + (["未发现读取异常。"] if not issues else [])
            + [f"- {r['file']} {r['location']} {r['state']}" for r in issues]
        )
        with new_file(a.out) as tmp:
            tmp.write_text("\n".join(lines) + "\n", encoding="utf8")
    relevant = {h["unit"] for g in groups for h in g["evidence"]}
    return dict(
        topics=groups,
        missing_topics=missing,
        scope_notes=notes,
        scope_notes_omitted=omitted,
        issues=issues,
        units=len(ledger.units),
        skipped_toc_locations=len(toc),
        conflicts=[c for c in ledger.conflicts if relevant.intersection(c["units"])],
    )


def review_lesson(pack, ledger, report):
    """Structural feedback only; mathematical and source validation remain in audit.check."""
    units = {u.id: u for u in ledger.units}
    feedback = []
    for topic in pack.topics:
        sources = [units[r.unit] for r in topic.refs if r.unit in units]
        kinds = {b.kind for b in topic.blocks}
        gaps = []
        if not topic.scaffold and not kinds.intersection(
            {"concept", "paragraph", "pattern"}
        ):
            gaps.append("先解释问题和前置概念")
        if not kinds.intersection(
            {
                "example",
                "experiment",
                "case_study",
                "comparison",
                "code",
                "pattern",
                "error_clinic",
            }
        ):
            gaps.append("缺少具体应用、例题或对照")
        if any(b.kind == "formula" and not b.explanation for b in topic.blocks):
            gaps.append("核对公式符号和适用条件")
        if any(b.kind == "example" and len(b.steps) < 2 for b in topic.blocks):
            gaps.append("检查例题是否跳步")
        if not any(q.topic == topic.topic for q in pack.drills + pack.exam):
            gaps.append("核对是否有可独立完成的自测")
        feedback.append(
            dict(
                topic=topic.topic,
                references=[dict(file=u.file, location=u.location) for u in sources],
                sources=len({u.sha256 for u in sources}),
                review=gaps,
            )
        )
        if gaps:
            report["warnings"].append(topic.topic + " 精讲复核：" + "；".join(gaps))
    report["coverage"]["lesson_review"] = feedback


def brief(inventory):
    """Keep long mixed folders out of small model contexts without losing counts."""
    courses = defaultdict(list)
    duplicates, unreadable, review, hints = [], [], [], []
    for row in inventory["files"]:
        name = row["path"]
        if row.get("duplicate_of"):
            duplicates.append([name, row["duplicate_of"]])
        elif "error" in row:
            unreadable.append([name, row["error"]])
        else:
            courses[row["subject"]].append([name, row["role"]])
            if row["subject"] == "待确认" and row.get("sample"):
                hints.append([name, " ".join(row["sample"].split())[:32]])
            if row.get("review"):
                review.append([name, row["review"][:2]])

    def sample(rows, limit):
        return dict(
            total=len(rows), items=rows[:limit], omitted=max(0, len(rows) - limit)
        )

    return dict(
        total=inventory["total"],
        courses={k: sample(v, 10) for k, v in courses.items()},
        duplicates=sample(duplicates, 10),
        hints=sample(hints, 10),
        unreadable=sample(unreadable, 10),
        review=sample(review, 10),
    )
