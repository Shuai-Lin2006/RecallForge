"""Independent gates for alignment, multimodal asset fidelity, and honest verification.

Supports both legacy G1/G1.1 Draft and G1.2/RC1 universal CoursePack seamlessly.
Distinguishes strictly between:
- verified: independently recomputed by a deterministic solver
- key_checked: author-supplied objective key (syntax/range checked, auto-gradable, NOT proved)
- manual: open-ended item requiring human grading
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any
from .assessment import bind_prompt, check_constraints, compare, task_digest
from .course_map import build_map, practice_order
from .contracts import ContentInput, CoursePack, Draft, ensure_course_pack
from .diagrams import compile_diagram
from .documents import Ledger
from .visuals import check_prompt, inspect_visuals
from .engine import plan
from .math_format import to_typst_math
from .profile_model import Request
from .verifiers import verify_assessment

FILLER = re.compile(
    r"作为(?:一名|一个)?(?:人工智能|AI|语言模型|学习助手|复习助手)"
    r"|^(?:仅供参考|无法保证|我不能回答|请自行查阅|不构成.{0,6}建议|不对.{0,8}负责|恕我无法)[。！! ]*$"
    r"|希望(?:以上|这[份些]).{0,10}对(?:你|您)有所帮助"
    r"|让我们一起来(?:学习|探索|看看)"
    r"|祝(?:你|您)(?:考试顺利|取得好成绩|期末顺利|复习顺利)"
    r"|本(?:工具|系统|插件)仅(?:提供|作)"
)
_WS_NORM = re.compile(r"\s+")
_TRIVIAL_STRIP = re.compile(r"[\s\W_]+", re.UNICODE)


# Only fold OCR/font variants. Whole-string NFKC conflates x², x₂ and x2.
_FONT_VARIANT = re.compile(r"[\u2f00-\u2fd5\uff01-\uff5e\U0001d400-\U0001d7ff]")


def _norm_quote_text(text: str) -> str:
    normalized = _FONT_VARIANT.sub(lambda m: unicodedata.normalize("NFKC", m[0]), text)
    return (
        normalized.replace("⩽", "<=")
        .replace("⩾", ">=")
        .replace("≤", "<=")
        .replace("≥", ">=")
        .replace("−", "-")
    )


def _quote_matches(quote: str, raw: str) -> bool:
    if quote in raw:
        return True
    q_text = _norm_quote_text(quote)
    r_text = _norm_quote_text(raw)
    if q_text in r_text:
        return True
    q_norm = _WS_NORM.sub(" ", q_text.strip())
    r_norm = _WS_NORM.sub(" ", r_text)
    if q_norm and q_norm in r_norm:
        return True
    # Chinese PDFs wrap lines mid-word (e.g. "决策\n者"), where no space exists in source
    if re.search(r"[\u4e00-\u9fff]", q_text):
        q_cjk = _WS_NORM.sub("", q_text)
        r_cjk = _WS_NORM.sub("", r_text)
        if len(q_cjk) >= 4 and q_cjk in r_cjk:
            return True
    return False


def _check_evidence_ref(
    ref,
    topic_name: str,
    units: dict,
    assets: dict,
    source: Ledger,
    errors: list[str],
    cited: set[str],
    referenced_assets: set[str],
):
    u = units.get(ref.unit)
    if not u or u.state in ("empty", "failed"):
        errors.append(f"{topic_name} 原文定位失败 {ref.unit}")
        return
    if ref.quote is not None:
        meaningful = _TRIVIAL_STRIP.sub("", ref.quote)
        if (
            len(ref.quote.strip()) < 3
            or len(meaningful) < 3
            or not _quote_matches(ref.quote, u.raw)
        ):
            errors.append(f"{topic_name} 原文定位失败 {ref.unit}")
            return
    if ref.asset_id is not None:
        if ref.asset_id not in assets:
            errors.append(f"{topic_name} 引用了未知图片资产 {ref.asset_id}")
            return
        asset = assets[ref.asset_id]
        if (asset.source_sha256, asset.source_location) != (u.sha256, u.location):
            errors.append(f"{topic_name} 图片与引用原页不符")
            return
        if u.asset_id and u.asset_id != ref.asset_id:
            errors.append(f"{topic_name} 同页图片错配：{ref.unit} 对应 {u.asset_id}，不能绑定 {ref.asset_id}")
            return
        referenced_assets.add(ref.asset_id)
    if ref.crop is not None:
        x0, y0, x1, y1 = ref.crop
        if not (
            0 <= x0 < x1 <= 1
            and 0 <= y0 < y1 <= 1
            and u.method == "pdfplumber"
            and u.location.startswith("P")
        ):
            errors.append(topic_name + " 原页图框错误")
    if (u.state == "review" or "ocr_unverified" in u.flags) and (
        not ref.visual_note or len(ref.visual_note) < 6
    ):
        errors.append(f"{topic_name} 需看原页并记录核对结果")
        return
    if any(ref.unit in c["units"] for c in source.conflicts):
        errors.append(f"{topic_name} 涉及冲突片段，请更换证据或分别核实来源")
    cited.add(topic_name)
    if topic_name not in u.topics:
        u.topics.append(topic_name)


# Flag content at the authored field, before PDF, HTML or Anki rendering.
_BROKEN_TEXT = re.compile(
    r"\ufffd|\(cid:\d+\)|(?:锟斤拷){2,}|(?:[ÃÂâäåæçèé][\x80-\xbf]){3,}"
    r"|[\ud800-\udfff]"
)
_PLACEHOLDER = re.compile(
    r"(?:待补充|待填写|答案略|解析略|此处填写(?:答案|正文)|在此写完整讲解|"
    r"替换为真实ID|替换为原文连续片段|TODO|TBD|lorem ipsum)[。.!！…\s]*", re.I
)
_GENERIC = re.compile(
    r"(?:(?:本(?:节|章|知识点|考点)|这(?:部分|个知识点))?(?:非常重要|十分重要|是考试重点)"
    r"|(?:请|大家|同学们|需要|要|务必|一定要){0,3}(?:认真复习|重点掌握|多做练习|多加练习|"
    r"灵活运用|熟练掌握|牢牢记住|理解并掌握))[，、。！!\s]*"
)


def _only_generic(text):
    phrases = [s.strip() for s in re.split(r"[。！!，、；,]+", text) if s.strip()]
    return bool(phrases) and all(_GENERIC.fullmatch(s) for s in phrases)


def _review_writing(pack, errors, warnings):
    seen = {}
    counts = []

    def scan(value, path):
        if isinstance(value, dict):
            for key, item in value.items():
                # Verifier inputs and source excerpts are data, not authored answers.
                if key not in ("verification", "refs", "anchors", "source"):
                    scan(item, f"{path}.{key}")
        elif isinstance(value, list):
            for i, item in enumerate(value):
                scan(item, f"{path}[{i}]")
        elif isinstance(value, str):
            text = value.strip()
            if _BROKEN_TEXT.search(text):
                errors.append(f"{path} 疑似乱码或缺字，请回看原文修复")
            elif _PLACEHOLDER.fullmatch(text) or (not text and path.endswith((".text", ".body", ".prompt", ".answer"))):
                errors.append(f"{path} 内容为空或仍是占位符，请补全")
            elif path.endswith((".text", ".body", ".answer")) and _only_generic(text):
                errors.append(f"{path} 只有笼统的复习建议，请写明具体知识或解题依据")

    scan(pack.model_dump(mode="python", exclude_none=True), "pack")
    for i, tm in enumerate(pack.topics):
        for j, block in enumerate(tm.blocks):
            if block.kind not in ("paragraph", "concept"):
                continue
            text = block.text if block.kind == "paragraph" else block.body
            key = _WS_NORM.sub("", text)
            if len(key) >= 40:
                loc = f"topics[{i}].blocks[{j}]"
                if key in seen:
                    warnings.append(f"{loc} 与 {seen[key]} 正文重复，请核对是否遗漏讲解")
                seen.setdefault(key, loc)
        if len(tm.blocks) == 1 and tm.blocks[0].kind == "paragraph" and len(tm.blocks[0].text.strip()) < 40:
            warnings.append(f"{tm.topic} 仅有一段短文，若目标是详讲请补充依据、应用或反例")
        counts.append(dict(topic=tm.topic, blocks=len(tm.blocks),
                           examples=sum(b.kind == "example" for b in tm.blocks),
                           drills=sum(q.topic == tm.topic for q in pack.drills),
                           exam=sum(q.topic == tm.topic for q in pack.exam)))
    return counts


def check(profile: Request, content: ContentInput, source: Ledger) -> dict[str, Any]:
    is_legacy = isinstance(content, Draft)
    pack: CoursePack = ensure_course_pack(content)

    report = plan(profile)
    courses = [c for c in report["courses"] if c["course"] == pack.course]
    if not courses:
        raise ValueError("课程名与配置不符")
    course = courses[0]
    scope = {r["topic"]: r for r in course["topics"] if r["priority"]}
    excluded_topics = sorted(r["topic"] for r in course["topics"] if not r["priority"])
    unscheduled_topics = sorted(
        r["topic"] for r in course["topics"] if r["priority"] and not r.get("minutes")
    )
    errors: list[str] = []
    warnings: list[str] = list(report["alerts"])
    teaching_counts = _review_writing(pack, errors, warnings)
    linked = source.model_copy(deep=True)
    units = {u.id: u for u in linked.units}
    assets = {a.id: a for a in linked.assets}
    if len(assets) != len(linked.assets):
        errors.append("图片资产编号重复")
    page_assets = {}
    for asset in assets.values():
        page_assets.setdefault((asset.source_sha256, asset.source_location), set()).add(asset.id)
        anchor = units.get(asset.unit_id)
        if not anchor or (anchor.sha256, anchor.location) != (
            asset.source_sha256,
            asset.source_location,
        ):
            errors.append(f"{asset.id} 图片与引用原页不符")
        elif anchor.asset_id and anchor.asset_id != asset.id:
            errors.append(f"{asset.id} 图片与原始对象编号不符")
    if len(units) != len(linked.units):
        errors.append("证据编号重复")
    selected = next(c for c in profile.courses if c.name == pack.course)
    parsed = next(
        c for c in report["normalized"]["courses"] if c["name"] == pack.course
    )
    total_points = sum(q.points for q in pack.exam)
    if pack.exam and selected.exam_points is not None and total_points != selected.exam_points:
        errors.append(f"实际总分 {total_points} 与指定总分 {selected.exam_points} 不一致")
    elif pack.exam and total_points != 100 and selected.exam_points is None and not selected.blueprint:
        warnings.append(f"本卷共 {total_points} 分，请确认总分或在课程指定 exam_points")
    if 0 < len(pack.exam) < 3:
        warnings.append(
            f"本卷仅 {len(pack.exam)} 道题（共 {total_points} 分），建议至少 3 题覆盖回忆、应用与迁移"
        )
    if len(pack.exam) > pack.duration:
        warnings.append("平均每题不足一分钟，请复核试卷时长")
    if pack.exam and parsed["mock_minutes"] and parsed["mock_minutes"] != pack.duration:
        errors.append("试卷时长与计划预留不一致")
    for t in selected.topics:
        for e in t.evidence:
            if e.origin == "资料标注":
                anchor = units.get(e.locator)
                if not anchor or anchor.state in ("failed", "empty"):
                    errors.append(t.name + " 资料标注指向未知片段或不可读片段")
                elif any(e.locator in c["units"] for c in source.conflicts):
                    errors.append(t.name + " 资料标注存在冲突，须核实来源")
                elif anchor.state == "review":
                    warnings.append(t.name + " 范围标注需回看原页 " + e.locator)
    for u in units.values():
        if "page_limit" in u.flags:
            errors.append(f"{u.file} {u.detail['reason']}")
        elif u.state in ("empty", "failed"):
            warnings.append(f"{u.file} {u.location} 未读到正文")
        if "damaged_encoding" in u.flags:
            warnings.append(f"{u.file} {u.location} 文本编码异常，请回看原页或改用清晰原件")
        if "truncated" in u.flags:
            warnings.append(
                f"{u.file} {u.location} 仅索引前 {len(u.raw)} 个字符，"
                "请拆分原件重新导入后再核对其余内容"
            )
        if "ocr_low_quality" in u.flags:
            warnings.append(
                f"{u.file} {u.location} 扫描件 OCR 噪声过高，请直接视觉查看对应页面图像 asset_id，切勿盲信 OCR 文本"
            )
        elif "ocr_unverified" in u.flags:
            warnings.append(f"{u.file} {u.location} 来自扫描件 OCR，请人工核对原文")
    required = set(scope)
    got = [tm.topic for tm in pack.topics]
    if len(set(got)) != len(got):
        errors.append("知识点重复")
    if set(got) != required:
        errors.append("缺项或越界 " + str(sorted(required.symmetric_difference(got))))
    for u in units.values():
        if "check_missing_table" in u.flags:
            warnings.append(f"{u.file} {u.location} 有表格或公式横线，请核对")
    if source.conflicts:
        warnings.append("资料中存在同名不同值，请逐项核对")
    if any("范围冲突" in item for item in report["alerts"]):
        errors.append("先解决范围冲突")

    checked: dict[str, dict[str, Any]] = {}
    cited: set[str] = set()
    referenced_assets: set[str] = set()
    seen_questions = {}
    example_stems: list[tuple[str, str, set[str]]] = []
    verifiers_used: set[str] = set()
    topics_with_examples: set[str] = set()
    topics_with_drills: set[str] = set()
    topics_with_exam: set[str] = set()

    def _norm_stem(text: str) -> str:
        return re.sub(r"[\s，。；：、（）()【】\[\]$`]+", "", text).lower()

    def _bigrams(norm: str) -> set[str]:
        return {norm[i : i + 2] for i in range(len(norm) - 1)} if len(norm) >= 2 else set()

    def run_item_check(
        key: str,
        topic_name: str,
        prompt: str,
        answer: str,
        steps: list[str],
        level: int,
        options: list[str],
        verif_spec,
        asset_ids: list[str],
        *,
        slot: str,
        points: int = 0,
        qtype: str = "auto",
        diagram_spec=None,
    ):
        if key in checked:
            errors.append(f"题号重复 {key}")
            return
        if slot == "exam" and not points:
            errors.append(f"{key} 试卷分值须大于零")
        for aid in asset_ids:
            if aid not in assets:
                errors.append(f"{key} 引用了未知图片资产 {aid}")
            else:
                referenced_assets.add(aid)
        is_objective = qtype in ("choice", "multi_choice", "true_false", "fill") or (
            verif_spec is not None and verif_spec.verifier == "objective_key"
        )
        if not is_objective:
            if len(set(steps)) < 2 or sum(map(len, steps)) < 16:
                errors.append(f"{key} 过程缺失或重复")
        elif sum(map(len, steps)) < 4:
            errors.append(f"{key} 缺少简要解析")

        normalized_steps = [_WS_NORM.sub("", step) for step in steps]
        if len(set(normalized_steps)) != len(normalized_steps):
            warnings.append(f"{key} 解析步骤有重复，请核对是否漏写关键转换")
        if normalized_steps and all(v == _WS_NORM.sub("", answer) for v in normalized_steps):
            warnings.append(f"{key} 解析只重复答案，请给出推理或排除其他选项的依据")

        if slot == "drill" and topic_name in scope:
            row = scope[topic_name]
            if level != row["practice_level"]:
                warnings.append(f"{key} 训练难度 {level}，建议 {row['practice_level']}")
        if slot == "exam" and points > 0:
            rubric = [
                int(x)
                for text in steps
                for x in re.findall(r"[（(]\s*([0-9]{1,3})\s*分\s*[）)]", text)
            ]
            if not rubric and qtype not in (
                "choice",
                "multi_choice",
                "true_false",
                "fill",
            ):
                warnings.append(f"{key} 缺少分步评分细则")
            if rubric and sum(rubric) != points:
                errors.append(f"{topic_name} 分步评分之和与分值不一致")

        spec_dict = verif_spec.model_dump() if verif_spec is not None else None
        try:
            rendered = bind_prompt(prompt, spec_dict)
        except ValueError as exc:
            errors.append(f"{key} {exc}")
            return
        digest = task_digest(spec_dict) if spec_dict else None
        # Calculus displays its generated stem, so a generic prompt can repeat.
        signature = (
            (digest,)
            if spec_dict and spec_dict["verifier"] == "sympy_calculus"
            else (" ".join(rendered.split()), tuple(options), tuple(asset_ids))
        )
        if signature in seen_questions:
            errors.append(f"{key} 与 {seen_questions[signature]} 题面重复")
        seen_questions[signature] = key
        norm_r = _norm_stem(rendered)
        if slot == "example":
            if len(norm_r) >= 20:
                example_stems.append((key, norm_r, _bigrams(norm_r)))
        elif slot == "exam" and len(norm_r) >= 20:
            bg_exam = _bigrams(norm_r)
            for ex_key, ex_norm, ex_bg in example_stems:
                if ex_norm in norm_r:
                    warnings.append(
                        f"{key} 与讲义例题 {ex_key} 题干高度重合，请确认已做条件迁移而非原样复用例题"
                    )
                    break
                if bg_exam and ex_bg:
                    inter = len(bg_exam & ex_bg)
                    union = len(bg_exam | ex_bg)
                    if union and (inter / union) >= 0.72:
                        warnings.append(
                            f"{key} 与讲义例题 {ex_key} 题干高度重合，请确认已做条件迁移而非原样复用例题"
                        )
                        break
        if len(set(asset_ids)) != len(asset_ids):
            errors.append(f"{key} 重复附加同一题图，请核对编号")
        if len(set(options)) != len(options):
            errors.append(f"{key} 选项重复")
        if spec_dict and spec_dict["verifier"] == "objective_key":
            kind = spec_dict["kind"]
            if qtype in ("choice", "multi_choice", "true_false") and qtype != kind:
                errors.append(f"{key} 题型与答案键类型不一致")
            if options and kind not in ("choice", "multi_choice"):
                errors.append(f"{key} 选项作答需要单选或多选答案键")
        if (
            spec_dict
            and spec_dict.get("circuit")
            and (asset_ids or options or diagram_spec or qtype not in ("calculation", "auto"))
        ):
            errors.append(f"{key} 电路图计算题不得混入其他图片或选项")
        vector_scene = None
        if diagram_spec is not None:
            try:
                vector_scene = compile_diagram(diagram_spec.model_dump())
            except ValueError as exc:
                errors.append(f"{key} 矢量图无效：{exc}")
                return
        try:
            result = verify_assessment(spec_dict, answer, rendered, options)
        except ValueError as exc:
            errors.append(f"{key} {exc}")
            return
        if vector_scene is not None:
            result["vector_diagram"] = vector_scene
        if (
            pack.discipline == "engineering"
            and slot == "exam"
            and not asset_ids
            and not diagram_spec
            and not result.get("diagram")
            and re.search(r"电阻|电容|电感|电压源|电流源|开关|节点|戴维南|RC|RL", rendered)
        ):
            warnings.append(
                f"{key} 为工科电路考题但缺少电路图或矢量示意图，纯文字描述拓扑易增加审题负担，建议配图"
            )
        full_item_text = "\n".join([rendered, answer, *steps])
        if re.search(r"(?:ms|μs|us|kΩ|kOhm|kohm|μF|uF|毫秒|微秒)", full_item_text):
            bare_exp = re.search(
                r"(?:e\^\{?\s*-\s*t\s*/\s*\d+(?:\.\d+)?\s*\}?|exp\(\s*-\s*t\s*/\s*\d+(?:\.\d+)?\s*\))",
                "\n".join([answer, *steps]),
            )
            has_t_unit = re.search(
                r"t\s*(?:的?单位|取|以|in|∈).*?(?:ms|毫秒|μs|微秒|秒|\bs\b)|(?:ms|毫秒|μs|微秒)\s*[）)]",
                "\n".join([answer, *steps]),
            )
            if bare_exp and not has_t_unit:
                warnings.append(
                    f"{key} 解答中出现未标量纲的指数时间常数（{bare_exp.group(0)}），请明确注明 t 的单位或改写为带单位分母避免数量级歧义"
                )
        if rendered != prompt:
            result["bound_prompt"] = rendered
        if digest:
            result["task_sha256"] = digest
        if result.get("unit_scope") == "output_only":
            warnings.append(f"{key} 仅核对结果单位，未提供输入量纲")
        result["topic"] = topic_name
        result["slot"] = slot
        check_prompt(key, rendered, result, asset_ids, errors)
        checked[key] = result
        verifiers_used.add(result.get("verifier", "manual_rubric"))

        if result["status"] in ("wrong", "failed"):
            errors.append(f"{key} {result.get('error') or '公式或答案与复算不符'}")
        if result["status"] == "manual":
            req_pts = (spec_dict or {}).get("required_points") or []
            if req_pts:
                corpus = "\n".join([answer, *steps]).lower()
                missing = [pt for pt in req_pts if pt.strip().lower() not in corpus]
                result["required_points"] = list(req_pts)
                result["missing_points"] = missing
                if missing:
                    errors.append(
                        f"{key} 参考答案与解析遗漏必备采分要点：{'、'.join(missing)}"
                    )
            warnings.append(f"{key} 待人工评阅")
        if result["status"] == "key_checked":
            warnings.append(
                f"{key} 客观题标准键仅通过格式核对，未独立语义证明，请对照原文复核"
            )
        if result.get("tautology_warning"):
            warnings.append(
                f"{key} 表达式直接复述答案，未进行实际公式复算，请提供含变量或算式的公式"
            )
        if result["status"] == "verified" and result.get("verifier") in (
            "sympy_calculus",
            "boolean_bitwise",
        ):
            for line in steps:
                m = re.search(
                    r"(?:最终答案|故答案|答案为|结果为)\s*[：:]?\s*(-?\d+(?:[./]\d+)?)\s*[。]?$",
                    line,
                )
                if m and m[1] not in (answer, str(result["expected"])):
                    errors.append(f"{key} 解析结论与答案冲突")

    # 1. Check all TopicModules, evidence refs, media assets, prose, and worked examples
    for item in [*pack.topics, *pack.drills, *pack.exam]:
        for ref in item.refs:
            asset = assets.get(ref.asset_id)
            unit = units.get(ref.unit)
            if asset and unit and not unit.asset_id and len(page_assets[(asset.source_sha256, asset.source_location)]) > 1:
                errors.append(f"{item.topic} 同页多图，图片证据请绑定 {asset.unit_id}，文字另用独立引用")
        for aid in getattr(item, "asset_ids", []):
            asset = assets.get(aid)
            if asset and len(page_assets[(asset.source_sha256, asset.source_location)]) > 1:
                if not any(r.asset_id == aid and r.unit == asset.unit_id for r in item.refs):
                    warnings.append(f"{item.topic} 题图 {aid} 所在页有多图，请核对 {asset.unit_id} 与题干是否匹配")

    for ti, tm in enumerate(pack.topics):
        if tm.topic not in scope:
            continue
        prose: list[str] = []
        if tm.summary:
            prose.append(tm.summary)
        prose.extend(s for s in (tm.scaffold, tm.extension) if s)
        prose.extend(tm.key_points)
        prose.extend(tm.pitfalls)
        prose.extend(tm.notes)

        for ref in tm.refs:
            _check_evidence_ref(
                ref,
                tm.topic,
                units,
                assets,
                source,
                errors,
                cited,
                referenced_assets,
            )

        ex_count = 0
        anchors = {a.block: a.refs for a in tm.anchors}
        for bi, blk in enumerate(tm.blocks):
            if blk.kind == "paragraph":
                prose.append(blk.text)
            elif blk.kind == "concept":
                prose.extend([blk.title, blk.body])
            elif blk.kind == "formula":
                prose.append(blk.expression)
                if blk.explanation:
                    prose.append(blk.explanation)
                if to_typst_math(blk.expression, allow_atom=True, display_style=True) is None:
                    fallback_id = blk.asset_id
                    if not fallback_id and blk.source_unit:
                        source_unit = units.get(blk.source_unit)
                        if source_unit is None:
                            errors.append(
                                f"{tm.topic} 公式块引用了未知来源对象 {blk.source_unit}"
                            )
                        elif not source_unit.asset_id:
                            errors.append(
                                f"{tm.topic} 公式块来源对象 {blk.source_unit} 没有可回退的图片资产"
                            )
                        else:
                            fallback_id = source_unit.asset_id
                    if fallback_id:
                        if blk.source_unit and blk.asset_id:
                            original = units.get(blk.source_unit)
                            if not original or original.asset_id != fallback_id:
                                errors.append(f"{tm.topic} 公式回退图片与指定原始对象不符")
                        if fallback_id not in assets:
                            errors.append(f"{tm.topic} 公式块引用了未知资产 {fallback_id}")
                        else:
                            referenced_assets.add(fallback_id)
                            warnings.append(
                                f"{tm.topic} 公式块将使用原图回退（{fallback_id}）：{blk.expression[:80]}"
                            )
                    else:
                        warnings.append(
                            f"{tm.topic} 公式块无法转换，导出前请改写为可支持的 LaTeX 或改用图片资产：{blk.expression[:80]}"
                        )
            elif blk.kind == "figure":
                if blk.asset_id not in assets:
                    errors.append(f"{tm.topic} 插图引用了未知资产 {blk.asset_id}")
                else:
                    asset = assets[blk.asset_id]
                    bound = {tm.refs[i].asset_id for i in anchors.get(bi, []) if tm.refs[i].asset_id}
                    if bound and blk.asset_id not in bound:
                        errors.append(f"{tm.topic} 插图 {blk.asset_id} 与教学块绑定的图片不一致")
                    if blk.unit:
                        unit = units.get(blk.unit)
                        if not unit or (asset.source_sha256, asset.source_location) != (
                            unit.sha256,
                            unit.location,
                        ):
                            errors.append(f"{tm.topic} 插图与引用原页不符")
                        elif unit.asset_id and unit.asset_id != blk.asset_id:
                            errors.append(f"{tm.topic} 插图对象错配：{blk.unit} 对应 {unit.asset_id}，请核对原图")
                    if len(page_assets[(asset.source_sha256, asset.source_location)]) > 1:
                        if not (blk.unit and units.get(blk.unit) and units[blk.unit].asset_id == blk.asset_id) and not any(
                            r.asset_id == blk.asset_id and r.unit == asset.unit_id for r in tm.refs
                        ):
                            errors.append(f"{tm.topic} 同页多图，请实看 {blk.asset_id} 后把 figure.unit 绑定到 {asset.unit_id}")
                    referenced_assets.add(blk.asset_id)
                if blk.unit:
                    if blk.unit not in units:
                        errors.append(f"{tm.topic} 插图引用了未知原文片段 {blk.unit}")
                    else:
                        u_fig = units[blk.unit]
                        cited.add(tm.topic)
                        if tm.topic not in u_fig.topics:
                            u_fig.topics.append(tm.topic)
                prose.append(blk.caption)
            elif blk.kind == "diagram" or (blk.kind == "table" and blk.plot):
                from .engineering import table_scene
                try:
                    scene = table_scene(blk) if blk.kind == "table" else compile_diagram(blk.spec.model_dump())
                except ValueError as exc:
                    errors.append(f"{tm.topic} 矢量图无效：{exc}")
                else:
                    if scene.get("readings"):
                        teaching_counts[ti].setdefault("diagram_readings", []).append(
                            dict(block=bi, kind=scene["kind"], **scene["readings"]))
                    prose.append(scene["caption"])
                    if blk.kind == "diagram" and blk.note:
                        prose.append(blk.note)
            elif blk.kind == "code":
                prose.append(blk.title)
                if blk.explanation:
                    prose.append(blk.explanation)
            elif blk.kind == "experiment":
                prose.extend([blk.title, blk.objective, blk.conclusion, *blk.procedure])
            elif blk.kind == "case_study":
                prose.extend([blk.title, blk.context, blk.analysis, blk.takeaway])
            elif blk.kind == "pattern":
                prose.extend([blk.title, blk.cue, *blk.steps])
                if blk.guard:
                    prose.append(blk.guard)
            elif blk.kind == "error_clinic":
                prose.extend([blk.title, blk.wrong, blk.why, blk.right])
            elif blk.kind == "example":
                topics_with_examples.add(tm.topic)
                ex_key = (
                    f"{ti}-example"
                    if (is_legacy or ex_count == 0)
                    else f"{ti}-example-{ex_count + 1}"
                )
                ex_count += 1
                prose.extend([blk.prompt, blk.answer, *blk.steps])
                run_item_check(
                    ex_key,
                    tm.topic,
                    blk.prompt,
                    blk.answer,
                    blk.steps,
                    blk.level,
                    [],
                    blk.verification,
                    blk.asset_ids,
                    slot="example",
                    qtype=blk.question_type,
                    diagram_spec=blk.diagram,
                )

        if any(FILLER.search(t) for t in prose):
            errors.append(tm.topic + " 请删除套话并直接讲解")

    # 2. Check all independent drills
    for di, item in enumerate(pack.drills):
        if item.topic not in scope:
            errors.append(f"练习第 {di + 1} 题指向未知知识点 {item.topic}")
            continue
        topics_with_drills.add(item.topic)
        key = item.id or f"{di}-drill"
        for ref in item.refs:
            _check_evidence_ref(
                ref,
                item.topic,
                units,
                assets,
                source,
                errors,
                cited,
                referenced_assets,
            )
        prose_d = [item.prompt, item.answer, *item.steps, *item.options]
        if any(FILLER.search(t) for t in prose_d):
            errors.append(item.topic + " 请删除套话并直接讲解")
        run_item_check(
            key,
            item.topic,
            item.prompt,
            item.answer,
            item.steps,
            item.level,
            item.options,
            item.verification,
            item.asset_ids,
            slot="drill",
            qtype=item.question_type,
            diagram_spec=item.diagram,
        )

    # 3. Check all independent exam items
    for ei, item in enumerate(pack.exam):
        if item.topic not in scope:
            errors.append(f"试卷第 {ei + 1} 题指向未知知识点 {item.topic}")
            continue
        topics_with_exam.add(item.topic)
        key = item.id or f"{ei}-exam"
        for ref in item.refs:
            _check_evidence_ref(
                ref,
                item.topic,
                units,
                assets,
                source,
                errors,
                cited,
                referenced_assets,
            )
        prose_e = [item.prompt, item.answer, *item.steps, *item.options]
        if any(FILLER.search(t) for t in prose_e):
            errors.append(item.topic + " 请删除套话并直接讲解")
        run_item_check(
            key,
            item.topic,
            item.prompt,
            item.answer,
            item.steps,
            item.level,
            item.options,
            item.verification,
            item.asset_ids,
            slot="exam",
            points=item.points,
            qtype=item.question_type,
            diagram_spec=item.diagram,
        )

    if pack.exam:
        check_constraints(pack.exam, selected, errors)
    blueprint = compare(pack.exam, selected.blueprint if pack.exam else [], errors)
    course_map = build_map(pack, scope, checked, assets, errors, warnings)
    if selected.blueprint:
        for previous, current in course_map["repeated_inputs"]:
            if checked[current]["slot"] == "exam":
                errors.append(f"蓝图保留题 {current} 与 {previous} 复算输入重复")
    for aid in referenced_assets:
        if aid in assets:
            anchor = units.get(assets[aid].unit_id)
            if anchor:
                for item in course_map["items"].values():
                    if aid in item["assets"] and item["topic"] not in anchor.topics:
                        anchor.topics.append(item["topic"])
    order, next_drill = practice_order(pack, scope, checked, selected)

    # 4. Honest source-file & asset coverage accounting
    non_dup_files = sorted(
        {f["name"] for f in linked.files if not f.get("duplicate_of")}
    )
    cited_files = sorted({u.file for u in linked.units if u.topics})
    unused_files = sorted(set(non_dup_files) - set(cited_files))
    for uf in unused_files:
        warnings.append(f"输入文件 {uf} 未被任何知识点引用，请确认是否遗漏材料")

    for topic in sorted(required):
        if (pack.exam or pack.drills) and topic not in topics_with_examples and topic not in topics_with_drills:
            warnings.append(f"{topic} 仅有讲解或考试题，缺少例题与练习")
        if pack.exam and topic not in topics_with_exam:
            warnings.append(f"{topic} 未纳入本卷")
    lecture_circuits = inspect_visuals(pack, checked, teaching_counts, errors, warnings)
    verified_count = sum(x["status"] == "verified" for x in checked.values())
    key_checked_count = sum(x["status"] == "key_checked" for x in checked.values())
    manual_count = sum(x["status"] == "manual" for x in checked.values())

    return dict(
        ok=not errors,
        lecture_circuits=lecture_circuits,
        errors=errors,
        warnings=sorted(set(warnings)),
        schema_version=pack.schema_version,
        discipline=pack.discipline,
        course_map=course_map,
        blueprint=blueprint,
        exam_summary=dict(questions=len(pack.exam), points=total_points, minutes=pack.duration),
        practice_order=order,
        next_drill=next_drill if not errors else None,
        verifiers_used=sorted(verifiers_used),
        coverage=dict(
            teaching_counts=teaching_counts,
            required=len(required),
            present=len(set(got) & required),
            cited=len(cited),
            missing=sorted(required - set(got)),
            excluded=excluded_topics,
            unscheduled=unscheduled_topics,
            topics_with_examples=len(topics_with_examples & required),
            topics_with_drills=len(topics_with_drills & required),
            topics_with_exam=len(topics_with_exam & required),
            uncovered_in_exam=sorted(required - topics_with_exam) if pack.exam else [],
            source_files_total=len(non_dup_files),
            source_files_cited=len(cited_files),
            source_files_unused=unused_files,
            assets_extracted=len(assets),
            assets_referenced=len(referenced_assets),
            verification_breakdown=dict(
                verified=verified_count,
                key_checked=key_checked_count,
                manual=manual_count,
            ),
        ),
        review_queue={
            "figure_alignment": course_map["figures"],
            "repeated_inputs": course_map["repeated_inputs"],
            "source_semantics": [
                dict(topic=tm.topic, units=[ref.unit for ref in tm.refs])
                for tm in pack.topics
            ],
            "prompt_and_reasoning": list(checked),
            "unproved_answers": [
                key for key, item in checked.items() if item["status"] != "verified"
            ],
        },
        checked=checked,
        verified=verified_count,
        key_checked=key_checked_count,
        manual=manual_count,
        course=course,
        teaching=report["teaching"],
        student_context=report.get("student_context", {}),
        schedule=[
            dict(day=slot["day"], tasks=b["tasks"])
            for slot in report["calendar"]
            for b in slot["blocks"]
            if b["course"] == pack.course
        ],
        ledger=linked.model_dump(),
        limits=[
            "引用核对原文定位、非空摘要匹配与资产哈希存在性，不自动证明语义推理完全成立",
            "verified 仅代表通过确定性求解器独立复算（微积分/代数/线代/量纲数值/概率统计/位运算）",
            "key_checked 仅代表客观题选项键格式合法且支持自动对答案，不构成对题干事实正确性的独立证明",
            "manual 包括开放题以及缺少独立计算依据的题目，需由教师或学习者评阅",
            "扫描件 OCR 文本带有 ocr_unverified 标记，须对照原页图像核对",
        ],
    )
