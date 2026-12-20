"""Offline local ASR. Checkpoint complete chunks in a private working directory."""

import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import wave
from tempfile import TemporaryDirectory

from .captions import parse
from .documents import _file_sha256
from .guidance import store


def binary(name):
    exe = shutil.which(name)
    if not exe or not Path(exe).is_absolute():
        raise ValueError(f"缺少可选组件 {name}，可改用现有字幕。")
    return exe


def run(command, timeout):
    try:
        result = subprocess.run(
            command, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        raise ValueError(
            f"{Path(command[0]).name} 超时，可从已完成片段继续。"
        ) from None
    if result.returncode:
        raise ValueError(
            f"{Path(command[0]).name} 处理失败，请核对媒体格式、可用空间与本地模型。"
        )
    return result.stdout


def local_args(source):
    if source.is_symlink() or not source.is_file():
        raise ValueError("需要本地普通媒体文件")
    return [
        "-protocol_whitelist",
        "file",
        "-format_whitelist",
        "mov,matroska,webm,mp3,wav,flac,aac,ogg,aiff,avi,flv,mpegts",
        "-i",
        str(source.resolve()),
    ]


def speech(source, cache, model, language, terms="", notices=None):
    if not model or not model.is_file():
        raise ValueError(
            "没有可用字幕。请提供 SRT/VTT、已转写文稿，或配置 Whisper 本地模型。"
        )
    if language not in ("zh", "en", "ja", "auto"):
        raise ValueError("不支持该语言")
    args = local_args(source)
    length = float(
        run(
            [
                binary("ffprobe"),
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                *args,
            ],
            30,
        ).strip()
    )
    if not 0 < length <= 86400:
        raise ValueError("无法确认时长或超过 24 小时，请分集导入。")
    identity = f"{_file_sha256(source)}:{_file_sha256(model)}:{language}:{terms}"
    folder = cache / hashlib.sha256(identity.encode()).hexdigest()
    if folder.is_symlink():
        raise ValueError("缓存位置不能是链接")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)

    def track(offset, cues):
        if not cues and notices is not None:
            notices.append(f"第 {offset // 300 + 1} 段未识别到语音，请核对原画面。")
        result.extend(cues)

    result = []
    with TemporaryDirectory() as td:
        base = Path(td) / "chunk"
        for offset in range(0, math.ceil(length), 300):
            part = folder / f"{offset}.json"
            if part.is_symlink():
                raise ValueError("缓存不能是链接")
            if part.is_file():
                track(offset, json.loads(part.read_text(encoding="utf8")))
                continue
            print(
                f"本地转写 {offset // 300 + 1}/{math.ceil(length / 300)}",
                file=sys.stderr,
                flush=True,
            )
            wav = base.with_suffix(".wav")
            run(
                [
                    binary("ffmpeg"),
                    "-v",
                    "error",
                    "-nostdin",
                    "-y",
                    "-ss",
                    str(offset),
                    *args,
                    "-t",
                    "300",
                    "-vn",
                    "-ar",
                    "16000",
                    "-ac",
                    "1",
                    str(wav),
                ],
                100,
            )
            with wave.open(str(wav), "rb") as audio:
                silent = not any(any(audio.readframes(16000)) for _ in range(300))
            if silent:
                store(part, [])
                track(offset, [])
                continue
            prefix = base.with_name(f"asr-{offset}")
            run(
                [
                    binary("whisper-cli"),
                    "-m",
                    str(model.resolve()),
                    "-f",
                    str(wav),
                    "-l",
                    language,
                    *(["--prompt", terms[:320]] if terms else []),
                    "-osrt",
                    "-of",
                    str(prefix),
                ],
                1200,
            )
            transcript = prefix.with_suffix(".srt")
            if not transcript.is_file():
                raise ValueError(
                    f"第 {offset // 300 + 1} 段没有可识别语音，无法确认完整性。"
                )
            cues = (
                [
                    [a + offset * 1000, b + offset * 1000, t]
                    for a, b, t in parse(transcript)
                ]
                if transcript.stat().st_size
                else []
            )
            store(part, cues)
            track(offset, cues)
    if not result:
        raise ValueError("未检测到可用语音，请提供字幕或板书截图。")
    return result


def _download_stream(
    stream_url, dest, *, ua, referer=None, extra_headers=None, follow_redirects=False
):
    exe = binary("curl")
    cmd = [
        exe,
        "-q",
        "--silent",
        "--fail",
        "--max-time",
        "300",
        "--max-filesize",
        str(1024**3),
        "--proto",
        "=https",
        "--globoff",
        "-A",
        ua,
    ]
    if follow_redirects:
        cmd.extend(["-L", "--max-redirs", "4"])
    if referer:
        cmd.extend(["-H", f"Referer: {referer}"])
    for item in extra_headers or ():
        cmd.extend(["-H", item])
    cmd.extend(["-o", str(dest), "--", stream_url])
    result = subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        timeout=330,
    )
    if result.returncode or not dest.is_file() or not 0 < dest.stat().st_size <= 1024**3:
        dest.unlink(missing_ok=True)
        return None
    return dest


def _fetch_bili_media(url, folder, video=False):
    import re
    from urllib.parse import parse_qsl, urlencode, urlsplit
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
    st, _, raw = share._http_get(
        f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}",
        ua=share.UA_DESKTOP,
        referer=referer,
        headers=headers,
        timeout=8,
        max_size=2 * 1024 * 1024,
    )
    if st != "200":
        return None
    vdata = json.loads(raw.decode("utf8")).get("data") or {}
    pages = vdata.get("pages") or []
    cid = pages[page_num - 1]["cid"] if 1 <= page_num <= len(pages) else vdata.get("cid")
    if not cid:
        return None
    params = {"bvid": bvid, "cid": cid, "qn": 64, "fnval": 1 if video else 16}
    signed = share.bili_wbi_sign(params, headers)
    st2, _, raw2 = share._http_get(
        "https://api.bilibili.com/x/player/wbi/playurl?" + urlencode(signed),
        ua=share.UA_DESKTOP,
        referer=referer,
        headers=headers,
        timeout=8,
        max_size=2 * 1024 * 1024,
    )
    if st2 != "200":
        return None
    pdata = json.loads(raw2.decode("utf8")).get("data") or {}
    candidates = []
    if video:
        for item in pdata.get("durl") or []:
            if item.get("url"):
                candidates.append(item["url"])
            for bu in item.get("backup_url") or ():
                candidates.append(bu)
    else:
        for item in (pdata.get("dash") or {}).get("audio") or []:
            u = item.get("baseUrl") or item.get("base_url")
            if u:
                candidates.append(u)
            for bu in item.get("backupUrl") or item.get("backup_url") or ():
                candidates.append(bu)
        for item in pdata.get("durl") or []:
            if item.get("url"):
                candidates.append(item["url"])
            for bu in item.get("backup_url") or ():
                candidates.append(bu)
    target = folder / "lesson.media"
    extra = ["Origin: https://www.bilibili.com", "Range: bytes=0-"]
    for cand in list(dict.fromkeys(candidates))[:8]:
        u = urlsplit(cand)
        if u.scheme != "https" or not re.fullmatch(
            r"[A-Za-z0-9.-]+\.(?:bilivideo\.(?:com|cn)|hdslb\.com|akamaized\.net)",
            u.netloc,
        ):
            continue
        got = _download_stream(
            cand, target, ua=share.UA_DESKTOP, referer=referer, extra_headers=extra
        )
        if got:
            return got
    return None


def _fetch_douyin_media(url, folder):
    import re
    from urllib.parse import urlsplit
    from . import share

    parts = urlsplit(url)
    if "douyin.com" not in parts.netloc:
        return None
    _, raw = share.public_page(url)
    meta = share.douyin_metadata(raw)
    if not meta or not meta.get("play_urls"):
        return None
    target = folder / "lesson.media"
    for cand in meta["play_urls"][:3]:
        u = urlsplit(cand)
        if u.scheme != "https" or not re.fullmatch(
            r"[A-Za-z0-9.-]+\.(?:snssdk\.com|douyinvod\.com|zjcdn\.com|bytecdn\.cn|bytedance\.com|amemv\.com)",
            u.netloc,
        ):
            continue
        got = _download_stream(cand, target, ua=share.UA_MOBILE, follow_redirects=True)
        if got:
            return got
    return None


def fetch_media(url, folder, video=False):
    """Only request public media, with a fixed name and no plugin or browser configuration."""
    try:
        got = _fetch_bili_media(url, folder, video=video) or _fetch_douyin_media(url, folder)
        if got:
            return got
    except (ValueError, OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        pass
    fmt = "best[height<=720]/best" if video else "bestaudio/best"
    try:
        result = subprocess.run(
            [
                binary("yt-dlp"),
                "--ignore-config",
                "--no-plugin-dirs",
                "--no-cache-dir",
                "--no-playlist",
                "--socket-timeout",
                "8",
                "--retries",
                "1",
                "--extractor-retries",
                "1",
                "--max-filesize",
                "1G",
                "-f",
                fmt,
                "-o",
                "lesson.media",
                "--",
                url,
            ],
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=360,
        )
    except subprocess.TimeoutExpired:
        raise ValueError("媒体读取超时。可提供本地视频或字幕继续。") from None
    target = folder / "lesson.media"
    if result.returncode or not target.is_file() or target.stat().st_size > 1024**3:
        raise ValueError(
            "未取得可用媒体，可能需要验证或超过 1 GiB。请使用宿主可见文稿或本地文件。"
        )
    return target


def frames(source, folder):
    args = local_args(source)
    folder.mkdir()
    # ffmpeg scene selection at low sample rate, bounded output for long lectures.
    run(
        [
            binary("ffmpeg"),
            "-nostdin",
            "-loglevel",
            "error",
            *args,
            "-an",
            "-vf",
            "fps=1/3,scale='min(1024,iw)':-2,select='isnan(prev_selected_t)+gt(scene,0.16)+gte(t-prev_selected_t,180)',settb=1/1",
            "-fps_mode",
            "vfr",
            "-enc_time_base",
            "1:1",
            "-frame_pts",
            "1",
            "-frames:v",
            "120",
            str(folder / "%09d.jpg"),
        ],
        600,
    )
    return sorted(folder.glob("*.jpg"))
