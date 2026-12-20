"""Read-only multimodal parsers for PDF, PPTX, and DOCX.

Extracts text, formulas, tables, notes, AND real traceable visual assets (PNG)
into an AssetRegistry, with optional OCR for scanned PDFs and optional headless
LibreOffice rendering for native PPTX vector/grouped diagrams.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import zipfile
from importlib.util import find_spec
from pathlib import Path
from typing import Literal
from pydantic import Field
from .assets import (
    AssetOrigin,
    AssetRecord,
    AssetStore,
    Regions,
    cache_root,
    assess_ocr_quality,
    extract_pdf_toc,
    has_soffice,
    has_tesseract,
    normalize_image_bytes,
    render_pdf_page,
    render_pdf_region,
    render_pptx_slides_via_soffice,
    run_tesseract_ocr,
)
from . import __version__
from .math_ocr import has_math_ocr, recognize_formula_image
from .profile_model import Record


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class Unit(Record):
    id: str
    file: str
    sha256: str
    location: str
    kind: Literal["text", "table", "figure", "formula", "notes", "page"]
    raw: str
    method: str
    state: Literal["ok", "review", "empty", "failed"]
    flags: list[str]
    detail: dict = Field(default_factory=dict)
    topics: list[str] = Field(default_factory=list)
    asset_id: str | None = None


class Ledger(Record):
    files: list[dict]
    units: list[Unit]
    conflicts: list[dict]
    assets: list[AssetRecord] = Field(default_factory=list)


def parse_page_spec(spec: str, total_pages: int | None = None, *, max_pages: int = 300) -> list[int]:
    """Parse 1-based page range spec like '1-40' or '86-98,120-135' into sorted unique page numbers."""
    text = (spec or "").strip()
    if not text:
        raise ValueError("页码范围不能为空")
    pages: set[int] = set()
    for part in text.split(","):
        seg = part.strip()
        if not seg:
            continue
        if "-" in seg:
            bits = seg.split("-")
            if len(bits) != 2 or not bits[0].strip().isdigit() or not bits[1].strip().isdigit():
                raise ValueError(f"非法页码范围：{seg}（示例：1-40 或 86-98,120-135）")
            a, b = int(bits[0].strip()), int(bits[1].strip())
            if a < 1 or b < a or b > 5000:
                raise ValueError(f"页码范围越界或倒序：{seg}")
            if (b - a + 1) > max_pages:
                raise ValueError(f"单次导入页数超过 {max_pages} 页上限，请按章缩小范围")
            pages.update(range(a, b + 1))
        else:
            if not seg.isdigit():
                raise ValueError(f"非法页码：{seg}")
            p = int(seg)
            if p < 1 or p > 5000:
                raise ValueError(f"页码越界：{seg}")
            pages.add(p)
        if len(pages) > max_pages:
            raise ValueError(f"单次导入页数超过 {max_pages} 页上限，请按章缩小范围")
    if not pages:
        raise ValueError("未解析到有效页码")
    ordered = sorted(pages)
    if total_pages is not None:
        if ordered[0] > total_pages:
            raise ValueError(f"指定页码 {ordered[0]} 超出 PDF 总页数 {total_pages}")
        ordered = [p for p in ordered if p <= total_pages]
    return ordered


def _extract_pdf_page_text_clean(p) -> tuple[str, int]:
    """Extract PDF page text while filtering out diagonal/rotated watermark characters.

    Only strips rotated glyphs when upright body text is present on the page,
    so sideways-rotated tables or landscape-rotated pages are never blanked out.
    """
    chars = getattr(p, "chars", None)
    if not chars:
        return p.extract_text() or "", 0

    def _is_rotated(c: dict) -> bool:
        mat = c.get("matrix")
        if mat and len(mat) >= 4:
            return abs(float(mat[1])) > 0.05 or abs(float(mat[2])) > 0.05
        return not c.get("upright", True)

    rotated_count = sum(1 for c in chars if _is_rotated(c))
    upright_count = len(chars) - rotated_count
    if rotated_count > 0 and upright_count >= 10:
        try:
            filtered = p.filter(
                lambda obj: obj.get("object_type") != "char" or not _is_rotated(obj)
            )
            return filtered.extract_text() or "", rotated_count
        except Exception:
            pass
    return p.extract_text() or "", 0


_NON_CONFLICT_KEYS = frozenset(
    {
        "证明", "证", "解", "解答", "注", "注意", "备注", "说明", "提示",
        "例如", "例", "例题", "推论", "引理", "定理", "命题", "定义",
        "性质", "公理", "结论", "小结", "总结", "思考", "练习", "习题",
        "作业", "答", "答案", "分析", "方法", "步骤", "参考", "出处",
        "proof", "solution", "remark", "note", "notes", "example", "hint",
        "theorem", "lemma", "corollary", "definition", "proposition",
        "exercise", "answer", "summary", "warning", "step", "case",
    }
)


def _validate_sources(paths: list[Path]) -> None:
    # Check before hashing: unsupported or oversized paths must never block a
    # cache lookup, and cache hits must respect the same rules as a fresh parse.
    if not 1 <= len(paths) <= 60:
        raise ValueError("请选择 1 至 60 个文件")
    total = 0
    _SUPPORTED = (
        ".pdf",
        ".pptx",
        ".docx",
        ".md",
        ".txt",
        ".srt",
        ".vtt",
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
    )
    for path in paths:
        suffix = path.suffix.lower()
        if (
            suffix not in _SUPPORTED
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ValueError("只接受本地 PDF、PPTX、DOCX、MD、TXT、SRT/VTT 或常见图片（PNG/JPG/WEBP）文件")
        total += path.stat().st_size
        if total > 256 * 1024 * 1024:
            raise ValueError("输入合计超过 256 MiB")


def _office_picture(blob, picture, unit):
    """Apply the picture-local DrawingML transform before encoding student assets."""
    fill = picture.find("{*}blipFill")
    rect = fill.find("{*}srcRect") if fill is not None else None
    transform = picture.find("{*}spPr/{*}xfrm")
    def fraction(side):
        value = rect.get(side, "0") if rect is not None else "0"
        return float(value[:-1])/100 if value.endswith("%") else float(value)/100000

    crop = tuple(fraction(side) for side in "ltrb")
    attrs = transform.attrib if transform is not None else {}
    opts = dict(crop=crop, flip_x=attrs.get("flipH") in ("true", "1"),
                flip_y=attrs.get("flipV") in ("true", "1"),
                rotation=float(attrs.get("rot", 0))/60000)
    if any(crop) or opts["flip_x"] or opts["flip_y"] or opts["rotation"]:
        unit.detail["picture_transform"] = opts
    return normalize_image_bytes(blob, **opts)


def _ingest_internal(
    paths: list[Path],
    *,
    assets_dir: Path | None = None,
    enable_ocr: bool = False,
    render_native_shapes: bool = True,
    regions: Regions | None = None,
    layout: bool = False,
    pages: str | None = None,
) -> tuple[Ledger, AssetStore]:
    if not 1 <= len(paths) <= 60:
        raise ValueError("请选择 1 至 60 个文件")
    out = Ledger(files=[], units=[], conflicts=[], assets=[])
    store = AssetStore(persist_dir=assets_dir)
    pending = {r.asset_id: r for r in regions.regions} if regions else {}
    seen: dict[str, str] = {}
    signatures: dict[str, tuple[str, str]] = {}

    for path in paths:
        suffix = path.suffix.lower()
        raw = path.read_bytes()
        digest = sha(raw)
        info: dict = dict(
            name=path.name,
            sha256=digest,
            format=suffix[1:],
            bytes=len(raw),
            duplicate_of=seen.get(digest),
        )
        out.files.append(info)
        if digest in seen:
            continue
        seen[digest] = path.name
        page_count = 0
        before = len(out.units)
        before_assets = len(store.records)
        base_method = {
            ".pdf": "pdfplumber",
            ".docx": "python-docx",
            ".pptx": "python-pptx",
            ".md": "markdown-text",
            ".txt": "plain-text",
            ".srt": "subtitle-cues",
            ".vtt": "subtitle-cues",
            ".png": "image-ingest",
            ".jpg": "image-ingest",
            ".jpeg": "image-ingest",
            ".webp": "image-ingest",
        }[suffix]

        def emit(
            where: str,
            kind: Literal["text", "table", "figure", "formula", "notes", "page"],
            text: str = "",
            flags=(),
            detail: dict | None = None,
            *,
            method_override: str | None = None,
            asset_id: str | None = None,
        ) -> Unit:
            tags = list(flags)
            if kind == "formula":
                tags.append("formula_visual_check")
            if kind == "figure" and "image_not_transcribed" not in tags:
                tags.append("image_not_transcribed")
            if re.search(r"\ufffd|\(cid:|[\x00-\x08]|锟斤拷|(?:[ÃÂâäåæçèé][\x80-\xbf]){3,}", text):
                tags.append("damaged_encoding")
            if re.search(r"\)0\s*(?:=|$)", text):
                tags.append("possible_lost_prime")
            if len(text) > 60000:
                text = text[:60000]
                tags.append("truncated")
            state: Literal["ok", "review", "empty", "failed"] = (
                "failed"
                if "parse_error" in tags
                else "review"
                if tags
                else "ok"
                if text.strip()
                else "empty"
            )
            if state == "empty":
                tags.append("no_text_layer")
            u = Unit(
                id=f"{digest[:16]}-{len(out.units) - before + 1}",
                sha256=digest,
                file=path.name,
                location=where,
                kind=kind,
                raw=text,
                method=method_override or base_method,
                state=state,
                flags=tags,
                detail=detail or {},
                asset_id=asset_id,
            )
            out.units.append(u)
            if kind == "text" and method_override != "opendataloader":
                for key, val in re.findall(
                    r"(?m)^\s*([\w ]{1,32})\s*[:：=]\s*([^\n]{1,100})$", text
                ):
                    key = key.strip()
                    if not key or key.lower() in _NON_CONFLICT_KEYS:
                        continue
                    old = signatures.get(key)
                    if old and old[1] != val.strip() and old[0] != u.id:
                        out.conflicts.append(
                            dict(key=key, units=[old[0], u.id], status="possible")
                        )
                    signatures[key] = (u.id, val.strip())
            return u

        def attach_asset(
            u: Unit,
            *,
            png_bytes: bytes,
            width: int,
            height: int,
            origin: AssetOrigin,
            alt_hint: str | None = None,
            bbox: list[float] | None = None,
        ) -> AssetRecord:
            rec = store.register(
                png_bytes=png_bytes,
                width=width,
                height=height,
                source_file=path.name,
                source_sha256=digest,
                source_location=u.location,
                unit_id=u.id,
                origin=origin,
                alt_hint=alt_hint,
                bbox=bbox,
            )
            u.asset_id = rec.id
            u.detail["asset_id"] = rec.id
            u.detail["pixels"] = [width, height]
            u.detail["sha256"] = rec.sha256
            if rec.rel_path:
                u.detail["rel_path"] = rec.rel_path
            return rec

        def table(where: str, cells: list[list]):
            emit(
                where,
                "table",
                "\n".join("\t".join(str(x or "") for x in row) for row in cells),
                ["check_cell_boundaries"],
                {"rows": cells},
            )

        def textblock(where: str, text: str):
            emit(where, "text", text)
            for line in text.splitlines():
                if re.search(r"[=∫√∑→²³]|\b(?:sin|cos|lim)\b", line):
                    emit(where, "formula", line, ["candidate_only"])

        try:
            stream = io.BytesIO(raw)
            if suffix in (".docx", ".pptx"):
                with zipfile.ZipFile(stream) as archive:
                    if (
                        len(archive.infolist()) > 4000
                        or sum(z.file_size for z in archive.infolist()) > 96 * 1024**2
                    ):
                        raise ValueError("office archive limit")
                stream.seek(0)

            if suffix in (".srt", ".vtt"):
                from . import captions

                cues = captions.parse(path)
                for start_ms, _, body in cues:
                    s = start_ms // 1000
                    stamp = f"{s // 3600:02}:{s // 60 % 60:02}:{s % 60:02}"
                    emit(f"T{stamp}", "text", f"[{stamp}] {body}")
                page_count = max(1, (cues[-1][1] // 300000) + 1)
            elif suffix in (".md", ".txt"):
                try:
                    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
                        decoded = raw.decode("utf-16")
                    else:
                        decoded = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    from charset_normalizer import from_bytes

                    # Very short GBK notes are often misidentified as Japanese.
                    try:
                        decoded = raw.decode("gb18030")
                        if not re.search(r"[\u4e00-\u9fff]", decoded):
                            raise ValueError
                    except ValueError:
                        best = from_bytes(raw).best()
                        decoded = str(best) if best is not None else raw.decode("utf-8", errors="replace")
                lines = decoded.splitlines()
                heading_stack: list[str] = []
                buf: list[str] = []
                start_ln = 1

                def _flush_md(end_ln: int):
                    if not buf:
                        return
                    chunk = "\n".join(buf).strip()
                    buf.clear()
                    if not chunk:
                        return
                    loc = f"L{start_ln}" if start_ln == end_ln else f"L{start_ln}-L{end_ln}"
                    emit(loc, "text", chunk, detail={"section": list(heading_stack)})
                    for ln in chunk.splitlines():
                        if re.search(r"[=∫√∑→²³]|\b(?:sin|cos|lim)\b", ln):
                            emit(loc, "formula", ln, ["candidate_only"])

                for idx_ln, ln in enumerate(lines, 1):
                    m_hd = re.match(r"^(#{1,4})\s+(.+?)\s*$", ln) if suffix == ".md" else None
                    if m_hd:
                        _flush_md(idx_ln - 1)
                        lvl = len(m_hd.group(1))
                        heading_stack = heading_stack[: lvl - 1] + [m_hd.group(2).strip()]
                        start_ln = idx_ln
                        buf.append(m_hd.group(2).strip())
                    elif not ln.strip():
                        _flush_md(idx_ln - 1)
                        start_ln = idx_ln + 1
                    else:
                        if not buf:
                            start_ln = idx_ln
                        buf.append(ln)
                _flush_md(len(lines))
            elif suffix in (".png", ".jpg", ".jpeg", ".webp"):
                png_b, iw, ih = normalize_image_bytes(raw, orient=True)
                u_img = emit(
                    "IMG1",
                    "figure",
                    flags=["image_source"],
                    detail={"sha256": sha(raw)},
                )
                attach_asset(
                    u_img,
                    png_bytes=png_b,
                    width=iw,
                    height=ih,
                    origin="image_file",
                    alt_hint=path.stem,
                )
                if enable_ocr and has_tesseract():
                    ocr_txt = run_tesseract_ocr(png_b)
                    if ocr_txt:
                        low_q, q_ratio = assess_ocr_quality(ocr_txt)
                        ocr_flags = ["image_source", "ocr_unverified"]
                        if low_q:
                            ocr_flags.append("ocr_low_quality")
                        emit(
                            "IMG1",
                            "text",
                            ocr_txt,
                            flags=ocr_flags,
                            method_override="tesseract-ocr",
                            detail={"ocr_readable_ratio": q_ratio},
                        )
                if enable_ocr and has_math_ocr():
                    f_res = recognize_formula_image(png_b)
                    if f_res["ok"] and f_res["latex"]:
                        emit(
                            "IMG1",
                            "formula",
                            f_res["latex"],
                            flags=["image_source", "formula_ocr", "ocr_unverified"],
                            method_override="rapid-latex-ocr",
                            detail={"engine": f_res["engine"]},
                        )
            elif suffix == ".pdf":
                import pdfplumber

                selected_pages: list[int] | None = None
                with pdfplumber.open(stream) as doc:
                    count = len(doc.pages)
                    info["pages"] = count
                    if pages is not None:
                        selected_pages = parse_page_spec(pages, total_pages=count, max_pages=300)
                        info["pages_selected"] = pages
                        info["pages_ingested"] = len(selected_pages)
                    elif count > 300:
                        toc_preview: list[dict] = []
                        try:
                            toc_info = extract_pdf_toc(raw, max_entries=40)
                            toc_preview = [
                                item for item in toc_info["toc"] if item["level"] <= 1
                            ][:20]
                        except Exception:
                            toc_preview = []
                        info["error"] = (
                            f"PDF 共 {count} 页，超过单份 300 页上限；"
                            "请先运行 tf toc 查看章节页码，再用 --pages 起始-结束 按章导入（保留原页码）"
                        )
                        emit(
                            "file",
                            "page",
                            flags=["parse_error", "page_limit"],
                            detail={
                                "reason": info["error"],
                                "page_count": count,
                                "toc_preview": toc_preview,
                            },
                        )
                        info.update(units=1, assets=0)
                        continue
                    page_count = count
                    page_indices = selected_pages if selected_pages is not None else list(range(1, count + 1))
                    for i in page_indices:
                        p = doc.pages[i - 1]
                        loc = f"P{i}"
                        try:
                            text, wm_filtered = _extract_pdf_page_text_clean(p)
                            pw = float(p.width) or 1.0
                            ph = float(p.height) or 1.0
                            is_scanned = len(text.strip()) < 15 and bool(p.images)
                            if not is_scanned:
                                u_txt = emit(
                                    loc,
                                    "text",
                                    text,
                                    detail={"watermark_chars_filtered": wm_filtered}
                                    if wm_filtered
                                    else None,
                                )
                                _ = u_txt
                                for line in text.splitlines():
                                    if re.search(r"[=∫√∑→²³]|\b(?:sin|cos|lim)\b", line):
                                        emit(loc, "formula", line, ["candidate_only"])
                            else:
                                # Scanned page: render full page asset and optionally run local OCR
                                page_png, rw, rh = render_pdf_page(
                                    raw, i - 1, scale=2.5
                                )
                                ocr_text = (
                                    run_tesseract_ocr(page_png)
                                    if enable_ocr and has_tesseract()
                                    else None
                                )
                                if ocr_text:
                                    low_q, q_ratio = assess_ocr_quality(ocr_text)
                                    ocr_flags = ["scanned_page", "ocr_unverified"]
                                    if low_q:
                                        ocr_flags.append("ocr_low_quality")
                                    u_ocr = emit(
                                        loc,
                                        "text",
                                        ocr_text,
                                        flags=ocr_flags,
                                        method_override="tesseract-ocr",
                                        detail={"ocr_readable_ratio": q_ratio},
                                    )
                                    attach_asset(
                                        u_ocr,
                                        png_bytes=page_png,
                                        width=rw,
                                        height=rh,
                                        origin="pdf_page_render",
                                        alt_hint=f"{path.name} {loc} 扫描页",
                                        bbox=[0.0, 0.0, 1.0, 1.0],
                                    )
                                else:
                                    u_scan = emit(
                                        loc,
                                        "figure",
                                        flags=["scanned_page", "no_text_layer"],
                                        detail={"scanned": True},
                                    )
                                    attach_asset(
                                        u_scan,
                                        png_bytes=page_png,
                                        width=rw,
                                        height=rh,
                                        origin="pdf_page_render",
                                        alt_hint=f"{path.name} {loc} 扫描页",
                                        bbox=[0.0, 0.0, 1.0, 1.0],
                                    )
                                if enable_ocr and has_math_ocr():
                                    f_res = recognize_formula_image(page_png)
                                    if f_res["ok"] and f_res["latex"]:
                                        emit(
                                            loc,
                                            "formula",
                                            f_res["latex"],
                                            flags=["scanned_page", "formula_ocr", "ocr_unverified"],
                                            method_override="rapid-latex-ocr",
                                            detail={"engine": f_res["engine"]},
                                        )
                            for pic in p.images:
                                x0 = max(0.0, min(1.0, float(pic["x0"]) / pw))
                                top = max(0.0, min(1.0, float(pic["top"]) / ph))
                                x1 = max(0.0, min(1.0, float(pic["x1"]) / pw))
                                bottom = max(0.0, min(1.0, float(pic["bottom"]) / ph))
                                u_fig = emit(
                                    loc,
                                    "figure",
                                    detail={
                                        "bbox": [
                                            float(pic[k])
                                            for k in ("x0", "top", "x1", "bottom")
                                        ],
                                        "bbox_frac": [
                                            round(x0, 4),
                                            round(top, 4),
                                            round(x1, 4),
                                            round(bottom, 4),
                                        ],
                                        "pixels": list(pic.get("srcsize") or []),
                                    },
                                )
                                # Materialize real embedded image region when valid area
                                if (
                                    not is_scanned
                                    and (x1 - x0) * pw >= 16
                                    and (bottom - top) * ph >= 16
                                ):
                                    try:
                                        png_b, iw, ih = render_pdf_region(
                                            raw, i - 1, (x0, top, x1, bottom), scale=3.0
                                        )
                                        attach_asset(
                                            u_fig,
                                            png_bytes=png_b,
                                            width=iw,
                                            height=ih,
                                            origin="pdf_embedded",
                                            alt_hint=f"{path.name} {loc} 内嵌插图",
                                            bbox=[x0, top, x1, bottom],
                                        )
                                    except Exception:
                                        u_fig.flags.append("asset_extract_failed")
                            tables = p.extract_tables()
                            for cells in tables:
                                table(loc, cells)
                            if (
                                not is_scanned
                                and not tables
                                and (
                                    len(p.lines) >= 4
                                    or re.search(r"(?m)^\s*(表\s*\d|Table \d)", text)
                                )
                            ):
                                emit(loc, "page", flags=["check_missing_table"])
                        except Exception:
                            emit(loc, "page", flags=["parse_error"])
                        finally:
                            p.close()

            elif suffix == ".pptx":
                from pptx import Presentation
                from pptx.enum.shapes import MSO_SHAPE_TYPE as T

                deck = Presentation(stream)
                native_diagram_units: list[tuple[int, Unit]] = []

                def walk_shapes(items, loc: str, slide_idx: int):
                    for s in items:
                        if s.shape_type == T.GROUP:
                            walk_shapes(s.shapes, loc, slide_idx)
                        elif s.has_table:
                            table(
                                loc, [[c.text for c in r.cells] for r in s.table.rows]
                            )
                        elif s.shape_type == T.PICTURE:
                            blob = s.image.blob
                            hint = getattr(s, "name", None)
                            u_fig = emit(
                                loc,
                                "figure",
                                detail={
                                    "sha256": sha(blob),
                                    "pixels": list(s.image.size),
                                    "shape_name": hint,
                                },
                            )
                            try:
                                png_b, iw, ih = _office_picture(blob, s._element, u_fig)
                                attach_asset(
                                    u_fig,
                                    png_bytes=png_b,
                                    width=iw,
                                    height=ih,
                                    origin="pptx_picture",
                                    alt_hint=hint,
                                )
                            except Exception:
                                u_fig.flags.append("asset_extract_failed")
                        elif s.has_text_frame and s.text.strip():
                            textblock(loc, s.text)
                        elif s.shape_type in (T.PLACEHOLDER, T.TEXT_BOX):
                            continue
                        else:
                            hint = getattr(s, "name", None)
                            u_shape = emit(
                                loc,
                                "figure",
                                flags=["inspect_shape"],
                                detail={"shape_name": hint, "native_shape": True},
                            )
                            native_diagram_units.append((slide_idx, u_shape))
                        for eq in s._element.xpath('.//*[local-name()="oMath"]'):
                            emit(
                                loc, "formula", "".join(eq.itertext()), ["office_math"]
                            )

                for i, slide in enumerate(deck.slides, 1):
                    loc = f"S{i}"
                    start = len(out.units)
                    walk_shapes(slide.shapes, loc, i - 1)
                    # Detect slides containing labeled vector diagrams (AUTO_SHAPE/GROUP/CONNECTOR/CHART)
                    diagram_shapes = [
                        s
                        for s in slide.shapes
                        if s.shape_type
                        in (T.AUTO_SHAPE, T.GROUP, T.LINE, T.CHART, T.FREEFORM)
                    ]
                    if len(diagram_shapes) >= 2 and not any(
                        idx == i - 1 for idx, _ in native_diagram_units
                    ):
                        u_diag = emit(
                            loc,
                            "figure",
                            flags=["native_diagram"],
                            detail={
                                "native_shape_count": len(diagram_shapes),
                                "native_shape": True,
                            },
                        )
                        native_diagram_units.append((i - 1, u_diag))
                    if len(out.units) == start:
                        emit(loc, "page")
                    if slide.has_notes_slide:
                        notes = slide.notes_slide.notes_text_frame
                        if notes and notes.text.strip():
                            emit(loc, "notes", notes.text)

                # Optionally render PPTX slides containing native vector shapes/charts via LibreOffice
                if native_diagram_units and render_native_shapes and has_soffice():
                    target_slides = sorted({idx for idx, _ in native_diagram_units})
                    rendered_slides = render_pptx_slides_via_soffice(
                        raw, target_slides, scale=2.0
                    )
                    attached_slides: dict[int, AssetRecord] = {}
                    for s_idx, u_shape in native_diagram_units:
                        if s_idx in attached_slides:
                            rec = attached_slides[s_idx]
                            u_shape.asset_id = rec.id
                            u_shape.detail["asset_id"] = rec.id
                            continue
                        if s_idx in rendered_slides:
                            png_b, rw, rh = rendered_slides[s_idx]
                            rec = attach_asset(
                                u_shape,
                                png_bytes=png_b,
                                width=rw,
                                height=rh,
                                origin="pptx_shape_render",
                                alt_hint=f"{path.name} S{s_idx + 1} 原生图形页",
                            )
                            attached_slides[s_idx] = rec

            else:
                from docx import Document
                from docx.oxml.ns import qn
                from docx.table import Table

                doc_obj = Document(stream)
                pi = ti = 0
                for item in doc_obj.iter_inner_content():
                    if isinstance(item, Table):
                        ti += 1
                        loc = f"T{ti}"
                        table(loc, [[c.text for c in r.cells] for r in item.rows])
                    else:
                        pi += 1
                        loc = f"¶{pi}"
                        if item.text.strip():
                            textblock(loc, item.text)
                    for draw in item._element.xpath(".//a:blip"):
                        rid = draw.get(qn("r:embed"))
                        part = doc_obj.part.related_parts.get(rid)
                        # Try to pull alt text / title from surrounding wp:docPr
                        alt_hint = None
                        doc_pr = draw.xpath("ancestor::w:drawing[1]//wp:docPr")
                        if doc_pr:
                            alt_hint = doc_pr[0].get("descr") or doc_pr[0].get("name")
                        u_fig = emit(
                            loc,
                            "figure",
                            detail={"sha256": sha(part.blob)} if part else {},
                        )
                        if part is not None:
                            try:
                                png_b, iw, ih = _office_picture(part.blob, draw.getparent().getparent(), u_fig)
                                attach_asset(
                                    u_fig,
                                    png_bytes=png_b,
                                    width=iw,
                                    height=ih,
                                    origin="docx_picture",
                                    alt_hint=alt_hint,
                                )
                            except Exception:
                                u_fig.flags.append("asset_extract_failed")
                    for eq in item._element.xpath('.//*[local-name()="oMath"]'):
                        emit(loc, "formula", "".join(eq.itertext()), ["office_math"])
        except Exception as error:
            emit(
                "file",
                "page",
                flags=["parse_error"],
                detail={"reason": type(error).__name__},
            )
        if len(out.units) == before:
            emit("file", "page")
        # Append only after native extraction. Existing unit and image IDs stay stable.
        if suffix == ".pdf":
            if layout:
                from .layout import extract

                if not page_count:
                    raise ValueError("无法确认 PDF 页数，取消版面增强")
                selected_set = set(selected_pages) if selected_pages is not None else None
                start = len(out.units)
                for page, kind, text, detail, uid in extract(raw, page_count):
                    if selected_set is not None and page not in selected_set:
                        continue
                    u = emit(
                        f"P{page}",
                        kind,
                        text,
                        flags=["layout_unverified"],
                        detail=detail,
                        method_override="opendataloader",
                    )
                    u.id = f"{digest[:16]}-layout-{uid}"
                    if len(out.units) > 12000:
                        raise ValueError("版面片段过多，请按章拆分")
                info["layout_units"] = len(out.units) - start
            for key, region in list(pending.items()):
                if region.source_sha256 != digest:
                    continue
                loc = f"P{region.page}"
                if not any(u.location == loc for u in out.units[before:]):
                    raise ValueError(f"图框页码无效 {loc}")
                png, width, height = render_pdf_region(
                    raw, region.page - 1, tuple(region.box)
                )
                unit = emit(
                    loc,
                    "figure",
                    flags=["selected_region"],
                    asset_id=key,
                    detail={"bbox_frac": region.box},
                )
                unit.id = key + "-unit"
                store.register(
                    png_bytes=png,
                    width=width,
                    height=height,
                    source_file=path.name,
                    source_sha256=digest,
                    source_location=loc,
                    unit_id=unit.id,
                    origin="pdf_crop",
                    region=region,
                )
                del pending[key]
        info["units"] = len(out.units) - before
        info["assets"] = len(store.records) - before_assets
        if len(out.units) > 12000 or sum(len(u.raw) for u in out.units) > 4_000_000:
            raise ValueError("资料过大，请按章拆分")

    if pending:
        raise ValueError("图框对应的 PDF 缺失或原件已变更")
    out.assets = store.records
    return out, store


# Bump when parser, OCR, asset extraction or normalization semantics change.
_INGEST_CACHE_SCHEMA = 4


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ingest_cache_key(
    paths: list[Path],
    *,
    enable_ocr: bool,
    render_native_shapes: bool,
    regions: Regions | None,
    layout: bool,
    pages: str | None,
) -> str:
    payload = {
        "schema": _INGEST_CACHE_SCHEMA,
        "version": __version__,
        "files": [
            {"name": path.name, "sha256": _file_sha256(path), "bytes": path.stat().st_size}
            for path in paths
        ],
        "pages": pages or "",
        "ocr": bool(enable_ocr),
        "render_native_shapes": bool(render_native_shapes),
        "layout": bool(layout),
        "regions": regions.model_dump_json() if regions else None,
        # Installing/changing an optional parser must not keep an old result.
        "deps": {
            "tesseract": has_tesseract(),
            "math_ocr": has_math_ocr(),
            "soffice": has_soffice(),
            "layout_package": find_spec("opendataloader_pdf") is not None,
            "java": bool(shutil.which("java")),
        },
    }
    return sha(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8"))


def _load_ingest_cache(key: str) -> tuple[Ledger, AssetStore] | None:
    entry = cache_root() / "ingest" / key
    try:
        ledger = Ledger.model_validate_json((entry / "ledger.json").read_bytes())
        store = AssetStore()
        for rec in ledger.assets:
            blob = (entry / f"{rec.id}.png").read_bytes()
            if sha(blob) != rec.sha256:
                return None
            store._blobs[rec.id] = blob
        store.records = list(ledger.assets)
        return ledger, store
    except Exception:
        return None


def _store_ingest_cache(key: str, ledger: Ledger, store: AssetStore) -> None:
    entry = cache_root() / "ingest" / key
    try:
        entry.mkdir(parents=True, exist_ok=True)
        for rec in ledger.assets:
            blob = store.get_bytes(rec.id)
            if blob is None:
                return
            tmp = entry / f"{rec.id}.{os.getpid()}.tmp"
            tmp.write_bytes(blob)
            os.replace(tmp, entry / f"{rec.id}.png")
        tmp = entry / f"ledger.{os.getpid()}.tmp"
        tmp.write_bytes(ledger.model_dump_json().encode("utf-8"))
        os.replace(tmp, entry / "ledger.json")
    except Exception:
        # Cache is an optimization only; a read-only cache must not break ingest.
        return


def _ingest_cached(
    paths: list[Path],
    *,
    assets_dir: Path | None,
    enable_ocr: bool,
    render_native_shapes: bool,
    regions: Regions | None,
    layout: bool,
    pages: str | None,
) -> tuple[Ledger, AssetStore]:
    _validate_sources(paths)
    # Reuse the content cache even when a host requests an image directory.
    # Always create fresh outputs, never cache user-specific paths.
    if assets_dir is not None:
        from .outputs import new_file
        target = AssetStore(persist_dir=assets_dir)
        ledger, cached = _ingest_cached(
            paths, assets_dir=None, enable_ocr=enable_ocr, render_native_shapes=render_native_shapes,
            regions=regions, layout=layout, pages=pages,
        )
        for rec in ledger.assets:
            if not re.fullmatch(r"(?:ast-[a-f0-9]{8}-[0-9]+|crop-[a-f0-9]{32})", rec.id):
                raise ValueError("图片资产编号无效")
            rec.rel_path = rec.id + ".png"
            with new_file(assets_dir / rec.rel_path) as tmp:
                tmp.write_bytes(cached.get_bytes(rec.id))
        target.records = list(ledger.assets)
        target._blobs = cached._blobs
        return ledger, target
    # If an optional --layout dependency is absent, let the real parser raise
    # its actionable Java/OpenDataLoader error instead of hiding it behind a hit.
    if (
        layout and not (find_spec("opendataloader_pdf") and shutil.which("java"))
    ):
        return _ingest_internal(
            paths,
            assets_dir=assets_dir,
            enable_ocr=enable_ocr,
            render_native_shapes=render_native_shapes,
            regions=regions,
            layout=layout,
            pages=pages,
        )
    key = _ingest_cache_key(
        paths,
        enable_ocr=enable_ocr,
        render_native_shapes=render_native_shapes,
        regions=regions,
        layout=layout,
        pages=pages,
    )
    hit = _load_ingest_cache(key)
    if hit is not None:
        return hit
    ledger, store = _ingest_internal(
        paths,
        assets_dir=None,
        enable_ocr=enable_ocr,
        render_native_shapes=render_native_shapes,
        regions=regions,
        layout=layout,
        pages=pages,
    )
    if not any(u.state == "failed" for u in ledger.units):
        _store_ingest_cache(key, ledger, store)
    return ledger, store


def ingest(
    paths: list[Path],
    *,
    assets_dir: Path | None = None,
    enable_ocr: bool = False,
    render_native_shapes: bool = True,
    regions: Regions | None = None,
    layout: bool = False,
    pages: str | None = None,
) -> Ledger:
    """Parse PDF, PPTX, and DOCX sources into a verifiable Ledger with visual assets."""
    ledger, _ = _ingest_cached(
        paths,
        assets_dir=assets_dir,
        enable_ocr=enable_ocr,
        render_native_shapes=render_native_shapes,
        regions=regions,
        layout=layout,
        pages=pages,
    )
    return ledger


def ingest_with_assets(
    paths: list[Path],
    *,
    assets_dir: Path | None = None,
    enable_ocr: bool = False,
    render_native_shapes: bool = True,
    regions: Regions | None = None,
    layout: bool = False,
    pages: str | None = None,
) -> tuple[Ledger, AssetStore]:
    """Parse sources and return both the Ledger and the live AssetStore for publishing."""
    return _ingest_cached(
        paths,
        assets_dir=assets_dir,
        enable_ocr=enable_ocr,
        render_native_shapes=render_native_shapes,
        regions=regions,
        layout=layout,
        pages=pages,
    )
