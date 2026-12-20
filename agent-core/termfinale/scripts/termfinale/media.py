"""Turn shared or local learning material into bounded, traceable sources for the tutor."""

import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import captions, share, speech
from .assets import run_tesseract_ocr
from .guidance import state_dir


def options(cmd):
    cmd.add_argument("source", help="公开分享文字、单个链接或本地文件")
    cmd.add_argument("--out", type=Path, required=True)
    cmd.add_argument(
        "--text", type=Path, help="宿主读到的可见正文或文稿，必须来自相同来源"
    )
    cmd.add_argument("--images", nargs="+", type=Path, help="按原顺序保存的图文页")
    cmd.add_argument(
        "--allow-media", action="store_true", help="经授权尝试读取公开视频的媒体文件"
    )
    cmd.add_argument("--model", type=Path, help="本地 whisper.cpp 模型")
    cmd.add_argument("--language", default="zh", choices=["zh", "en", "ja", "auto"])
    cmd.add_argument("--terms", default="", help="教材术语，用于本地语音识别")
    cmd.add_argument("--frames", action="store_true")
    cmd.add_argument("--ocr", action="store_true")
    cmd.add_argument(
        "--resume", action="store_true", help="在本机缓存分段文稿，供中断后继续"
    )


def clock(second):
    return f"{second // 3600:02}:{second // 60 % 60:02}:{second % 60:02}"


def from_course(path, doc):
    if doc.get("schema") != 1 or not doc.get("sections"):
        raise ValueError("需要 course2md 的 exports/structured.json")
    frames = path.parent.parent / "frames"
    known = {item["id"]: item.get("sha256") for item in doc.get("images", [])}
    # Do not import paths supplied by a document. Match only sibling slide image hashes.
    by_hash = {}
    if (
        frames.is_dir()
        and not frames.is_symlink()
        and path.name == "structured.json"
        and path.parent.name == "exports"
    ):
        for f in sorted(frames.glob("slide_*.jpg"))[:500]:
            if f.is_file() and not f.is_symlink() and f.stat().st_size <= 12 * 1024**2:
                by_hash[speech._file_sha256(f)] = f
    cues = []
    pics = []
    for block in doc["sections"]:
        for line in block.get("speech", []):
            start, end = (
                int(float(line["start"]) * 1000),
                int(float(line["end"]) * 1000),
            )
            if not 0 <= start < end or (
                doc.get("duration") and end > float(doc["duration"]) * 1000 + 1000
            ):
                raise ValueError("文稿时间与视频时长不符，请核对字幕和视频是否匹配")
            if line["text"].strip():
                cues.append((start, end, line["text"]))
        pic = by_hash.get(known.get(block.get("image_id")))
        if pic and len(pics) < 120:
            pics.append((clock(int(block["t"])), pic))
    return sorted(cues), pics


def read_source(path, stage, cache, model, a, notices):
    ext = path.suffix.lower()
    if not path.is_file() or path.is_symlink():
        raise ValueError("无法访问本地文件，请检查工作区和文件权限")
    if (
        ext in (".md", ".txt", ".vtt", ".srt", ".bcc", ".json")
        and path.stat().st_size > 16 * 1024**2
    ):
        raise ValueError("文本超过 16 MiB，请分章导入")
    if ext in (".md", ".txt"):
        return path.read_text(encoding="utf-8-sig").strip(), [], [], "正文"
    if ext in (".json", ".bcc"):
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(doc, dict) or "body" in doc or ext == ".bcc":
            return "", captions.bili_cues(doc), [], "B 站字幕"
        cues, pics = from_course(path, doc)
        return "", cues, pics, "course2md"
    if ext in (".vtt", ".srt"):
        return "", captions.parse(path), [], "字幕"
    if ext in (".png", ".jpg", ".jpeg", ".webp"):
        return "", [], [("第 1 张", path)], "图文"
    if ext not in (
        ".media",
        ".mp4",
        ".mov",
        ".mkv",
        ".webm",
        ".mp3",
        ".wav",
        ".flac",
        ".aac",
        ".aiff",
        ".m4a",
        ".ogg",
        ".avi",
        ".flv",
    ):
        raise ValueError("请使用音视频、字幕、图片、正文或 course2md 导出文件")
    kind = "内嵌字幕"
    try:
        cues = captions.parse(captions.embedded(path, stage))
    except ValueError:
        kind = "本地语音识别，需核对术语与数字"
        cues = speech.speech(path, cache, model, a.language, a.terms, notices)
    return "", cues, [], kind


def model_file(explicit=None):
    model = explicit or (
        Path(os.environ["RECALLFORGE_WHISPER_MODEL"])
        if os.environ.get("RECALLFORGE_WHISPER_MODEL")
        else None
    )
    if not model and (state_dir() / "whisper.bin").is_file():
        model = state_dir() / "whisper.bin"
    return model


def intake(a, stage, tmp):
    url = share.normalize(a.source) if "https://" in a.source else None
    if url:
        share.route(url)
    model = model_file(a.model)
    file = a.text or (None if url else Path(a.source))
    body, cues, pics, kind = "", [], [], "图文"
    notices = []
    if url and not file and not a.images:
        mode = share.route(url)
        douyin_info = None
        if mode != "video" or "douyin.com" in url:
            try:
                url, page = share.public_page(url)
                mode = share.route(url)
                if "douyin.com" in url:
                    douyin_info = share.douyin_metadata(page)
                body, pics = share.visible(page, mode, url, tmp, notices)
            except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
                if mode == "short":
                    try:
                        resolved = share.resolve_short_url(url)
                        resolved_mode = share.route(resolved)
                        if resolved_mode == "video":
                            url, mode = resolved, resolved_mode
                    except (ValueError, OSError, subprocess.TimeoutExpired):
                        pass
                if mode != "video":
                    raise ValueError(
                        "分享页无法打开，请用宿主读取可见正文或提供截图。"
                    ) from exc
            kind = "公开正文" if mode == "article" else "平台文稿"
        if not body and not pics and mode == "video" and "douyin.com" in url:
            if a.allow_media and model and model.is_file():
                file = speech.fetch_media(url, tmp, a.frames)
            else:
                hint = ""
                if douyin_info and (douyin_info.get("author") or douyin_info.get("desc")):
                    who = douyin_info.get("author") or "未知作者"
                    title = (douyin_info.get("desc") or "")[:40]
                    hint = f"（已核对公开作品：{who}《{title}》，但页面未提供完整文稿）"
                need = (
                    "如需对公开视频做本地语音识别，请确认后追加 --allow-media，或提供视频/字幕/截图。"
                    if model and model.is_file()
                    else "本机未配置本地语音模型，可用宿主查看原作品，或提供视频、字幕或截图。"
                )
                raise ValueError(f"没有读到抖音公开文稿{hint}。{need}")
        if not body and not pics and mode == "video" and file is None:
            try:
                file = captions.download(url, tmp)
            except ValueError as exc:
                if (
                    not a.allow_media
                    or not model
                    or not model.is_file()
                    or "验证" in str(exc)
                    or "超时" in str(exc)
                ):
                    raise
                file = speech.fetch_media(url, tmp, a.frames)
        if not (body or pics) and file is None:
            raise ValueError(
                "未读到可见正文。用宿主打开原作品，按顺序提供正文或图文页，不能只用标题。"
            )
    if file:
        body, cues, pics, kind = read_source(
            file, tmp, (state_dir() if a.resume else tmp) / "speech", model, a, notices
        )
        if a.frames and file.suffix.lower() in (
            ".media",
            ".mp4",
            ".mov",
            ".mkv",
            ".webm",
            ".avi",
            ".flv",
        ):
            try:
                shots = speech.frames(file, tmp / "shots")
                pics.extend((clock(int(f.stem)), f) for f in shots)
                notices.append(
                    f"抽取 {len(shots)} 张候选画面，最多 120 张，不能代替逐帧审阅。"
                )
            except (ValueError, OSError) as exc:
                notices.append("未获取画面：" + str(exc))
        elif a.frames and not pics:
            notices.append("只有文字证据，无同步画面；如需板书请提供本地视频或截图。")
    if a.images:
        first_page = len(pics) + 1
        pics.extend((f"第 {n} 张", f) for n, f in enumerate(a.images, first_page))
    if not (body or cues or pics):
        raise ValueError("没有可供学习的正文、字幕或图片。")
    if len(pics) > 120:
        raise ValueError("请将图片分为不超过 120 页一组")
    lines = ["# 学习来源 · " + kind, "", "来源：" + (url or file.name), ""]
    if body:
        lines.extend([body, ""])
    events = []
    for start, end, text in cues:
        s = start // 1000
        link = f"[{clock(s)}]({captions.video_url(url, s)})" if url else f"[{clock(s)}]"
        events.append((start, f"{link} {text}"))
    for n, (label, img) in enumerate(pics, 1):
        if (
            img.is_symlink()
            or not img.is_file()
            or img.stat().st_size > 20 * 1024**2
            or img.suffix.lower() not in (".png", ".webp", ".jpg", ".jpeg")
        ):
            raise ValueError("需要 20 MiB 内的常见图片")
        from PIL import Image, ImageOps

        dest = stage / f"page-{n:03}.png"
        with Image.open(img) as im:
            if im.width * im.height > 36000000:
                raise ValueError("图片过大，请缩小后再试")
            im.thumbnail((2000, 2000))
            ImageOps.exif_transpose(im).convert("RGB").save(dest)
        text = run_tesseract_ocr(dest.read_bytes()) if a.ocr else ""
        if a.ocr and not text:
            notices.append(label + " 无可靠 OCR，需看原图")
        pos = (
            sum(int(x) * mult for x, mult in zip(label.split(":"), (3600, 60, 1)))
            if ":" in label
            else 0
        )
        events.append(
            (
                pos * 1000,
                f"![{label}]({dest.name})"
                + ("\n\nOCR 待核对：" + text if text else ""),
            )
        )
    chapters = 0
    bucket = None
    for ms, entry in sorted(events, key=lambda pair: pair[0]):
        if cues and ms // 300000 != bucket:
            chapters += 1
            bucket = ms // 300000
            lines.extend(["## " + clock(bucket * 300), ""])
        lines.extend([entry, ""])
    if notices:
        lines.extend(["## 阅读时请留意", ""])
        lines.extend("- " + msg for msg in notices)
    (stage / "source.md").write_text("\n".join(lines), encoding="utf8")
    return dict(
        source=str(a.out / "source.md"),
        kind=kind,
        cues=len(cues),
        images=len(pics),
        warnings=notices,
        chapters=chapters,
        needs_teaching=True,
    )


def capture(a):
    if os.path.lexists(a.out):
        raise ValueError("请选择尚未使用的输出目录")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    # Stage all files, including image copies. Leave no half-written notes on failure.
    with TemporaryDirectory(dir=a.out.parent) as stage, TemporaryDirectory() as tmp:
        draft = Path(stage) / "result"
        draft.mkdir()
        result = intake(a, draft, Path(tmp))
        if os.path.lexists(a.out):
            raise ValueError("输出目录已存在")
        draft.rename(a.out)
        return result
