"""Convert authorized captions into a traceable Markdown source, never guess a video."""

from html import unescape
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import parse_qsl, urlencode, urlsplit

from .outputs import new_file

STAMP = r"(?:(\d{1,3}):)?([0-5]\d):([0-5]\d)[.,](\d{3})"
TIMING = re.compile(r"^" + STAMP + r"\s+-->\s+" + STAMP + r"(?:\s.*)?$")
LIMIT = 8 * 1024**2


def video_url(value, seconds=None):
    url = urlsplit(value)
    sites = {
        "www.youtube.com",
        "m.youtube.com",
        "youtube.com",
        "youtu.be",
        "www.bilibili.com",
        "bilibili.com",
        "b23.tv",
        "www.douyin.com",
        "v.douyin.com",
        "douyin.com",
        "m.bilibili.com",
        "www.zhihu.com",
        "zhuanlan.zhihu.com",
    }
    if (
        url.scheme != "https"
        or url.netloc not in sites
        or not re.fullmatch(r"/[a-zA-Z0-9_./-]+", url.path)
    ):
        raise ValueError(
            "只接受 B站、YouTube 或抖音的公开 HTTPS 视频链接，或提供 SRT/VTT"
        )
    params = {
        k: v
        for k, v in parse_qsl(url.query)
        if k in ("p", "v", "aid", "bvid") and re.fullmatch("[A-Za-z0-9_-]+", v)
    }
    if seconds is not None and url.netloc not in (
        "b23.tv",
        "www.douyin.com",
        "v.douyin.com",
    ):
        params["t"] = str(seconds)
    return url._replace(query=urlencode(params), fragment="").geturl()


def _bili_download(url, directory):
    """Fetch public Bilibili CC/AI subtitles via anonymous public API (no user cookies)."""
    import json
    from . import share

    resolved = share.resolve_short_url(url)
    parts = urlsplit(resolved)
    if "bilibili.com" not in parts.netloc:
        return None
    m = re.search(r"/video/(BV[A-Za-z0-9]+)", parts.path)
    if not m:
        return None
    bvid = m.group(1)
    page_num = 1
    for k, v in parse_qsl(parts.query):
        if k == "p" and v.isdigit() and int(v) >= 1:
            page_num = int(v)
            break
    headers = share.bili_visitor_headers()
    referer = f"https://www.bilibili.com/video/{bvid}/"
    status, _, raw = share._http_get(
        f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}",
        ua=share.UA_DESKTOP,
        referer=referer,
        headers=headers,
        timeout=8,
        max_size=2 * 1024 * 1024,
    )
    if status != "200":
        return None
    view = json.loads(raw.decode("utf8"))
    if view.get("code") != 0 or not isinstance(view.get("data"), dict):
        return None
    vdata = view["data"]
    pages = vdata.get("pages") or []
    cid = pages[page_num - 1]["cid"] if 1 <= page_num <= len(pages) else vdata.get("cid")
    if not cid:
        return None
    signed = share.bili_wbi_sign({"bvid": bvid, "cid": cid}, headers)
    status2, _, raw2 = share._http_get(
        "https://api.bilibili.com/x/player/wbi/v2?" + urlencode(signed),
        ua=share.UA_DESKTOP,
        referer=referer,
        headers=headers,
        timeout=8,
        max_size=2 * 1024 * 1024,
    )
    if status2 != "200":
        return None
    pdata = json.loads(raw2.decode("utf8")).get("data") or {}
    subs = (pdata.get("subtitle") or {}).get("subtitles") or []
    preferred = ("zh-Hans", "zh-CN", "zh", "ai-zh", "en", "ai-en")
    ranked = sorted(
        (s for s in subs if isinstance(s, dict) and s.get("subtitle_url")),
        key=lambda s: preferred.index(s.get("lan", "")) if s.get("lan", "") in preferred else len(preferred),
    )
    for sub in ranked:
        sub_url = sub["subtitle_url"].strip()
        if sub_url.startswith("//"):
            sub_url = "https:" + sub_url
        elif sub_url.startswith("http://"):
            sub_url = "https://" + sub_url[len("http://") :]
        sp = urlsplit(sub_url)
        if sp.scheme != "https" or not re.fullmatch(r"[A-Za-z0-9.-]+\.hdslb\.com", sp.netloc):
            continue
        st3, _, body3 = share._http_get(
            sub_url, ua=share.UA_DESKTOP, referer=referer, timeout=8, max_size=LIMIT
        )
        if st3 == "200" and body3:
            doc = json.loads(body3.decode("utf8"))
            if isinstance(doc, dict) and doc.get("body"):
                out = directory / f"lesson.{sub.get('lan', 'zh')}.bcc"
                out.write_bytes(body3)
                return out
    return None


def download(url, directory):
    try:
        bili_file = _bili_download(url, directory)
        if bili_file:
            return bili_file
    except (ValueError, OSError, subprocess.TimeoutExpired, KeyError):
        pass
    exe = shutil.which("yt-dlp")
    if not exe or not Path(exe).is_absolute():
        raise ValueError(
            "未取得公开字幕，且缺少可选的 yt-dlp。可直接提供 SRT/VTT，或授权后用本地语音识别。"
        )
    cmd = [
        exe,
        "--ignore-config",
        "--no-plugin-dirs",
        "--no-playlist",
        "--skip-download",
        "--socket-timeout",
        "8",
        "--retries",
        "1",
        "--extractor-retries",
        "1",
        "--no-cache-dir",
        "--write-subs",
        "--write-auto-subs",
        "--sub-langs",
        "zh-Hans,zh-CN,zh,en,ai-zh",
        "--sub-format",
        "vtt/srt",
        "-o",
        "lesson.%(ext)s",
        "--",
        url,
    ]
    try:
        result = subprocess.run(
            cmd,
            cwd=directory,
            timeout=45,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except subprocess.TimeoutExpired:
        raise ValueError("字幕读取超时，未分析视频。请提供 SRT 或 VTT。") from None
    for lang in ("zh-Hans", "zh-CN", "zh", "ai-zh", "en"):
        for ext in ("vtt", "srt"):
            f = directory / f"lesson.{lang}.{ext}"
            if f.is_file() and f.stat().st_size:
                return f
    error = result.stderr.lower()
    if any(
        message in error
        for message in (b"sign in", b"login", b"not a bot", b"403", b"412")
    ):
        reason = "平台要求验证或限制访问，不会读取浏览器凭据"
    elif result.returncode:
        reason = "链接或字幕获取失败，未分析视频"
    else:
        reason = "未取得支持语言的 SRT/VTT 字幕"
    raise ValueError(reason + "。请提供有权使用的字幕文件或课堂笔记。")


def embedded(source, directory):
    exe = shutil.which("ffmpeg")
    if not exe or not Path(exe).is_absolute():
        raise ValueError("提取内嵌字幕需要 ffmpeg，也可以直接提供 SRT/VTT")
    if source.is_symlink() or not source.is_file():
        raise ValueError("请选择本地视频文件")
    out = directory / "embedded.srt"
    try:
        result = subprocess.run(
            [
                exe,
                "-nostdin",
                "-loglevel",
                "error",
                "-protocol_whitelist",
                "file",
                "-format_whitelist",
                "mov,matroska,webm",
                "-i",
                str(source.resolve()),
                "-map",
                "0:s:0",
                "-c:s",
                "srt",
                "-fs",
                str(LIMIT),
                str(out),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=25,
        )
    except subprocess.TimeoutExpired:
        raise ValueError("提取字幕超时，请提供字幕文件") from None
    if result.returncode or not out.is_file() or not 0 < out.stat().st_size < LIMIT:
        raise ValueError(
            "未能提取首条文字字幕轨，请提供 SRT/VTT。未识别音频或烧录字幕。"
        )
    return out


def timestamp(parts):
    h, m, s, ms = parts
    return ((int(h or 0) * 60 + int(m)) * 60 + int(s)) * 1000 + int(ms)


def parse(source):
    if (
        source.suffix.lower() not in (".srt", ".vtt")
        or source.is_symlink()
        or not source.is_file()
        or source.stat().st_size > LIMIT
    ):
        raise ValueError("需要 8 MiB 内的本地 SRT 或 VTT 文件")
    text = source.read_text(encoding="utf-8-sig")
    cues = []
    for block in re.split(r"\n[ \t]*\n", text.strip()):
        lines = block.strip().splitlines()
        for i, line in enumerate(lines[:2]):
            match = TIMING.fullmatch(line.strip())
            if not match:
                continue
            start, end = timestamp(match.groups()[:4]), timestamp(match.groups()[4:])
            content = unescape(
                re.sub(r"<[^>\n]*>", "", " ".join(lines[i + 1 :]))
            ).strip()
            if not content or start >= end or (cues and start < cues[-1][0]):
                raise ValueError("字幕时间顺序、时长或正文异常，请检查后重试")
            if cues and cues[-1][2] == content and start <= cues[-1][1]:
                cues[-1] = (cues[-1][0], max(cues[-1][1], end), content)
            else:
                cues.append((start, end, content))
            break
        else:
            if "-->" in block:
                raise ValueError("存在无法解析的时间码，请修正后重试")
    if not cues:
        raise ValueError("无有效时间码，未生成笔记")
    return cues


def capture(a):
    url = video_url(a.url) if a.url else None
    with TemporaryDirectory() as tmp:
        source = a.file or download(url, Path(tmp))
        label = source.name
        if source.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm"):
            source = embedded(source, Path(tmp))
        if source.suffix.lower() == ".bcc":
            import json

            cues = bili_cues(json.loads(source.read_text(encoding="utf-8-sig")))
        else:
            cues = parse(source)
        lines = [
            "# 字幕时间轴",
            "",
            "来源：" + (url or label),
            "",
            "仅据字幕，未核对板书及画面。",
            "",
        ]
        for start, _, body in cues:
            s = start // 1000
            pos = f"{s // 3600:02}:{s // 60 % 60:02}:{s % 60:02}"
            link = f"[{pos}]({video_url(url, s)})" if url else f"[{pos}]"
            lines.extend([f"{link}  {body}", ""])
        if a.out.suffix.lower() != ".md":
            raise ValueError("时间轴请输出为新的 .md 文件")
        with new_file(a.out) as tmpfile:
            tmpfile.write_text("\n".join(lines), encoding="utf8")
        return dict(
            out=str(a.out),
            track=label,
            cues=len(cues),
            last_second=cues[-1][1] / 1000,
            visuals_checked=False,
        )


def bili_cues(data):
    """Bilibili BCC exports use seconds, not milliseconds. No danmaku fallback."""
    if not isinstance(data, dict) or not isinstance(data.get("body"), list):
        raise ValueError("请使用 B 站 BCC 字幕或 course2md 导出")
    cues = []
    for row in data["body"]:
        try:
            start, end = (int(float(row[key]) * 1000) for key in ("from", "to"))
            body = row["content"].strip()
        except (KeyError, AttributeError, TypeError, ValueError, OverflowError):
            raise ValueError("B 站字幕格式异常") from None
        if not body or start < 0 or end <= start or (cues and start < cues[-1][0]):
            raise ValueError("B 站字幕时间或内容异常")
        cues.append((start, end, body))
    if not cues:
        raise ValueError("字幕为空")
    return cues
