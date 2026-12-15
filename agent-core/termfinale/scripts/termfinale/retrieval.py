"""Bounded source discovery with 3-way Hybrid Lexical + Semantic Reciprocal Rank Fusion.

Hits are candidates, never substitute citations.
Combines:
  1. SQLite FTS5 BM25
  2. Optional BM25S sparse retriever (bm25s)
  3. Semantic channel: optional local Model2Vec dense cosine (when model2vec + local model
     provided via semantic_model or TERMFINALE_EMBED_MODEL) + zero-dep bilingual university
     phrase table for selected synonyms. No measured recall guarantee.
"""

from __future__ import annotations

import os
import re
import unicodedata
from collections import defaultdict
from contextlib import closing
from typing import Any

from .documents import Ledger

_WORDS = re.compile(r"[\u3400-\u9fff]+|[^\W_\u3400-\u9fff]+", re.UNICODE)

# Compact bilingual cross-disciplinary concept equivalence clusters for zero-dep paraphrase recall
_CONCEPT_CLUSTERS: tuple[tuple[str, ...], ...] = (
    ("边际效用", "额外满足", "多消费一单位", "marginal utility", "效用递减"),
    ("机会成本", "放弃的最大价值", "次优选择", "opportunity cost"),
    ("净现值", "npv", "折现现金流", "贴现", "资金时间价值"),
    ("内部收益率", "irr", "净现值为零", "折现率"),
    ("借贷记账", "会计分录", "有借必有贷", "试算平衡", "double entry"),
    ("需求价格弹性", "弹性系数", "price elasticity", "变动百分比"),
    ("正当防卫", "不法侵害", "防卫意图", "特殊防卫", "防卫过当"),
    ("违约责任", "继续履行", "损害赔偿", "违约金", "合同解除"),
    ("急性心肌梗死", "stemi", "肌钙蛋白", "st段抬高", "压榨样胸痛"),
    ("主动脉夹层", "撕裂样剧痛", "真假腔", "cta", "双上肢血压差"),
    ("导数", "变化率", "切线斜率", "derivative", "微分"),
    ("定积分", "曲边梯形面积", "原函数", "牛顿莱布尼茨", "integral"),
    ("特征值", "eigenvalue", "特征多项式", "特征向量", "对角化"),
    ("矩阵的秩", "极大线性无关组", "rank", "行阶梯"),
    ("基尔霍夫", "kvl", "kcl", "节点电压", "回路电流"),
    ("时间常数", "rc电路", "一阶响应", "暂态过程", "充电放电"),
    ("时间复杂度", "渐近上界", "大o", "递归树", "主定理"),
    ("动态规划", "最优子结构", "重叠子问题", "状态转移方程", "dp"),
    ("化学平衡", "勒夏特列", "平衡常数", "计量配平", "stoichiometry"),
    ("假设检验", "p值", "显著性水平", "拒绝原假设", "卡方检验", "t检验"),
    ("正态分布", "高斯分布", "标准差", "置信区间", "z分数"),
    ("热力学第二定律", "熵增", "不可逆过程", "卡诺循环", "entropy"),
    ("牛顿第二定律", "合外力", "加速度", "受力分析", "fbd"),
)

_MODEL2VEC_CACHE: dict[str, Any] = {}


def tokens(text):
    for word in _WORDS.findall(unicodedata.normalize("NFKC", text).lower()):
        if "\u3400" <= word[0] <= "\u9fff":
            if len(word) == 1:
                yield word
            else:
                for i in range(len(word) - 1):
                    yield word[i : i + 2]
        else:
            yield word


# Latin aliases can touch Chinese text, but DP must not match GDP.
_ALIAS = {
    phrase: re.compile(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])")
    for group in _CONCEPT_CLUSTERS
    for phrase in group if phrase.isascii()
}


def _find_phrase(low: str, phrase: str) -> int:
    pos = low.find(phrase)
    if pos < 0 or phrase not in _ALIAS:
        return pos
    match = _ALIAS[phrase].search(low)
    return match.start() if match else -1


def _concept_tags(text: str) -> set[int]:
    low = unicodedata.normalize("NFKC", text).lower()
    return {
        cid for cid, group in enumerate(_CONCEPT_CLUSTERS)
        if any(_find_phrase(low, phrase) >= 0 for phrase in group)
    }


def _ranks(units, terms):
    try:
        import sqlite3
    except ImportError:
        return None
    try:
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE VIRTUAL TABLE docs USING fts5(words,section)")
            db.executemany(
                "INSERT INTO docs(rowid,words,section) VALUES(?,?,?)",
                (
                    (
                        i,
                        " ".join(tokens(u.raw)),
                        " ".join(tokens(" ".join(u.detail.get("section", [])))),
                    )
                    for i, u in enumerate(units)
                    if u.raw
                ),
            )
            query = " OR ".join(f'"{t}"' for t in terms)
            return dict(
                db.execute(
                    "SELECT rowid,bm25(docs) FROM docs WHERE docs MATCH ?", (query,)
                )
            )
    except sqlite3.OperationalError as exc:
        if "no such module: fts5" in str(exc):
            return None
        raise


def _bm25s_ranks(units, terms):
    """Optional BM25S sparse ranking over the same bilingual token stream."""
    if not terms:
        return None
    try:
        import bm25s
    except ImportError:
        return None
    docs = []
    indices = []
    for i, u in enumerate(units):
        if not u.raw or u.state == "failed":
            continue
        sec = " ".join(u.detail.get("section", []))
        toks = list(tokens(f"{u.raw} {sec}"))
        if toks:
            docs.append(toks)
            indices.append(i)
    if not docs:
        return {}
    retriever = bm25s.BM25()
    retriever.index(docs, show_progress=False)
    k = min(len(docs), 64)
    res_ids, res_scores = retriever.retrieve([list(terms)], k=k, show_progress=False)
    scored: dict[int, float] = {}
    for pos, score in zip(res_ids[0], res_scores[0]):
        sval = float(score)
        if sval > 0:
            scored[indices[int(pos)]] = sval
    return scored


def _load_model2vec(model_ref: Any):
    if model_ref is None:
        return None
    if not isinstance(model_ref, (str, bytes)) and hasattr(model_ref, "encode"):
        return model_ref
    key = str(model_ref)
    if not os.path.isdir(key):
        return None
    if key in _MODEL2VEC_CACHE:
        return _MODEL2VEC_CACHE[key]
    try:
        from model2vec import StaticModel

        model = StaticModel.from_pretrained(key)
        _MODEL2VEC_CACHE[key] = model
        return model
    except Exception:
        return None


def _semantic_ranks(units, query: str, semantic_model: Any = None) -> tuple[dict[int, float] | None, str | None]:
    """Dense Model2Vec cosine (when local model provided) + zero-dep bilingual concept channel."""
    scores: dict[int, float] = defaultdict(float)
    mode: str | None = None

    # 1. Optional local Model2Vec dense cosine (MIT, ultra-fast CPU static embeddings)
    model_ref = semantic_model or os.environ.get("TERMFINALE_EMBED_MODEL")
    model = _load_model2vec(model_ref)
    if model is not None:
        texts = []
        indices = []
        for i, u in enumerate(units):
            if u.raw and u.state != "failed":
                texts.append(u.raw[:512])
                indices.append(i)
        if texts:
            try:
                import numpy as np

                q_vec = np.asarray(model.encode([query]), dtype=float)[0]
                d_vecs = np.asarray(model.encode(texts), dtype=float)
                q_norm = float(np.linalg.norm(q_vec)) or 1.0
                d_norms = np.linalg.norm(d_vecs, axis=1)
                d_norms = np.where(d_norms > 0, d_norms, 1.0)
                sims = (d_vecs @ q_vec) / (d_norms * q_norm)
                for idx, sim in zip(indices, sims):
                    if float(sim) > 0.20:
                        scores[idx] += float(sim)
                mode = "model2vec"
            except ImportError:
                # A host may provide a list-returning encoder without NumPy.
                import math
                q = model.encode([query])[0]
                for idx, vec in zip(indices, model.encode(texts)):
                    norm = math.hypot(*q) * math.hypot(*vec)
                    if norm and len(q) == len(vec):
                        sim = sum(x*y for x, y in zip(q, vec)) / norm
                        if sim > 0.20:
                            scores[idx] += sim
                mode = "model2vec"
            except Exception:
                pass

    # 2. Zero-dep bilingual academic concept expansion (handles zero-lexical-overlap paraphrases)
    q_tags = _concept_tags(query)
    if q_tags:
        for i, u in enumerate(units):
            if not u.raw or u.state == "failed":
                continue
            u_tags = _concept_tags(u.raw)
            shared = q_tags & u_tags
            if shared:
                scores[i] += 0.65 * len(shared) / len(q_tags)
        mode = f"{mode}+concept" if mode else "concept"

    return (dict(scores), mode) if scores else (None, mode)


def _fuse_ranks(fts_ranks, bm25_ranks, sem_ranks=None, sem_mode: str | None = None):
    """Reciprocal Rank Fusion (k=60) combining SQLite FTS5, BM25S, and Semantic channels."""
    channels = []
    if fts_ranks is not None:
        channels.append(("fts5", sorted(fts_ranks.items(), key=lambda kv: kv[1])))
    if bm25_ranks is not None:
        channels.append(("bm25s", sorted(bm25_ranks.items(), key=lambda kv: -kv[1])))
    if sem_ranks:
        channels.append((sem_mode or "semantic", sorted(sem_ranks.items(), key=lambda kv: -kv[1])))

    if not channels:
        return None, "substring"
    if len(channels) == 1:
        name, ranked = channels[0]
        if name == "fts5":
            return fts_ranks, "substring+fts5"
        return {i: -s for i, s in ranked}, f"substring+{name}"

    # Lower sort key is better (negative RRF score)
    scores: dict[int, float] = defaultdict(float)
    for _, ranked in channels:
        for rank, (idx, _) in enumerate(ranked, 1):
            scores[idx] += 1.0 / (60.0 + rank)
    engine = "substring+" + "+".join(name for name, _ in channels) + "_rrf"
    return {i: -s for i, s in scores.items()}, engine


def search(
    ledger: Ledger,
    query: str,
    limit: int = 6,
    *,
    layout_only: bool = False,
    semantic_model: Any = None,
) -> dict:
    if layout_only:
        selected = [u for u in ledger.units if u.method == "opendataloader"]
        if not selected:
            raise ValueError("没有可检索的版面片段，请确认 ingest --layout 的结果")
        ledger = ledger.model_copy(update={"units": selected})
    query = unicodedata.normalize("NFKC", query.strip()).lower()
    if not 1 <= len(query) <= 120 or not 1 <= limit <= 20:
        raise ValueError("检索词 1–120 字，返回 1–20 个位置")
    clauses = [c for c in query.split() if c]
    terms = list(dict.fromkeys(tokens(query)))
    fts_ranks = _ranks(ledger.units, terms) if terms else None
    bm25_ranks = _bm25s_ranks(ledger.units, terms) if terms else None
    sem_ranks, sem_mode = _semantic_ranks(ledger.units, query, semantic_model=semantic_model)
    ranks, engine = _fuse_ranks(fts_ranks, bm25_ranks, sem_ranks, sem_mode)
    candidates = []
    assets = defaultdict(list)
    neighbors = defaultdict(list)
    conflicts = {uid for c in ledger.conflicts for uid in c["units"]}
    for a in ledger.assets:
        assets[a.source_sha256, a.source_location].append(a.id)
    for i, u in enumerate(ledger.units):
        where = u.sha256, u.location
        neighbors[where].append(u.id)
        if not u.raw or u.state == "failed":
            continue
        body = unicodedata.normalize("NFKC", u.raw).lower()
        offset = _find_phrase(body, query)
        exact = offset >= 0
        all_clauses = False
        if not exact:
            if ranks is None or i not in ranks:
                continue
            if len(clauses) >= 2:
                clause_pos = [_find_phrase(body, c) for c in clauses]
                if all(p >= 0 for p in clause_pos):
                    all_clauses = True
                    offset = min(clause_pos)
            if not all_clauses:
                offset = min((pos for t in terms if (pos := _find_phrase(body, t)) >= 0), default=0)
        tier = 0 if exact else (1 if all_clauses else 2)
        candidates.append((tier, (ranks or {}).get(i, 0.0), i, offset))
    hits = []
    seen = set()
    for tier, _, i, offset in sorted(candidates):
        u = ledger.units[i]
        where = u.sha256, u.location
        if where in seen:
            continue
        seen.add(where)
        match_kind = "substring"
        if tier > 0:
            body = unicodedata.normalize("NFKC", u.raw).lower()
            has_lex = any(_find_phrase(body, t) >= 0 for t in terms)
            if has_lex:
                match_kind = "tokens"
            elif shared := _concept_tags(query) & _concept_tags(u.raw):
                match_kind = "concept"
                offset = min(
                    (pos for cid in shared for phrase in _CONCEPT_CLUSTERS[cid]
                     if (pos := _find_phrase(body, phrase)) >= 0),
                    default=offset,
                )
            elif sem_ranks and i in sem_ranks:
                match_kind = "dense"
            else:
                match_kind = "section"
        hits.append(
            dict(
                unit=u.id,
                file=u.file,
                sha256=u.sha256,
                location=u.location,
                kind=u.kind,
                method=u.method,
                section=u.detail.get("section", []),
                layout_bbox=u.detail.get("bbox")
                if u.method == "opendataloader"
                else None,
                layout_order=u.detail.get("order"),
                state=u.state,
                flags=u.flags,
                conflict=u.id in conflicts,
                match=match_kind,
                excerpt=u.raw[max(0, offset - 75) : offset + 165],
                same_location_units=neighbors[where][:24],
                same_location_assets=assets[where][:12],
            )
        )
        if len(hits) == limit:
            break
    return dict(query=query, engine=engine, hits=hits)
