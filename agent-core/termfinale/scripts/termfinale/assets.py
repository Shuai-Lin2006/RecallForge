"""Multimodal visual asset extraction, normalization, and provenance registry.

Turns embedded images, PDF regions, scanned pages, and PPTX native diagrams from
PDF / PPTX / DOCX course files into real, normalized, traceable PNG assets with
stable IDs that can be reused across lectures, exams, answer keys, and cram sheets.
"""

from __future__ import annotations

import hashlib
import io
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Literal
from PIL import Image, ImageOps
from pydantic import Field, model_validator
from .profile_model import Record

Image.MAX_IMAGE_PIXELS = 40_000_000

AssetOrigin = Literal[
    "pdf_embedded",
    "pdf_crop",
    "pdf_page_render",
    "pptx_picture",
    "pptx_shape_render",
    "docx_picture",
    "image_file",
]


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class Region(Record):
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    page: int = Field(ge=1, le=5000)
    box: list[float] = Field(min_length=4, max_length=4)

    @model_validator(mode="after")
    def valid(self):
        x, y, right, bottom = self.box
        if not (0 <= x < right <= 1 and 0 <= y < bottom <= 1):
            raise ValueError("图框须为从左上到右下的归一化坐标")
        return self

    @property
    def asset_id(self):
        return "crop-" + sha256_bytes(self.model_dump_json().encode())[:32]


class Regions(Record):
    regions: list[Region] = Field(min_length=1, max_length=40)

    @model_validator(mode="after")
    def unique(self):
        if len({r.asset_id for r in self.regions}) != len(self.regions):
            raise ValueError("图框重复")
        return self


class AssetRecord(Record):
    id: str
    sha256: str
    source_file: str
    source_sha256: str
    source_location: str
    unit_id: str
    origin: AssetOrigin
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    rel_path: str | None = None
    alt_hint: str | None = None
    bbox: list[float] | None = None


def normalize_image_bytes(
    blob: bytes, *, min_side: int = 16, max_side: int = 2200
) -> tuple[bytes, int, int]:
    """Decode arbitrary raster bytes and normalize to print-safe opaque RGB PNG."""
    with Image.open(io.BytesIO(blob)) as im:
        im.load()
        w, h = im.size
        if min(w, h) < min_side:
            raise ValueError("图像尺寸过小")
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            rgb = bg
        else:
            rgb = im.convert("RGB")
        if max(rgb.size) > max_side:
            ratio = max_side / max(rgb.size)
            rgb = rgb.resize(
                (max(1, int(rgb.width * ratio)), max(1, int(rgb.height * ratio))),
                Image.Resampling.LANCZOS,
            )
        out = io.BytesIO()
        rgb.save(out, format="PNG", optimize=True)
        return out.getvalue(), rgb.width, rgb.height


def render_pdf_region(
    pdf_bytes: bytes,
    page_index: int,
    box_frac: tuple[float, float, float, float],
    *,
    scale: float = 3.5,
) -> tuple[bytes, int, int]:
    """Render a normalized [left, top, right, bottom] fraction of a PDF page to PNG."""
    import pypdfium2 as pdfium

    left, top, right, bottom = box_frac
    if not (0.0 <= left < right <= 1.0 and 0.0 <= top < bottom <= 1.0):
        raise ValueError("非法裁切框")
    with pdfium.PdfDocument(pdf_bytes) as doc:
        p = doc[page_index]
        w, h = p.get_size()
        if not (1 <= w <= 2400 and 1 <= h <= 2400):
            raise ValueError("原始页面尺寸超限")
        pil_img = p.render(
            scale=scale,
            crop=(left * w, (1.0 - bottom) * h, (1.0 - right) * w, top * h),
        ).to_pil()
        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        return normalize_image_bytes(buf.getvalue(), min_side=16)


def render_pdf_page(
    pdf_bytes: bytes, page_index: int, *, scale: float = 2.0
) -> tuple[bytes, int, int]:
    """Render a full PDF page to normalized RGB PNG (for scanned pages or inspection)."""
    import pypdfium2 as pdfium

    with pdfium.PdfDocument(pdf_bytes) as doc:
        p = doc[page_index]
        pil_img = p.render(scale=scale).to_pil()
        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        return normalize_image_bytes(buf.getvalue(), min_side=16)


def has_tesseract() -> bool:
    return bool(shutil.which("tesseract"))


def has_soffice() -> bool:
    return bool(shutil.which("soffice") or shutil.which("libreoffice"))


def extract_pdf_toc(pdf_bytes: bytes, *, max_entries: int = 300) -> dict:
    """Extract PDF page count and bookmark outline (1-based page numbers) without full text parse."""
    import pypdfium2 as pdfium

    with pdfium.PdfDocument(pdf_bytes) as doc:
        total_pages = len(doc)
        raw_items: list[dict] = []
        try:
            for item in doc.get_toc():
                if len(raw_items) >= max_entries:
                    break
                title = (item.get_title() or "").strip()
                if not title:
                    continue
                dest = item.get_dest()
                page_num = (dest.get_index() + 1) if dest is not None else None
                if page_num is not None and not (1 <= page_num <= total_pages):
                    page_num = None
                raw_items.append(
                    dict(level=int(item.level), title=title[:200], page=page_num)
                )
        except Exception:
            raw_items = []
    # Compute suggested end_page for each entry based on next same-or-higher-level heading
    for i, entry in enumerate(raw_items):
        p = entry["page"]
        if p is None:
            entry["end_page"] = None
            continue
        end_p = total_pages
        for nxt in raw_items[i + 1 :]:
            if nxt["page"] is not None and nxt["level"] <= entry["level"] and nxt["page"] >= p:
                end_p = max(p, nxt["page"] - 1) if nxt["page"] > p else p
                break
        entry["end_page"] = end_p
    return dict(page_count=total_pages, toc=raw_items)


def assess_ocr_quality(text: str) -> tuple[bool, float]:
    """Heuristic check for garbled OCR output on low-quality or handwritten scans.

    Returns (is_low_quality, readable_ratio).
    """
    stripped = "".join(text.split())
    if not stripped:
        return True, 0.0
    total = len(stripped)
    # Count CJK ideographs, ASCII alphanumerics, and common Chinese/math punctuation
    good = 0
    cjk = 0
    for ch in stripped:
        code = ord(ch)
        if 0x4E00 <= code <= 0x9FFF:
            good += 1
            cjk += 1
        elif ch.isalnum() or ch in ".,;:?!()[]{}+-*/=<>%°·，。；：？！（）【】《》、—":
            good += 1
    ratio = good / total
    # Detect classic Tesseract Latin-gibberish on Chinese scans: many isolated 1-2 char Latin fragments + junk symbols
    tokens = text.split()
    short_latin = sum(
        1
        for tok in tokens
        if tok.isascii() and len(tok) <= 2 and not tok.isdigit()
    )
    gibberish_latin = len(tokens) >= 12 and cjk == 0 and (short_latin / len(tokens)) > 0.55
    low_quality = ratio < 0.62 or gibberish_latin
    return low_quality, round(ratio, 3)


def _preprocess_for_ocr(png_bytes: bytes) -> bytes:
    """Enhance contrast on grayscale scan before local Tesseract OCR."""
    try:
        with Image.open(io.BytesIO(png_bytes)) as im:
            gray = ImageOps.autocontrast(im.convert("L"), cutoff=1)
            buf = io.BytesIO()
            gray.save(buf, format="PNG")
            return buf.getvalue()
    except Exception:
        return png_bytes


def run_tesseract_ocr(png_bytes: bytes, *, langs: str = "chi_sim+eng") -> str | None:
    """Optional local OCR adapter for scanned pages. Always flagged as unverified OCR."""
    exe = shutil.which("tesseract")
    if not exe:
        return None
    prepared = _preprocess_for_ocr(png_bytes)
    try:
        proc = subprocess.run(
            [exe, "stdin", "stdout", "-l", langs, "--psm", "3"],
            input=prepared,
            capture_output=True,
            timeout=25,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    if proc.returncode != 0:
        # Fallback to English-only if chi_sim language pack is absent
        try:
            proc = subprocess.run(
                [exe, "stdin", "stdout", "-l", "eng", "--psm", "3"],
                input=prepared,
                capture_output=True,
                timeout=25,
            )
        except (subprocess.TimeoutExpired, OSError):
            return None
        if proc.returncode != 0:
            return None
    text = proc.stdout.decode("utf-8", errors="replace").strip()
    return text or None


def render_pptx_slides_via_soffice(
    pptx_bytes: bytes, slide_indices: list[int], *, scale: float = 2.0
) -> dict[int, tuple[bytes, int, int]]:
    """Render PPTX slides with native shapes/grouped diagrams via isolated LibreOffice."""
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe or not slide_indices:
        return {}
    rendered: dict[int, tuple[bytes, int, int]] = {}
    try:
        with tempfile.TemporaryDirectory(prefix="tf_lo_") as tmp:
            tdir = Path(tmp)
            profile_dir = tdir / "lo_profile"
            profile_dir.mkdir()
            src = tdir / "deck.pptx"
            src.write_bytes(pptx_bytes)
            proc = subprocess.run(
                [
                    exe,
                    "--headless",
                    "--nologo",
                    "--nofirststartwizard",
                    f"-env:UserInstallation=file://{profile_dir}",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(tdir),
                    str(src),
                ],
                capture_output=True,
                text=True,
                timeout=45,
            )
            pdf_out = tdir / "deck.pdf"
            if proc.returncode != 0 or not pdf_out.is_file():
                return {}
            pdf_bytes = pdf_out.read_bytes()
            for idx in slide_indices:
                try:
                    rendered[idx] = render_pdf_page(pdf_bytes, idx, scale=scale)
                except Exception:
                    continue
    except (subprocess.TimeoutExpired, OSError):
        return {}
    return rendered


class AssetStore:
    """Deterministic registry that tracks and optionally persists extracted PNG assets."""

    def __init__(self, persist_dir: Path | None = None):
        self.persist_dir = persist_dir
        if self.persist_dir is not None:
            if self.persist_dir.is_symlink():
                raise ValueError("请指定独立图片目录")
            self.persist_dir.mkdir(parents=True, exist_ok=True)
            if any(self.persist_dir.iterdir()):
                raise ValueError("图片目录已有文件，请指定空目录")
        self.records: list[AssetRecord] = []
        self._blobs: dict[str, bytes] = {}
        self._seq_by_file: dict[str, int] = {}

    def register(
        self,
        *,
        png_bytes: bytes,
        width: int,
        height: int,
        source_file: str,
        source_sha256: str,
        source_location: str,
        unit_id: str,
        origin: AssetOrigin,
        alt_hint: str | None = None,
        bbox: list[float] | None = None,
        region: Region | None = None,
    ) -> AssetRecord:
        prefix = source_sha256[:8]
        seq = self._seq_by_file.get(prefix, 0) + 1
        self._seq_by_file[prefix] = seq
        asset_id = region.asset_id if region else f"ast-{prefix}-{seq:02d}"
        digest = sha256_bytes(png_bytes)
        rel_path: str | None = None
        if self.persist_dir is not None:
            fname = f"{asset_id}.png"
            from .outputs import new_file
            with new_file(self.persist_dir / fname) as temp:
                temp.write_bytes(png_bytes)
            rel_path = fname
        rec = AssetRecord(
            id=asset_id,
            sha256=digest,
            source_file=source_file,
            source_sha256=source_sha256,
            source_location=source_location,
            unit_id=unit_id,
            origin=origin,
            width=width,
            height=height,
            rel_path=rel_path,
            alt_hint=alt_hint.strip()[:160] if alt_hint and alt_hint.strip() else None,
            bbox=region.box
            if region
            else [round(x, 4) for x in bbox]
            if bbox is not None
            else None,
        )
        self.records.append(rec)
        self._blobs[asset_id] = png_bytes
        return rec

    def get_bytes(self, asset_id: str) -> bytes | None:
        return self._blobs.get(asset_id)

    def materialize(self, asset_id: str, dest_path: Path) -> bool:
        blob = self._blobs.get(asset_id)
        if blob is None:
            return False
        with dest_path.open("xb") as output:
            output.write(blob)
        return True
