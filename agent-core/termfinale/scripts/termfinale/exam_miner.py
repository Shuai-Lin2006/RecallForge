"""Empirical Past-Paper Frequency × Prerequisite-DAG Topology Miner.

Given past exam papers (PDF/DOCX/TXT/MD) and optional lecture sources, segments
historical exam questions, maps them to syllabus topics, combines empirical exam
frequency with NetworkX prerequisite fan-out / PageRank structural importance,
and generates Pareto 80/20 high-yield rankings plus 3 score-tier study plans.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

import networkx as nx

from .documents import ingest
from .profile_model import Course, Evidence, Request
from .retrieval import search, tokens

_QUESTION = re.compile(
    r"^[ \t]*(?:[一二三四五六七八九十]+[、.．]|第\s*\d+\s*题|\d{1,3}\s*(?:[.．](?!\d)|[、)])|(?:Problem|Question)\s+\d+)",
    re.I | re.M,
)
_POINTS_RE = re.compile(
    r"[（(]\s*(\d+(?:\.\d+)?)\s*分\s*[）)]|(?<![\d.])(\d+(?:\.\d+)?)\s*(?:pts?|points?)\b",
    re.I,
)
_STOP_TOKS = {
    "的", "了", "在", "是", "和", "与", "及", "对", "为", "以", "中", "上", "下",
    "求", "解", "计算", "证明", "分析", "试", "已知", "若", "设", "某", "下列",
    "the", "and", "for", "with", "that", "from", "find", "show", "prove",
}


def _segment_questions(raw: str) -> list[str]:
    starts = [m.start() for m in _QUESTION.finditer(raw)]
    if not starts:
        return [raw.strip()] if raw.strip() else []
    # Do not drop a short but complete question, or score a preamble as a question.
    return [raw[i:j].strip() for i,j in zip(starts,starts[1:]+[len(raw)])]


def _extract_points(text: str) -> float | None:
    match = _POINTS_RE.search(text)
    if not match:
        return None
    value = float(match.group(1) or match.group(2))
    if not math.isfinite(value) or not 0 < value <= 6000:
        raise ValueError("题目分值超出支持范围，请核对原卷")
    return value


def _topic_lexicon(course: Course, lecture_ledger: Any | None) -> dict[str, Counter[str]]:
    """Build weighted token profiles for each topic from syllabus + lecture snippets."""
    profiles: dict[str, Counter[str]] = {}
    for t in course.topics:
        counts: Counter[str] = Counter()
        for tok in tokens(t.name):
            if tok not in _STOP_TOKS:
                counts[tok] += 3
        for ev in t.evidence:
            if ev.origin == "真题挖掘":
                continue  # Never use our previous output to score the next paper.
            for tok in tokens(ev.locator):
                if tok not in _STOP_TOKS:
                    counts[tok] += 1
        if lecture_ledger is not None:
            hits = search(lecture_ledger, t.name, limit=4).get("hits", [])
            for h in hits:
                if h.get("state") != "ok":
                    continue
                for tok in tokens(h.get("excerpt") or ""):
                    if tok not in _STOP_TOKS and len(tok) >= 2:
                        counts[tok] += 1
        profiles[t.name] = counts
    return profiles


def _score_question_to_topics(
    q_text: str,
    topic_profiles: dict[str, Counter[str]],
    idf: dict[str, float],
) -> list[tuple[str, float]]:
    q_toks = [tok for tok in tokens(q_text) if tok not in _STOP_TOKS]
    if not q_toks:
        return []
    q_set = set(q_toks)
    normalized = unicodedata.normalize("NFKC", q_text).lower()
    scored: list[tuple[str, float]] = []
    for topic, prof in topic_profiles.items():
        if not prof:
            continue
        # Direct substring boost for exact topic name mention
        name = unicodedata.normalize("NFKC", topic).lower()
        direct_hit = name in normalized
        if direct_hit and name.isascii():
            direct_hit = re.search(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", normalized) is not None
        direct = 4.0 if direct_hit else 0.0
        overlap = math.fsum(idf.get(tok, 1.0) * math.log1p(prof[tok]) for tok in q_set if tok in prof)
        denom = math.sqrt(sum(v * v for v in prof.values())) + 1.5
        score = direct + overlap / denom
        if score > 0.18:
            scored.append((topic, score))
    scored.sort(key=lambda x: -x[1])
    return scored


def _pure_pagerank(g: nx.DiGraph, alpha: float = 0.82, max_iter: int = 100) -> dict[str, float]:
    """Dependency-free exact power-iteration PageRank (no SciPy required)."""
    nodes = list(g.nodes())
    n = len(nodes)
    if n == 0:
        return {}
    rank = {u: 1.0 / n for u in nodes}
    out_deg = {u: g.out_degree(u) for u in nodes}
    for _ in range(max_iter):
        dangling = sum(rank[u] for u in nodes if out_deg[u] == 0)
        new_rank: dict[str, float] = {}
        diff = 0.0
        for v in nodes:
            in_sum = sum(rank[u] / out_deg[u] for u in g.predecessors(v) if out_deg[u] > 0)
            val = (1.0 - alpha) / n + alpha * (in_sum + dangling / n)
            diff += abs(val - rank[v])
            new_rank[v] = val
        rank = new_rank
        if diff < 1e-9:
            break
    return rank


def mine_past_exams(
    req: Request,
    past_paper_paths: list[Path],
    lecture_paths: list[Path] | None = None,
    course_name: str | None = None,
) -> dict[str, Any]:
    """Mine empirical exam frequencies from past papers and fuse with DAG topology."""
    if not past_paper_paths:
        raise ValueError("至少需要一份历年真题或模拟卷文件")
    if not course_name and len(req.courses) != 1:
        raise ValueError("多门课程请用 --course 指定真题所属课程")
    course = (
        next((c for c in req.courses if c.name == course_name), None)
        if course_name
        else req.courses[0]
    )
    if course is None:
        raise ValueError(f"未找到课程：{course_name}")
    if not course.topics:
        raise ValueError(f"课程 {course.name} 未定义任何考点")

    graph = nx.DiGraph()
    for topic in course.topics:
        graph.add_node(topic.name)
        graph.add_edges_from((parent, topic.name) for parent in topic.prerequisites)
    paused = {t.name for t in course.topics if any(e.signal == "排除" for e in t.evidence)}
    for name in list(paused):
        paused.update(nx.descendants(graph,name))
    course = course.model_copy(update={"topics":[t for t in course.topics if t.name not in paused]})
    if not course.topics:
        raise ValueError("当前课程没有可纳入分析的考点，请先核实排除项和先修范围")
    paper_ledger = ingest(past_paper_paths)
    lecture_ledger = ingest(lecture_paths) if lecture_paths else None
    topic_profiles = _topic_lexicon(course, lecture_ledger)

    # Compute IDF across topic profiles
    n_topics = len(topic_profiles)
    df: Counter[str] = Counter()
    for prof in topic_profiles.values():
        for tok in prof:
            df[tok] += 1
    idf = {tok: math.log((n_topics + 1.0) / (cnt + 0.5)) + 1.0 for tok, cnt in df.items()}

    # Segment and match every question in past papers
    topic_hits: Counter[str] = Counter()
    topic_points: Counter[str] = Counter()
    topic_sources: dict[str, set[str]] = {t.name: set() for t in course.topics}
    matched_questions: list[dict[str, Any]] = []
    question_index = []
    total_questions = 0
    unscored = Counter()
    skipped = []
    files = [f for f in paper_ledger.files if not f.get("duplicate_of")]
    readable = set()
    for u in paper_ledger.units:
        if u.state == "failed" or "no_text_layer" in u.flags:
            skipped.append(u.id)
            continue
        if u.kind not in ("text", "table") or not u.raw.strip():
            continue
        if u.state != "ok":
            skipped.append(u.id)
            continue
        readable.add(u.sha256)
        for ordinal, seg in enumerate(_segment_questions(u.raw), 1):
            total_questions += 1
            pts = _extract_points(seg)
            matches = _score_question_to_topics(seg, topic_profiles, idf)
            record = dict(unit=u.id, segment=ordinal, points=pts, topics=[])
            question_index.append(record)
            if not matches:
                continue
            top_topic, top_score = matches[0]
            # Allow multi-topic credit if runner-up is close (>=70% of top score)
            assigned = [top_topic]
            if len(matches) > 1 and matches[1][1] >= 0.70 * top_score:
                assigned.append(matches[1][0])
            record["topics"] = assigned
            share = 1.0 / len(assigned)
            for tname in assigned:
                topic_hits[tname] += share
                if pts is None:
                    unscored[tname] += share
                else:
                    topic_points[tname] += pts * share
                topic_sources[tname].add(u.file)
            matched_questions.append(
                {
                    "file": u.file,
                    "unit": u.id,
                    "location": u.location,
                    "points": pts,
                    "topics": assigned,
                    "excerpt": seg[:80].replace("\n", " "),
                }
            )

    # Prerequisite DAG structural importance (PageRank on reversed prereq graph + downstream reach)
    g = nx.DiGraph()
    valid_names = {t.name for t in course.topics}
    for t in course.topics:
        g.add_node(t.name)
    for t in course.topics:
        for p in t.prerequisites:
            if p in valid_names and p != t.name:
                # Edge from downstream -> prerequisite so PageRank flows credit to foundational bottlenecks
                g.add_edge(t.name, p)
    pr = _pure_pagerank(g, alpha=0.82) if g.number_of_nodes() > 0 else {}
    # Downstream reach in forward prereq graph
    fg = g.reverse(copy=True)
    reach = {n: len(nx.descendants(fg, n)) for n in g.nodes()}

    # Use one consistent basis across topics. Do not fabricate marks for unscored items.
    use_points = not unscored and bool(topic_points)
    weights = topic_points if use_points else topic_hits
    total_pts = sum(weights.values())
    total_topo = sum(pr.get(t.name, 0.0) + 0.15 * reach.get(t.name, 0) for t in course.topics) or 1.0

    rankings: list[dict[str, Any]] = []
    for t in course.topics:
        exam_share = weights[t.name] / total_pts if total_pts else 0.0
        raw_topo = pr.get(t.name, 0.0) + 0.15 * reach.get(t.name, 0)
        topo_share = raw_topo / total_topo
        composite = 0.68 * exam_share + 0.32 * topo_share if total_pts else topo_share
        rankings.append(
            {
                "topic": t.name,
                "exam_hits": round(topic_hits[t.name], 2),
                "exam_points": topic_points[t.name],
                "unscored_hits": unscored[t.name],
                "exam_share": round(exam_share, 4),
                "downstream_reach": reach.get(t.name, 0),
                "pagerank": round(pr.get(t.name, 0.0), 4),
                "topo_share": round(topo_share, 4),
                "composite_weight": round(composite, 4),
                "sources": sorted(topic_sources[t.name]),
                "prerequisites": list(t.prerequisites),
            }
        )
    rankings.sort(key=lambda r: (-r["composite_weight"], -r["exam_points"], r["topic"]))

    # Pareto 80/20 extraction
    pareto_topics: list[str] = []
    cum = 0.0
    for row in rankings:
        pareto_topics.append(row["topic"])
        cum += row["composite_weight"]
        if cum >= 0.70:
            break

    # Build 3 goal-tier investment plans with prerequisite closure
    prereq_map = {t.name: list(t.prerequisites) for t in course.topics}

    def _closure(seed: list[str]) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()

        def dfs(n: str):
            if n in seen or n not in valid_names:
                return
            seen.add(n)
            for p in prereq_map.get(n, []):
                dfs(p)
            out.append(n)

        for s in seed:
            dfs(s)
        return out

    def _pick_until(threshold: float) -> list[str]:
        picked: list[str] = []
        acc = 0.0
        for row in rankings:
            picked.append(row["topic"])
            acc += row["composite_weight"]
            if acc >= threshold:
                break
        return _closure(picked)

    tier_plans = {
        "pass_60": {
            "label": "保及格 (60+)",
            "target_coverage": 0.65,
            "topics": _pick_until(0.65),
        },
        "good_85": {
            "label": "冲优良 (85+)",
            "target_coverage": 0.88,
            "topics": _pick_until(0.88),
        },
        "top_95": {
            "label": "冲满绩 (95+)",
            "target_coverage": 1.0,
            "topics": _closure([r["topic"] for r in rankings]),
        },
    }

    unreadable = [f["name"] for f in files if f["sha256"] not in readable]
    warnings = [f["error"] for f in files if f.get("error")]
    if skipped or unreadable:
        warnings.append("存在未核对、缺失或无法解析的试卷片段，请核对原件后再写入画像")
    if unscored:
        warnings.append("部分匹配题没有标注分值，按命中题量计算权重，分值栏仅统计已知分数")
    if not matched_questions:
        warnings.append("没有可靠匹配，排名仅反映先修关系")
    return {
        "ok": True,
        "course": course.name,
        "papers_analyzed": [f["name"] for f in files if f["sha256"] in readable],
        "unreadable_papers": unreadable,
        "skipped_units": skipped,
        "paused_topics": sorted(paused),
        "warnings": warnings,
        "weight_basis": "points" if use_points else "hits" if total_pts else "topology",
        "can_apply": bool(matched_questions) and not (skipped or unreadable),
        "questions_segmented": total_questions,
        "questions_matched": len(matched_questions),
        "pareto_core": {
            "topics": pareto_topics,
            "topic_ratio": round(len(pareto_topics) / max(1, len(rankings)), 3),
            "weight_covered": round(min(1.0, cum), 4),
        },
        "rankings": rankings,
        "tier_plans": tier_plans,
        "sample_matches": matched_questions[:15],
        "question_index": question_index,
    }


def apply_mined_signals(req: Request, mined: dict[str, Any]) -> Request:
    """Attach empirical '历年题' evidence signals to matching high-yield topics in profile."""
    updated = req.model_copy(deep=True)
    course = next((c for c in updated.courses if c.name == mined["course"]), None)
    if course is None:
        raise ValueError("真题分析与画像课程不一致")
    if not mined.get("can_apply"):
        raise ValueError("真题未匹配或部分材料需复核，请先运行不含 --apply 的 mine 查看警告")
    rank_map = {r["topic"]: r for r in mined["rankings"]}
    for t in course.topics:
        row = rank_map.get(t.name)
        if not row:
            continue
        # --apply replaces the machine-mined snapshot of the active topics only.
        t.evidence = [e for e in t.evidence if not (e.origin == "真题挖掘" and e.signal == "历年题")]
        if row["exam_hits"] <= 0:
            continue
        src = "、".join(row["sources"][:2])
        score = f"已知{row['exam_points']:g}分" if row["unscored_hits"] else f"{row['exam_points']:g}分"
        suffix = f" 命中{row['exam_hits']:g}次/{score}(综合权重{row['composite_weight']:.1%})"
        if len(src) + len(suffix) > 160:
            src = src[:159-len(suffix)] + "…"
        t.evidence.append(Evidence(origin="真题挖掘", signal="历年题", locator=src + suffix))
    return Request.model_validate(updated.model_dump())
