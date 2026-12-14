"""Optional local OpenDataLoader PDF enrichment. Keep the native ledger authoritative."""

from __future__ import annotations

import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import tempfile


def _convert(raw):
    try:
        import opendataloader_pdf
    except ImportError as exc:
        raise ValueError(
            "请用 --with-layout 安装 OpenDataLoader PDF 并准备 Java 11+"
        ) from exc
    with tempfile.TemporaryDirectory() as work:
        source = Path(work) / "source.pdf"
        source.write_bytes(raw)
        try:
            opendataloader_pdf.convert(
                str(source),
                output_dir=work,
                format="json",
                quiet=True,
                image_output="off",
                reading_order="xycut",
                table_method="cluster",
                threads="1",
                timeout=90,
            )
            output = source.with_suffix(".json")
            if output.stat().st_size > 64 * 1024**2:
                raise ValueError("版面数据超限，请按章拆分")
            return json.loads(output.read_bytes())
        except (
            OSError,
            RuntimeError,
            subprocess.SubprocessError,
            json.JSONDecodeError,
        ) as exc:
            raise ValueError(
                "OpenDataLoader 版面解析失败，请检查 Java 11+ 和文件，或取消 --layout"
            ) from exc


def _walk(nodes, depth=0):
    if depth > 30:
        raise ValueError("PDF 版面嵌套过深")
    for node in nodes:
        yield node
        for key in ("kids", "list items"):
            yield from _walk(node.get(key, []), depth + 1)


def _tables(node):
    # Never attribute a multi-page table's entire content to the first page.
    grouped = {}
    for row in node.get("rows", []):
        for cell in row.get("cells", []):
            page = cell.get("page number", node.get("page number"))
            values = grouped.setdefault(page, [])
            text = " ".join(
                k["content"] for k in _walk(cell.get("kids", [])) if k.get("content")
            )
            values.append(
                dict(
                    row=cell.get("row number", row.get("row number")),
                    column=cell.get("column number"),
                    row_span=cell.get("row span", 1),
                    column_span=cell.get("column span", 1),
                    header=cell.get("is_header", False),
                    bbox=cell.get("bounding box"),
                    text=text,
                )
            )
    for page, cells in grouped.items():
        cells.sort(key=lambda c: (c["row"] or 0, c["column"] or 0))
        lines = {}
        for cell in cells:
            lines.setdefault(cell["row"], []).append(cell["text"])
        yield page, "\n".join("\t".join(row) for row in lines.values()), cells


def _extract_docling(raw, page_count):
    """Optional Java-free Docling adapter emitting the exact same Ledger contract."""
    from docling.document_converter import DocumentConverter

    tool = version("docling")
    with tempfile.TemporaryDirectory() as work:
        source = Path(work) / "source.pdf"
        source.write_bytes(raw)
        doc = DocumentConverter().convert(str(source)).document
        headings: dict[int, str] = {}
        order = 0
        for item, level in doc.iterate_items():
            order += 1
            prov = getattr(item, "prov", None) or []
            page = getattr(prov[0], "page_no", None) if prov else None
            if type(page) is not int or not 1 <= page <= page_count:
                continue
            label = str(getattr(item, "label", "text")).lower()
            if "table" in label and hasattr(item, "export_to_dataframe"):
                df = item.export_to_dataframe()
                content = "\n".join(
                    "\t".join(str(x) for x in row)
                    for row in [list(df.columns), *df.values.tolist()]
                )
                kind = "table"
            else:
                content = str(getattr(item, "text", "") or "").strip()
                if "header" in label or "title" in label:
                    depth = max(1, int(level or 1))
                    headings = {k: v for k, v in headings.items() if k < depth}
                    headings[depth] = content[:160]
                kind = "formula" if "formula" in label else "text"
            if not content.strip():
                continue
            bbox_obj = getattr(prov[0], "bbox", None)
            bbox = (
                [bbox_obj.l, bbox_obj.b, bbox_obj.r, bbox_obj.t]
                if bbox_obj is not None
                else None
            )
            detail = dict(
                engine="docling",
                label=label,
                order=order,
                section=list(headings.values()),
                version=tool,
                bbox=bbox,
                coordinates="pdf_points_bottom_left",
                element=getattr(item, "self_ref", None),
            )
            identity = json.dumps(
                [page, content, detail], sort_keys=True, ensure_ascii=False
            ).encode()
            yield page, kind, content, detail, hashlib.sha256(identity).hexdigest()[:24]


def extract(raw, page_count):
    try:
        data = _convert(raw)
    except ValueError as exc:
        try:
            import docling  # noqa: F401
        except ImportError:
            raise exc from None
        yield from _extract_docling(raw, page_count)
        return
    if data.get("number of pages") != page_count:
        raise ValueError("版面引擎返回的页数与原件不符")
    tool = version("opendataloader-pdf")
    headings = {}
    for order, node in enumerate(_walk(data.get("kids") or []), 1):
        label = node.get("type")
        text = node.get("content", "")
        if label == "heading" and text:
            depth = node.get("heading level") or 1
            headings = {k: v for k, v in headings.items() if k < depth}
            headings[depth] = text[:160]
        parts = (
            _tables(node)
            if label == "table"
            else [(node.get("page number"), text, None)]
        )
        for page, content, cells in parts:
            if not content.strip():
                continue
            if type(page) is not int or not 1 <= page <= page_count:
                raise ValueError("版面片段缺少有效页码")
            kind = {"table": "table", "formula": "formula", "equation": "formula"}.get(
                label, "text"
            )
            detail = dict(
                label=label,
                order=order,
                section=list(headings.values()),
                version=tool,
                bbox=node.get("bounding box")
                if page == node.get("page number")
                else None,
                coordinates="pdf_points_bottom_left",
                element=node.get("id"),
            )
            if cells is not None:
                detail["cells"] = cells
            identity = json.dumps(
                [page, content, detail], sort_keys=True, ensure_ascii=False
            ).encode()
            yield page, kind, content, detail, hashlib.sha256(identity).hexdigest()[:24]
