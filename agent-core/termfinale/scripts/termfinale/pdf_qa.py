"""Automated PDF visual, typographic, and print-compliance quality checks.

Verifies A4 geometry, embedded open-license fonts, CJK glyph completeness,
margin overflow, blank pages, heading orphans, and formula bounds, and renders
PNG page screenshots, multi-page thumbnails, and visual comparison sheets.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
import pdfplumber
from pdfminer.pdfdocument import PDFDocument
from pdfminer.pdfpage import PDFPage
from pdfminer.pdfparser import PDFParser
from pdfminer.pdftypes import resolve1
from .documents import sha
from .glyphs import CJK_FONT_NAMES, inspect_glyphs

A4_WIDTH_PT = 595.28
A4_HEIGHT_PT = 841.89

# Approved open-license font prefixes (SIL OFL 1.1 / GUST Font License / Bitstream Vera)
OPEN_LICENSE_FONT_PREFIXES = (
    "SourceHanSerif",
    "SourceHanSans",
    "NotoSerifCJK",
    "NotoSansCJK",
    "NotoSerifSC",
    "NotoSansSC",
    "LibertinusSerif",
    "NewCMMath",
    "NewCM",
    "NewComputerModern",
    "DejaVuSansMono",
    "STIXTwoMath",
)

_BAD_TEXT_RE = re.compile(
    r"\ufffd|\(cid:|\\(?:frac|begin|sqrt|alpha|beta|int|quad|qquad|left|right|mathbb|mathrm)\b"
)
_AI_SLOP_PDF_RE = re.compile(
    r"作为(?:一名|一个)?(?:人工智能|AI|语言模型|学习助手|复习助手)"
    r"|让我们一起来(?:学习|探索|看看)"
    r"|希望(?:以上|这[份些]).{0,10}对(?:你|您)有所帮助"
)
_HEADING_ORPHAN_RE = re.compile(
    r"^(?:第\s*\d+\s*章|\d+\.\d+\s+\S|[一二三四五六七八九十]+、|表\s*\d+\.\d+|参考出处|目\s*录|答案速查表|复习规划)"
)
_SOLUTION_ORPHAN_RE = re.compile(
    r"^(?:解|证明|【标准解答】|【标准解答与评分细则】)\s*[：:]?$"
)


def _decode_font_name(raw_name: Any) -> str:
    s = str(raw_name)
    if s.startswith("/"):
        s = s[1:]
    if s.startswith("'") and s.endswith("'"):
        s = s[1:-1]
    # Strip 6-letter subset tag like ABCDEF+FontName
    if len(s) > 7 and s[6] == "+" and s[:6].isupper():
        s = s[7:]
    return s


def _is_embedded_descriptor(desc: dict) -> bool:
    return any(k in desc for k in ("FontFile", "FontFile2", "FontFile3"))


def audit_pdf_fonts(path: Path) -> dict[str, Any]:
    """Inspect PDF font objects to verify embedding and open-license compliance."""
    found: dict[str, dict[str, Any]] = {}
    with path.open("rb") as fh:
        parser = PDFParser(fh)
        doc = PDFDocument(parser)
        for page in PDFPage.create_pages(doc):
            resources = resolve1(page.resources) or {}
            fonts = resolve1(resources.get("Font")) or {}
            for font_ref in fonts.values():
                fobj = resolve1(font_ref)
                if not isinstance(fobj, dict):
                    continue
                subtype = str(fobj.get("Subtype", ""))
                base_raw = fobj.get("BaseFont", "Unknown")
                base_name = _decode_font_name(base_raw)
                embedded = False
                if "DescendantFonts" in fobj:
                    descendants = resolve1(fobj["DescendantFonts"]) or []
                    for dref in descendants:
                        dobj = resolve1(dref)
                        if isinstance(dobj, dict) and "FontDescriptor" in dobj:
                            fd = resolve1(dobj["FontDescriptor"])
                            if isinstance(fd, dict) and _is_embedded_descriptor(fd):
                                embedded = True
                                if "FontName" in fd:
                                    base_name = _decode_font_name(fd["FontName"])
                elif "FontDescriptor" in fobj:
                    fd = resolve1(fobj["FontDescriptor"])
                    if isinstance(fd, dict) and _is_embedded_descriptor(fd):
                        embedded = True
                        if "FontName" in fd:
                            base_name = _decode_font_name(fd["FontName"])
                clean_key = re.sub(r"[\s_-]+", "", base_name)
                licensed = any(
                    clean_key.lower().startswith(p.lower())
                    for p in OPEN_LICENSE_FONT_PREFIXES
                )
                prev = found.get(base_name)
                found[base_name] = dict(
                    name=base_name,
                    subtype=subtype.lstrip("/"),
                    embedded=embedded and (prev["embedded"] if prev else True),
                    open_license=licensed,
                )
    entries = sorted(found.values(), key=lambda x: x["name"])
    unembedded = [e["name"] for e in entries if not e["embedded"]]
    unlicensed = [e["name"] for e in entries if not e["open_license"]]
    has_cjk = any(
        any(k in e["name"] for k in CJK_FONT_NAMES)
        for e in entries
    )
    has_math = any(
        any(k in e["name"] for k in ("NewCMMath", "NewComputerModern", "STIXTwoMath"))
        for e in entries
    )
    return dict(
        fonts=entries,
        all_embedded=not unembedded and bool(entries),
        unembedded=unembedded,
        all_open_license=not unlicensed and bool(entries),
        unlicensed=unlicensed,
        has_cjk=has_cjk,
        has_math=has_math,
    )


def _group_lines(chars: list[dict], y_tol: float = 2.5) -> list[dict]:
    if not chars:
        return []
    ordered = sorted(chars, key=lambda c: (round(c["top"] / y_tol), c["x0"]))
    lines: list[list[dict]] = []
    for ch in ordered:
        if not lines or abs(ch["top"] - lines[-1][0]["top"]) > y_tol:
            lines.append([ch])
        else:
            lines[-1].append(ch)
    result = []
    for grp in lines:
        grp.sort(key=lambda c: c["x0"])
        txt = "".join(c.get("text", "") for c in grp).strip()
        if not txt:
            continue
        result.append(
            dict(
                text=txt,
                x0=min(c["x0"] for c in grp),
                x1=max(c["x1"] for c in grp),
                top=min(c["top"] for c in grp),
                bottom=max(c["bottom"] for c in grp),
                max_size=max(float(c.get("size", 0)) for c in grp),
                fonts=sorted({str(c.get("fontname", "")) for c in grp}),
                max_hgap=max(
                    (b["x0"] - a["x1"] for a, b in zip(grp, grp[1:])), default=0.0
                ),
            )
        )
    return result


def inspect_pdf(
    path: Path,
    *,
    expect_math: bool = False,
    strict_open_fonts: bool = True,
) -> dict[str, Any]:
    """Run full visual & typographic quality gates on a generated PDF."""
    font_report = audit_pdf_fonts(path)
    if not font_report["all_embedded"]:
        raise ValueError(f"{path.name} 存在未嵌入字体: {font_report['unembedded']}")
    if strict_open_fonts and not font_report["all_open_license"]:
        raise ValueError(
            f"{path.name} 存在非开源许可白名单字体: {font_report['unlicensed']}"
        )
    if not font_report["has_cjk"]:
        raise ValueError(f"{path.name} 未检测到中文字体嵌入")
    if expect_math and not font_report["has_math"]:
        raise ValueError(f"{path.name} 未检测到专业数学字体嵌入")

    font_report["checked_cjk_font_glyphs"] = inspect_glyphs(path)
    pages_info: list[dict[str, Any]] = []
    orphan_issues: list[str] = []
    solution_orphan_issues: list[str] = []
    line_collision_issues: list[str] = []
    formula_issues: list[str] = []

    with pdfplumber.open(path) as doc:
        total_pages = len(doc.pages)
        if total_pages == 0:
            raise ValueError(f"{path.name} 为空文档")
        for i, page in enumerate(doc.pages, 1):
            w = float(page.width)
            h = float(page.height)
            if abs(w - A4_WIDTH_PT) > 2.5 or abs(h - A4_HEIGHT_PT) > 2.5:
                raise ValueError(f"{path.name} 第 {i} 页尺寸非 A4 ({w:.1f}x{h:.1f} pt)")
            text = page.extract_text() or ""
            stripped = text.strip()
            if len(stripped) < 25:
                raise ValueError(f"{path.name} 第 {i} 页为空白页或内容过少")
            if _BAD_TEXT_RE.search(text):
                raise ValueError(f"{path.name} 第 {i} 页存在缺字或未渲染标记")
            if _AI_SLOP_PDF_RE.search(text):
                raise ValueError(f"{path.name} 第 {i} 页包含 AI 套话或防御性免责声明")

            # Physical safe printable margin check (16pt left/right, 8pt top/bottom)
            overflow_chars = [
                c
                for c in page.chars
                if c["x0"] < 16
                or c["x1"] > w - 16
                or c["top"] < 8
                or c["bottom"] > h - 8
            ]
            if overflow_chars:
                sample = overflow_chars[0]
                raise ValueError(
                    f"{path.name} 第 {i} 页文字越界 (x0={sample['x0']:.1f}, x1={sample['x1']:.1f}, top={sample['top']:.1f}, bottom={sample['bottom']:.1f})"
                )

            for img in page.images:
                if (img["x0"] < 16 or img["x1"] > w-16 or img["top"] < 8
                        or img["bottom"] > h-8 or img["width"] <= 0 or img["height"] <= 0):
                    raise ValueError(f"{path.name} 第 {i} 页图片越界或尺寸无效，请检查原图和图框")

            # Inspect body lines (exclude header < 54pt and footer > h - 54pt)
            body_chars = [
                c for c in page.chars if 54 <= c["top"] <= h - 54 and c["x0"] >= 42
            ]
            body_lines = _group_lines(body_chars)

            # Heading orphan & solution-lead orphan check on non-final pages
            if i < total_pages and body_lines:
                last = body_lines[-1]
                if _HEADING_ORPHAN_RE.match(last["text"]) and last["bottom"] > h - 135:
                    orphan_issues.append(f"P{i}: {last['text'][:32]}")
                if _SOLUTION_ORPHAN_RE.match(last["text"]) and last["bottom"] > h - 135:
                    solution_orphan_issues.append(f"P{i}: {last['text']}")

            # Prose line-collision check (skip multi-column table/TOC rows with wide internal gap)
            prose_lines = [
                ln
                for ln in body_lines
                if len(ln["text"]) >= 8
                and ln["max_hgap"] < 28
                and not any(
                    mf in fn
                    for fn in ln["fonts"]
                    for mf in ("NewCMMath", "STIXTwoMath")
                )
            ]
            for prev_ln, curr_ln in zip(prose_lines, prose_lines[1:]):
                # Skip mixed-size characters sharing the same visual baseline
                if curr_ln["top"] - prev_ln["top"] < 4.5:
                    continue
                x_overlap = min(prev_ln["x1"], curr_ln["x1"]) - max(
                    prev_ln["x0"], curr_ln["x0"]
                )
                if x_overlap < 12:
                    continue
                gap = curr_ln["top"] - prev_ln["bottom"]
                if gap < -0.5:
                    line_collision_issues.append(
                        f"P{i}: gap={gap:.2f}pt between '{prev_ln['text'][:16]}' and '{curr_ln['text'][:16]}'"
                    )
                    break

            # Math / formula overflow check (ensure math font glyphs stay inside content box)
            math_chars = [
                c
                for c in page.chars
                if 54 <= c["top"] <= h - 54 and any(
                    mf in str(c.get("fontname", ""))
                    for mf in ("NewCMMath", "STIXTwoMath")
                )
            ]
            for mc in math_chars:
                if mc["x1"] > w - 36 or mc["x0"] < 36:
                    formula_issues.append(
                        f"P{i}: math glyph '{mc.get('text', '')}' at x={mc['x0']:.1f}..{mc['x1']:.1f}"
                    )
                    break

            v_fill = 0.0
            if body_lines:
                span = max(ln["bottom"] for ln in body_lines) - min(
                    ln["top"] for ln in body_lines
                )
                v_fill = round(min(1.0, span / max(1.0, h - 115.0)), 3)

            pages_info.append(
                dict(
                    page=i,
                    characters=len(stripped),
                    width=round(w),
                    height=round(h),
                    raster_images=len(page.images),
                    body_lines=len(body_lines),
                    vertical_fill=v_fill,
                )
            )

    if orphan_issues:
        raise ValueError(f"{path.name} 检测到标题孤行: {'; '.join(orphan_issues)}")
    if solution_orphan_issues:
        raise ValueError(
            f"{path.name} 检测到孤立解答引导词: {'; '.join(solution_orphan_issues)}"
        )
    if line_collision_issues:
        raise ValueError(
            f"{path.name} 检测到正文行距过挤/重叠: {'; '.join(line_collision_issues)}"
        )
    if formula_issues:
        raise ValueError(
            f"{path.name} 检测到公式越界或异常断裂: {'; '.join(formula_issues)}"
        )

    return dict(
        sha256=sha(path.read_bytes()),
        page_count=len(pages_info),
        pages=pages_info,
        sparse_review=[p["page"] for p in pages_info
                       if p["page"] > 1 and p["vertical_fill"] < 0.12 and p["body_lines"] <= 4],
        fonts=font_report,
        math_font_required=expect_math,
        checks=dict(
            a4_geometry=True,
            fonts_embedded=font_report["all_embedded"],
            open_license_fonts=font_report["all_open_license"],
            cjk_font_glyphs=font_report["checked_cjk_font_glyphs"] > 0,
            text_decoded=all(p["characters"] >= 25 for p in pages_info),
            no_text_overflow=True,
            no_raster_overflow=True,
            no_blank_pages=True,
            no_heading_orphans=True,
            no_orphan_solution_lead=True,
            no_line_collisions=True,
            no_formula_overflow=True,
        ),
    )


def render_pdf_pages(
    pdf_path: Path, out_dir: Path, *, scale: float = 2.0
) -> list[Path]:
    """Render every page of a PDF to PNG images using pypdfium2."""
    import pypdfium2 as pdfium

    out_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[Path] = []
    with pdfium.PdfDocument(pdf_path) as doc:
        for i in range(len(doc)):
            img = doc[i].render(scale=scale).to_pil()
            target = out_dir / f"{pdf_path.stem}_p{i + 1}.png"
            img.save(target)
            rendered.append(target)
    return rendered


def make_thumbnail_sheet(
    page_pngs: list[Path],
    out_path: Path,
    *,
    title: str = "",
    cols: int = 3,
    thumb_width: int = 440,
) -> Path:
    """Compose a multi-page thumbnail contact sheet for human visual review."""
    from PIL import Image, ImageDraw

    if not page_pngs:
        raise ValueError("没有可拼接的页面截图")
    imgs = [Image.open(p).convert("RGB") for p in page_pngs]
    scale_h = int(thumb_width * imgs[0].height / imgs[0].width)
    thumbs = [
        im.resize((thumb_width, scale_h), Image.Resampling.LANCZOS) for im in imgs
    ]

    cols = max(1, min(cols, len(thumbs)))
    rows = (len(thumbs) + cols - 1) // cols
    pad = 24
    header_h = 46 if title else 12
    label_h = 24
    canvas_w = pad + cols * (thumb_width + pad)
    canvas_h = header_h + pad + rows * (scale_h + label_h + pad)

    canvas = Image.new("RGB", (canvas_w, canvas_h), (244, 245, 247))
    draw = ImageDraw.Draw(canvas)
    if title:
        draw.text((pad, 14), title, fill=(24, 28, 34))

    for idx, th in enumerate(thumbs):
        r, c = divmod(idx, cols)
        x = pad + c * (thumb_width + pad)
        y = header_h + pad + r * (scale_h + label_h + pad)
        draw.rectangle(
            [x - 1, y - 1, x + thumb_width, y + scale_h],
            outline=(185, 190, 196),
            width=1,
        )
        canvas.paste(th, (x, y))
        draw.text(
            (x, y + scale_h + 5), f"Page {idx + 1} / {len(thumbs)}", fill=(70, 75, 82)
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    return out_path


def make_comparison_sheet(
    left_pngs: list[Path],
    right_pngs: list[Path],
    out_path: Path,
    *,
    title: str = "G1 vs G1.1",
    left_label: str = "G1 (Before)",
    right_label: str = "G1.1 (After)",
    page_width: int = 560,
) -> Path:
    """Create a side-by-side visual comparison sheet (G1 on left, G1.1 on right)."""
    from PIL import Image, ImageDraw

    rows = max(len(left_pngs), len(right_pngs))
    sample = Image.open(left_pngs[0] if left_pngs else right_pngs[0])
    page_h = int(page_width * sample.height / sample.width)
    pad = 24
    header_h = 56
    row_label_h = 22
    canvas_w = pad * 3 + page_width * 2
    canvas_h = header_h + pad + rows * (page_h + row_label_h + pad)

    canvas = Image.new("RGB", (canvas_w, canvas_h), (242, 244, 247))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 12), title, fill=(20, 24, 30))
    draw.text((pad, 34), f"{left_label} ({len(left_pngs)} pages)", fill=(110, 40, 40))
    draw.text(
        (pad * 2 + page_width, 34),
        f"{right_label} ({len(right_pngs)} pages)",
        fill=(20, 70, 120),
    )

    for r in range(rows):
        y = header_h + pad + r * (page_h + row_label_h + pad)
        for col, (pngs, tag) in enumerate(((left_pngs, "G1"), (right_pngs, "G1.1"))):
            x = pad + col * (page_width + pad)
            if r < len(pngs):
                im = (
                    Image.open(pngs[r])
                    .convert("RGB")
                    .resize((page_width, page_h), Image.Resampling.LANCZOS)
                )
                draw.rectangle(
                    [x - 1, y - 1, x + page_width, y + page_h],
                    outline=(170, 175, 182),
                    width=1,
                )
                canvas.paste(im, (x, y))
                draw.text(
                    (x, y + page_h + 4), f"{tag} - Page {r + 1}", fill=(65, 70, 78)
                )
            else:
                draw.rectangle(
                    [x, y, x + page_width, y + page_h],
                    fill=(232, 235, 239),
                    outline=(195, 200, 206),
                    width=1,
                )
                draw.text(
                    (x + 20, y + page_h // 2),
                    f"{tag} ended at page {len(pngs)}",
                    fill=(110, 115, 122),
                )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    return out_path


def review_sheets(path: Path, directory: Path) -> list[Path]:
    """Render final pages in bounded batches, including cache hits. Keep reviews private."""
    from PIL import Image, ImageDraw
    import pypdfium2 as pdfium

    directory.mkdir(exist_ok=True)
    output = []
    with pdfium.PdfDocument(path) as doc:
        for start in range(0, len(doc), 6):
            end = min(start + 6, len(doc))
            cols = min(2, end - start)
            canvas = Image.new("RGB", (cols * 520, ((end-start+1)//2) * 748), "#e5eaef")
            draw = ImageDraw.Draw(canvas)
            for i in range(start, end):
                row, col = divmod(i-start, cols)
                x, y = col*520 + 10, row*748 + 8
                page = doc[i]
                try:
                    bitmap = page.render(scale=500/page.get_width())
                    try:
                        canvas.paste(bitmap.to_pil(), (x, y))
                    finally:
                        bitmap.close()
                finally:
                    page.close()
                draw.text((x, y+714), f"{path.stem}   {i+1} / {len(doc)}", fill="#1a3448")
            target = directory / f"{path.stem}-{start+1:03d}-{end:03d}.jpg"
            canvas.save(target, quality=89)
            output.append(target)
    return output
