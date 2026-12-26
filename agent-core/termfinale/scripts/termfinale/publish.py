"""Deterministic publication renderer (G1.2): compiles Draft/CoursePack + Assets -> 4 PDFs."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import sys
from importlib.util import find_spec
from pathlib import Path
from .assets import AssetStore, cache_root
from .circuits import materialize
from .contracts import ContentInput, ensure_course_pack
from .documents import ingest_with_assets, sha
from .math_format import clean_math_for_plain_display, to_typst_math, tokenize_rich_text
from .pdf_qa import inspect_pdf
from .publication import compile_publication

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
LOCAL_FONTS = Path(__file__).resolve().parents[2] / "fonts"

# Strictly open-license cross-platform CJK font pairs (SIL OFL 1.1) for macOS/Windows/Linux parity.
OPEN_CJK_FONT_PAIRS = (
    ("Source Han Sans SC", "Source Han Serif SC"),
    ("Noto Sans CJK SC", "Noto Serif CJK SC"),
    ("Noto Sans SC", "Noto Serif SC"),
)

# Local OS CJK font fallbacks for immediate out-of-the-box personal study PDF export on macOS/Windows/Linux.
SYSTEM_CJK_FONT_PAIRS = (
    ("PingFang SC", "Songti SC"),
    ("Hiragino Sans GB", "Songti SC"),
    ("STHeiti", "STSong"),
    ("Microsoft YaHei", "SimSun"),
    ("DengXian", "SimSun"),
    ("SimHei", "SimSun"),
    ("WenQuanYi Micro Hei", "WenQuanYi Micro Hei"),
    ("AR PL UKai CN", "AR PL UMing CN"),
)


def typst_command() -> list[str]:
    if os.environ.get("RECALLFORGE_PRIVATE_TYPST") == "1" and find_spec("typst"):
        return [sys.executable, "-I", "-X", "utf8", str(Path(__file__).with_name("typst_worker.py"))]
    if shutil.which("typst"):
        return ["typst"]
    # GUI sessions can omit the Homebrew or cargo bin directories used at setup.
    for folder in (Path("/opt/homebrew/bin"), Path("/usr/local/bin"), Path.home() / ".cargo/bin"):
        candidate = folder / ("typst.exe" if os.name == "nt" else "typst")
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return [str(candidate)]
    if find_spec("typst") is not None:
        return [sys.executable, "-I", "-X", "utf8", str(Path(__file__).with_name("typst_worker.py"))]
    return []


def font_path_args() -> list[str]:
    """Return --font-path flags for plugin-local fonts/ and TERMFINALE_FONT_PATH."""
    args: list[str] = []
    candidates: list[Path] = []
    env_p = os.environ.get("TERMFINALE_FONT_PATH")
    if env_p:
        for seg in env_p.split(os.pathsep):
            if seg.strip():
                candidates.append(Path(seg.strip()).expanduser())
    candidates.append(LOCAL_FONTS)
    for d in candidates:
        if d.is_dir():
            args.extend(["--font-path", str(d.resolve())])
    return args


def crop_source(paths, unit, box, dest):
    import pypdfium2 as pdfium

    for path in paths:
        if path.name == unit["file"] and not path.is_symlink():
            data = path.read_bytes()
            if sha(data) == unit["sha256"]:
                break
    else:
        raise ValueError("图源已变化")
    with pdfium.PdfDocument(data) as doc:
        p = doc[int(unit["location"][1:]) - 1]
        w, h = p.get_size()
        if not (1 <= w <= 2400 and 1 <= h <= 2400):
            raise ValueError("原始页面尺寸超限")
        left, top, right, bottom = box
        image = p.render(
            scale=4, crop=(left * w, (1 - bottom) * h, (1 - right) * w, top * h)
        ).to_pil()
        if min(image.size) < 24:
            raise ValueError("图框太小")
        image.save(dest, format="PNG")


def font_selection() -> tuple[str, str, bool]:
    """Select CJK (sans, serif, is_open_license), preferring SIL OFL 1.1 pairs before OS fallbacks."""
    available = set(
        subprocess.check_output(
            [*typst_command(), "fonts", *font_path_args()],
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        ).splitlines()
    )
    # Tier 1: Complete SIL OFL 1.1 open-license sans/serif pair
    for sans, serif in OPEN_CJK_FONT_PAIRS:
        if {sans, serif} <= available:
            return sans, serif, True
    # Tier 1b: Single SIL OFL 1.1 open-license CJK font installed
    for sans, serif in OPEN_CJK_FONT_PAIRS:
        if sans in available:
            return sans, sans, True
        if serif in available:
            return serif, serif, True
    # Tier 2: Built-in OS CJK font pairs (personal local PDF export without manual font install)
    for sans, serif in SYSTEM_CJK_FONT_PAIRS:
        if {sans, serif} <= available:
            return sans, serif, False
    for sans, serif in SYSTEM_CJK_FONT_PAIRS:
        if sans in available:
            return sans, sans, False
        if serif in available:
            return serif, serif, False
    raise ValueError(
        "未检测到可用中文字体。可运行 setup_skill.py --upgrade --with-fonts 自动下载 SIL OFL 开源字体（Noto SC），或先用 tf web 导出免字体离线交互 HTML"
    )


_TYPST_CACHE_SCHEMA = 1
_TYPST_DOCS = ("lecture", "exam", "answers", "cram")


def _typst_version() -> str:
    try:
        return subprocess.check_output(
            [*typst_command(), "--version"], text=True, timeout=10
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _publication_projection(publication, name: str) -> dict:
    """Only the PublicationDocument fields read by this Typst template.

    Templates read a small documented subset of the shared publication.json:
    lecture -> meta/chapters/citations; exam/answers -> meta/exam_sections;
    cram -> meta/chapters/drills/plan_topics/schedule/citations. Hashing this
    projection lets an edit to one output avoid invalidating the other three.
    """
    data = publication
    fields = {
        "lecture": ("meta", "chapters", "citations"),
        "exam": ("meta", "exam_sections"),
        "answers": ("meta", "exam_sections"),
        "cram": ("meta", "chapters", "drills", "plan_topics", "schedule", "citations"),
    }[name]
    return {key: data.get(key) for key in fields}


def _typst_cache_key(
    inputs: dict,
    name: str,
    publication,
    *,
    sans: str,
    serif: str,
    open_license_fonts: bool,
    expect_math: bool,
) -> str:
    files = [(rel, digest) for rel, digest in inputs["files"]
             if rel not in {f"{doc}.typ" for doc in _TYPST_DOCS if doc != name}]
    payload = {
        "schema": _TYPST_CACHE_SCHEMA,
        "name": name,
        "publication": _publication_projection(publication, name),
        "files": files,
        "typst": inputs["version"],
        "font_paths": inputs["fonts"],
        "fonts": [sans, serif, open_license_fonts],
        "expect_math": expect_math,
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def _typst_cache_files(key: str, name: str) -> tuple[Path, Path]:
    base = cache_root() / "typst" / key[:2] / key
    return base / f"{name}.pdf", base / f"{name}.sha256"


def _read_typst_cache(key: str, name: str) -> bytes | None:
    pdf_path, sum_path = _typst_cache_files(key, name)
    try:
        raw = pdf_path.read_bytes()
        expected = sum_path.read_text(encoding="ascii").strip()
        if sha(raw) != expected:
            return None
        return raw
    except OSError:
        return None


def _write_typst_cache(key: str, name: str, raw: bytes) -> None:
    pdf_path, sum_path = _typst_cache_files(key, name)
    try:
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = pdf_path.with_name(pdf_path.name + f".{os.getpid()}.tmp")
        tmp.write_bytes(raw)
        os.replace(tmp, pdf_path)
        sum_path.write_text(sha(raw), encoding="ascii")
    except OSError:
        # Publication cache is an optimization; never fail the export for it.
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass


def fonts() -> tuple[str, str]:
    sans, serif, _ = font_selection()
    return sans, serif


def _collect_referenced_asset_ids(pack, units: dict) -> set[str]:
    ids: set[str] = set()
    for tm in pack.topics:
        for ref in tm.refs:
            if ref.asset_id:
                ids.add(ref.asset_id)
        for blk in tm.blocks:
            if blk.kind == "figure":
                ids.add(blk.asset_id)
            elif blk.kind == "formula":
                if blk.asset_id:
                    ids.add(blk.asset_id)
                elif blk.source_unit:
                    unit = units.get(blk.source_unit)
                    if unit and unit.get("asset_id"):
                        ids.add(unit["asset_id"])
            elif blk.kind == "example":
                ids.update(blk.asset_ids)
    for item in (*pack.drills, *pack.exam):
        ids.update(item.asset_ids)
        for ref in item.refs:
            if ref.asset_id:
                ids.add(ref.asset_id)
    return ids


def publish(
    out: Path,
    content: ContentInput,
    report: dict,
    paths=(),
    *,
    asset_store: AssetStore | None = None,
    enable_ocr: bool = False,
    render_native_shapes: bool = True,
    extras=None,
    preview=False,
    documents=None,
):
    if not report["ok"]:
        raise ValueError("未通过检查")
    if out.exists() or out.is_symlink():
        raise ValueError("请指定全新的输出目录")
    if not typst_command():
        raise ValueError("未找到 Typst")

    pack = ensure_course_pack(content)
    if documents is None:
        documents = _TYPST_DOCS if pack.exam else ("lecture",)
    if not documents or not set(documents) <= set(_TYPST_DOCS):
        raise ValueError("请选择有效的 PDF 册名")
    if not pack.exam and set(documents) & {"exam", "answers"}:
        raise ValueError("缺少 exam 题目，无法生成试卷或答案。仅做讲义请用 --pdf lecture")
    units = {u["id"]: u for u in report["ledger"]["units"]}
    maths: list[str] = []
    math_docs = set()
    for key, r in report["checked"].items():
        for field in ("stem", "proof"):
            if r.get(field):
                val = r[field]
                if not re.fullmatch(r"[0-9a-z'+=.,^() -]+", val):
                    raise ValueError("公式含未知符号")
                if not re.fullmatch(r"[a-zA-Z0-9_-]+", key):
                    raise ValueError("题号含非法字符")
                maths.append(f'"{key}-{field}": [$ {val} $]')
                if r["slot"] == "example":
                    math_docs.add("lecture")
                elif r["slot"] == "drill":
                    math_docs.add("cram")
                else:
                    if field == "proof":
                        math_docs.add("answers")
                    if field == "stem":
                        math_docs.add("exam")

    ref_asset_ids = _collect_referenced_asset_ids(pack, units)
    if ref_asset_ids and asset_store is None and paths:
        _, asset_store = ingest_with_assets(
            list(paths),
            enable_ocr=enable_ocr,
            render_native_shapes=render_native_shapes,
        )

    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        work = Path(folder)
        for src in TEMPLATES.glob("*.typ"):
            shutil.copy(src, work)
        sans, serif, open_license_fonts = font_selection()
        if not open_license_fonts:
            report["warnings"].append(
                f"当前使用本机系统字体（{sans} / {serif}），适合个人本地学习；如需公开发布可运行 setup_skill.py --upgrade --with-fonts 下载 SIL OFL 开源字体"
            )
        tokens = work / "design-tokens.typ"
        if tokens.is_file():
            tokens.write_text(
                tokens.read_text(encoding="utf-8")
                .replace("Source Han Sans SC", sans)
                .replace("Source Han Serif SC", serif),
                encoding="utf-8",
            )

        # 1. Materialize legacy PDF crops
        figure_map: dict[tuple[int, int], str] = {}
        for i, tm in enumerate(pack.topics):
            for j, r in enumerate(tm.refs):
                if r.crop is not None:
                    fname = f"src-{i}-{j}.png"
                    crop_source(paths, units[r.unit], r.crop, work / fname)
                    figure_map[(i, j)] = fname

        # 2. Materialize unified multimodal assets (PDF embedded / PPTX / DOCX)
        asset_files: dict[str, str] = {}
        if ref_asset_ids:
            digests = {a["id"]: a["sha256"] for a in report["ledger"]["assets"]}
            if asset_store is None:
                raise ValueError("引用了图片资产但未提供原始资料或 AssetStore")
            for aid in sorted(ref_asset_ids):
                fname = f"{aid}.png"
                if not asset_store.materialize(aid, work / fname):
                    raise ValueError(f"无法提取图片资产 {aid}")
                if sha((work / fname).read_bytes()) != digests.get(aid):
                    raise ValueError(f"原图与校验时不符 {aid}")
                asset_files[aid] = fname

        diagrams = materialize(report["checked"], work, report.get("lecture_circuits", {}).values())
        publication = compile_publication(
            content, report, figure_map=figure_map, asset_files=asset_files
        )
        solver_count = len(maths)
        solver_docs = math_docs.copy()
        for ch in publication.chapters:
            for sec in ch.sections:
                for blk in sec.blocks:
                    if blk.kind == "formula" and blk.expr_id and blk.display_text:
                        tmath = to_typst_math(
                            blk.display_text, allow_atom=True, display_style=True
                        )
                        if tmath and re.fullmatch(r"[a-zA-Z0-9_-]+", blk.expr_id):
                            maths.append(f'"{blk.expr_id}": [$ {tmath} $]')
                            math_docs.add("lecture")

        formula_count = len(maths)
        # Pre-tokenize inline & display math runs across all prose, concepts, tables, stems & rubrics
        _SKIP_RICH_KEYS = frozenset(
            {
                "source",
                "sha256",
                "file",
                "unit",
                "asset_id",
                "problem_id",
                "expr_id",
                "label",
                "id",
                "kind",
                "variant",
                "slot",
                "answer_style",
                "verification_status",
                "verifier",
                "schema_version",
                "discipline",
                "language",
                "location",
                "question_type",
            }
        )
        candidate_strings: set[str] = set()

        def _collect_strings(obj, parent_key: str = "") -> None:
            if parent_key in _SKIP_RICH_KEYS:
                return
            if isinstance(obj, str):
                if obj:
                    candidate_strings.add(obj)
            elif isinstance(obj, dict):
                if obj.get("kind") == "figure" and obj.get("scene") is not None:
                    if obj.get("caption"):
                        candidate_strings.add(str(obj["caption"]))
                    if obj.get("note"):
                        candidate_strings.add(str(obj["note"]))
                    return
                for k, v in obj.items():
                    _collect_strings(v, k)
            elif isinstance(obj, list):
                for item in obj:
                    _collect_strings(item, parent_key)

        pub_dict = publication.model_dump(mode="json")
        _collect_strings(pub_dict)

        expr_dedup: dict[str, str] = {}
        fallbacks: dict[str, str] = {}
        rich_map: dict[str, list[list[str]]] = {}
        rm_seq = 0

        def _register_expr(tmath: str) -> str:
            nonlocal rm_seq
            eid = expr_dedup.get(tmath)
            if eid is None:
                rm_seq += 1
                eid = f"rm-{rm_seq}"
                expr_dedup[tmath] = eid
                maths.append(f'"{eid}": [${tmath.strip()}$]')
            return eid

        _SUBPART_SPLIT_RE = re.compile(
            r"(?<=[。：:；;？！\n])\s*(?=[（(][1-9][）)]\s*)"
        )
        all_strings = set(candidate_strings)
        sub_map: dict[str, list[str]] = {}
        for s in sorted(candidate_strings):
            if re.search(r"[（(]1[）)]", s) and re.search(r"[（(]2[）)]", s):
                parts = [p.strip() for p in _SUBPART_SPLIT_RE.split(s) if p.strip()]
                if len(parts) >= 2:
                    sub_map["SUB:" + s] = parts
                    all_strings.update(parts)

        for s in sorted(all_strings):
            for prefix, tall in (("I:", False), ("D:", True)):
                runs = tokenize_rich_text(s, display_tall=tall, fallbacks=fallbacks)
                if any(k in ("m", "d") for k, _ in runs):
                    rich_map[prefix + s] = [
                        [k, _register_expr(v) if k in ("m", "d") else v]
                        for k, v in runs
                    ]
        rich_map.update(sub_map)

        (work / "publication.json").write_text(
            publication.model_dump_json(indent=2), encoding="utf-8"
        )

        def write_expressions() -> None:
            (work / "rich_map.json").write_text(
                json.dumps(rich_map, ensure_ascii=False), encoding="utf-8"
            )
            # Map each compiler diagnostic to exactly one derived expression.
            body = "\n".join(m + "," if m else "" for m in maths) if any(maths) else ":"
            (work / "math.typ").write_text(
                "#let expressions = (\n" + body + "\n)", encoding="utf-8"
            )

        write_expressions()
        for chapter in publication.chapters:
            for section in chapter.sections:
                for block in section.blocks:
                    if block.kind == "formula" and not block.expr_id and not block.file:
                        raise ValueError(
                            f"{block.label} 公式块无法转换且没有原图资产；"
                            f"请改写 LaTeX、补充 asset_id 或使用 tf check 预检：{block.display_text[:100]}"
                        )
                    if block.kind == "formula" and block.file:
                        report["warnings"].append(
                            f"{block.label} 公式使用原图回退，请在 PDF 中核对图片与公式编号"
                        )

        dest = work / "ready"
        dest.mkdir()
        # Hash immutable inputs once per export. A fallback rewrites the shared
        # equation files, so invalidate every pending result in that case.
        from concurrent.futures import ThreadPoolExecutor

        names = list(dict.fromkeys(documents))
        command = typst_command()
        inputs = dict(version=_typst_version(), fonts=font_path_args())
        def refresh_inputs():
            inputs["files"] = [
                (path.name, sha(path.read_bytes()))
                for path in sorted(work.iterdir()) if path.is_file() and path.name != "publication.json"
            ]

        def key_for(name):
            return _typst_cache_key(inputs, name, pub_dict, sans=sans, serif=serif,
                                    open_license_fonts=open_license_fonts, expect_math=name in math_docs)

        def compile_volume(name):
            try:
                return subprocess.run(
                    [*command, "compile", "--root", ".", *inputs["fonts"],
                     name + ".typ", "ready/" + name + ".pdf"],
                    cwd=work, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=45,
                )
            except subprocess.TimeoutExpired:
                raise ValueError(f"{name}.pdf 排版超时") from None

        refresh_inputs()
        keys = {name: key_for(name) for name in names}
        hits = set()
        pending = {}
        # Only independent Typst processes run in parallel. PDFium and QA stay serial.
        with ThreadPoolExecutor(max_workers=min(2, os.cpu_count() or 1)) as pool:
            for name in names:
                raw = _read_typst_cache(keys[name], name)
                if raw is None:
                    pending[name] = pool.submit(compile_volume, name)
                else:
                    (dest / (name + ".pdf")).write_bytes(raw)
                    hits.add(name)

        stats = {}
        for name in names:
            cache_key = keys[name]
            cacheable = True
            if name not in hits:
                for attempt in range(2):
                    job = pending.pop(name, None)
                    p = job.result() if job else compile_volume(name)
                    if not p.returncode and "warning:" not in p.stderr:
                        break
                    rows = {
                        int(line) - 2 for line in re.findall(r"math[.]typ:(\d+):", p.stderr)
                    }
                    if (
                        attempt
                        or not rows
                        or min(rows) < solver_count
                        or max(rows) >= len(maths)
                    ):
                        raise ValueError(p.stderr[:580])
                    # Only a rejected display conversion may degrade to the original
                    # authored text. Solver stems and proofs must always compile.
                    failed = {maths[i].split('"')[1] for i in rows}
                    cacheable = False
                    readable = {eid: fallbacks[expr] for expr, eid in expr_dedup.items() if eid in failed and expr in fallbacks}
                    for key, parts in rich_map.items():
                        if key.startswith(("I:", "D:")):
                            if any(k in ("d", "m") and v in failed and v not in readable for k, v in parts):
                                rich_map[key] = [["t", clean_math_for_plain_display(key[2:])]]
                                continue
                            for run in parts:
                                if run[0] in ("d", "m") and run[1] in readable:
                                    run[:] = ["t", readable[run[1]]]
                    for chapter in publication.chapters:
                        for section in chapter.sections:
                            for block in section.blocks:
                                if block.kind == "formula" and block.expr_id in failed:
                                    raw = block.display_text
                                    rich_map["D:" + raw] = [["t", clean_math_for_plain_display(raw, formula=True)]]
                    for i in rows:
                        maths[i] = ""
                    if "lecture" not in solver_docs and not any(
                        maths[solver_count:formula_count]
                    ):
                        math_docs.discard("lecture")
                    report["warnings"].append(
                        "部分公式改用纯文本，publication.json 已保留原文，请核对 " + "、".join(sorted(failed))
                    )
                    write_expressions()
                    refresh_inputs()
                    pending.clear()
                    hits.difference_update(names[names.index(name)+1:])
                    for remaining in names[names.index(name)+1:]:
                        keys[remaining] = key_for(remaining)
            # Only require math font embedding on documents that actually contain SymPy display math
            doc_has_math = name in math_docs
            stats[name] = inspect_pdf(
                dest / (name + ".pdf"),
                expect_math=doc_has_math,
                strict_open_fonts=open_license_fonts,
            )

            if preview:
                from .pdf_qa import review_sheets
                sheets = review_sheets(dest / (name + ".pdf"), dest / "review")
                stats[name]["review_sheets"] = [str((out / "review" / f.name).absolute()) for f in sheets]
            sparse = stats[name].get("sparse_review")
            if sparse:
                report["warnings"].append(
                    f"{name}.pdf 第 {sparse} 页正文稀少，请核对分页或答题留白"
                )
            # Store only after the full inherited PDF quality check passes.
            if cacheable and name not in hits:
                _write_typst_cache(cache_key, name, (dest / (name + ".pdf")).read_bytes())

        # Persist materialized visual assets alongside exported PDFs for full provenance
        if asset_files or figure_map or diagrams:
            out_assets = dest / "assets"
            out_assets.mkdir()
            for fname in [*asset_files.values(), *figure_map.values(), *diagrams]:
                shutil.copy(work / fname, out_assets / fname)

        (dest / "publication.json").write_text(
            publication.model_dump_json(indent=2), encoding="utf-8"
        )
        (dest / "audit.json").write_text(
            json.dumps(
                dict(
                    report,
                    publication_fingerprint=publication.fingerprint(),
                    generated_diagrams=diagrams,
                    materialized_assets=sorted(asset_files.keys()),
                    crops=[
                        dict(
                            file="assets/" + fname,
                            sha256=sha((work / fname).read_bytes()),
                            unit=pack.topics[i].refs[j].unit,
                            box=pack.topics[i].refs[j].crop,
                        )
                        for (i, j), fname in figure_map.items()
                    ],
                    fonts=dict(
                        sans=sans,
                        serif=serif,
                        open_license=open_license_fonts,
                        latin_serif="Libertinus Serif",
                        math="New Computer Modern Math",
                    ),
                    output=stats,
                ),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        if extras:
            extras(dest)
        if os.path.lexists(out):
            raise ValueError("目标已存在")
        if os.name == "nt":
            for delay in (0.0, 0.2, 0.5, 1.0):
                if delay:
                    time.sleep(delay)
                try:
                    dest.rename(out)
                    break
                except PermissionError:
                    if delay == 1.0:
                        raise
        else:
            dest.rename(out)
    return stats
