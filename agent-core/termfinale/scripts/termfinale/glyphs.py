"""Inspect glyphs actually addressed by Typst's embedded CJK CID subsets."""

from io import BytesIO
from pathlib import Path

from fontTools.cffLib import CFFFontSet
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont
from pdfminer.pdfdevice import PDFTextDevice
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.pdfpage import PDFPage
from pdfminer.pdftypes import resolve1


def _subset(spec):
    descriptor = resolve1(spec["FontDescriptor"])
    if "FontFile3" in descriptor:
        cff = CFFFontSet()
        cff.decompile(BytesIO(resolve1(descriptor["FontFile3"]).get_data()), None)
        face = cff[0]
        names = {int(n[3:]): n for n in face.charset if n.startswith("cid")}
        return lambda cid: face.CharStrings[names[cid]] if cid in names else None
    # TrueType Identity-H fonts can use either Identity or an explicit CID map.
    font = TTFont(BytesIO(resolve1(descriptor["FontFile2"]).get_data()))
    table = resolve1(spec.get("CIDToGIDMap"))
    mapping = table.get_data() if hasattr(table, "get_data") else None
    order = font.getGlyphOrder()
    glyphs = font.getGlyphSet()

    def lookup(cid):
        gid = (
            cid
            if mapping is None
            else int.from_bytes(mapping[2 * cid : 2 * cid + 2], "big")
        )
        return glyphs[order[gid]] if 0 < gid < len(order) else None

    return lookup


class _Resources(PDFResourceManager):
    def __init__(self):
        super().__init__()
        self.subsets = {}

    def get_font(self, objid, spec):
        font = super().get_font(objid, spec)
        if (
            "FontDescriptor" in spec
            and font not in self.subsets
            and any(
                family in str(spec.get("BaseFont"))
                for family in (
                    "SourceHan",
                    "NotoSans",
                    "NotoSerif",
                    "PingFang",
                    "Songti",
                    "Hiragino",
                    "STHeiti",
                    "STSong",
                    "YaHei",
                    "SimSun",
                    "SimHei",
                    "DengXian",
                    "WenQuanYi",
                )
            )
        ):
            self.subsets[font] = _subset(spec)
        return font


class _GlyphCheck(PDFTextDevice):
    def __init__(self, resources):
        super().__init__(resources)
        self.checked = set()

    def render_string(self, textstate, seq, ncs, graphicstate):
        font = textstate.font
        lookup = self.rsrcmgr.subsets.get(font)
        if lookup is None:
            return
        for run in seq:
            if not isinstance(run, bytes):
                continue
            for cid in font.decode(run):
                if (font, cid) in self.checked:
                    continue
                glyph = lookup(cid) if cid else None
                if glyph is None:
                    raise ValueError(f"中文字体缺字 {font.fontname} CID {cid}")
                text = font.to_unichr(cid)
                if text.isspace():
                    continue
                pen = RecordingPen()
                glyph.draw(pen)
                if not pen.value or "\ufffd" in text:
                    raise ValueError(f"中文字体空字形 {font.fontname} CID {cid}")
                self.checked.add((font, cid))


def inspect_glyphs(path: Path) -> int:
    resources = _Resources()
    check = _GlyphCheck(resources)
    interpreter = PDFPageInterpreter(resources, check)
    with path.open("rb") as f:
        for i, page in enumerate(PDFPage.get_pages(f), 1):
            try:
                interpreter.process_page(page)
            except Exception as exc:
                raise ValueError(
                    f"{path.name} 第 {i} 页无法验证中文字体字形 {exc}"
                ) from exc
    if not check.checked:
        raise ValueError(f"{path.name} 未验证任何中文字体字形")
    return len(check.checked)
