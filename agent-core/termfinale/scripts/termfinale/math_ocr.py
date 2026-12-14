"""Optional CPU ONNX Math Formula OCR adapter (RapidLaTeXOCR, Apache-2.0).

Converts cropped formula images or scanned formula regions into LaTeX strings
marked explicitly with 'ocr_unverified'. Gracefully degrades when rapid_latex_ocr
is not installed or local ONNX weights are unavailable (never crashes offline).
"""

from __future__ import annotations

from importlib.util import find_spec
from typing import Any

_ENGINE: Any = None
_ENGINE_FAILED = False


def has_math_ocr() -> bool:
    """Return True if rapid_latex_ocr is importable in the active environment."""
    return find_spec("rapid_latex_ocr") is not None


def _get_engine() -> Any | None:
    global _ENGINE, _ENGINE_FAILED
    if _ENGINE is not None:
        return _ENGINE
    if _ENGINE_FAILED or not has_math_ocr():
        return None
    try:
        from rapid_latex_ocr import LaTeXOCR

        _ENGINE = LaTeXOCR()
        return _ENGINE
    except Exception:
        _ENGINE_FAILED = True
        return None


def recognize_formula_image(image_bytes: bytes) -> dict[str, Any]:
    """Recognize a mathematical formula image into LaTeX using RapidLaTeXOCR.

    Returns a structured dict:
      {"ok": bool, "latex": str | None, "engine": str, "flags": list[str], "error": str | None}
    """
    if not image_bytes:
        return {
            "ok": False,
            "latex": None,
            "engine": "rapid-latex-ocr",
            "flags": ["ocr_unverified"],
            "error": "图像字节为空",
        }
    if not has_math_ocr():
        return {
            "ok": False,
            "latex": None,
            "engine": "none",
            "flags": ["ocr_unverified"],
            "error": "未安装可选公式 OCR 依赖（rapid-latex-ocr）",
        }
    engine = _get_engine()
    if engine is None:
        return {
            "ok": False,
            "latex": None,
            "engine": "rapid-latex-ocr",
            "flags": ["ocr_unverified"],
            "error": "RapidLaTeXOCR 引擎初始化失败（可能缺少本地 ONNX 权重）",
        }
    try:
        res = engine(image_bytes)
        latex = res[0] if isinstance(res, tuple) else str(res)
        latex = (latex or "").strip()
        if not latex:
            return {
                "ok": False,
                "latex": None,
                "engine": "rapid-latex-ocr",
                "flags": ["ocr_unverified"],
                "error": "未识别出有效公式",
            }
        return {
            "ok": True,
            "latex": latex,
            "engine": "rapid-latex-ocr",
            "flags": ["formula_ocr", "ocr_unverified"],
            "error": None,
        }
    except Exception as exc:
        return {
            "ok": False,
            "latex": None,
            "engine": "rapid-latex-ocr",
            "flags": ["ocr_unverified"],
            "error": f"公式 OCR 失败: {exc}",
        }
