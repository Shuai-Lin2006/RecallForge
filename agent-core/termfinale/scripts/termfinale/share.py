"""Public education links. Parse visible article/transcript content, never cookies or private APIs."""

import gzip
import re
import shutil
import subprocess
from urllib.parse import parse_qs, urljoin, urlsplit
from pathlib import Path
from lxml import html
from .captions import video_url

MAX_PAGE = 5 * 1024 * 1024
SITES = {
    "b23.tv",
    "www.bilibili.com",
    "bilibili.com",
    "m.bilibili.com",
    "www.douyin.com",
    "douyin.com",
    "v.douyin.com",
    "youtu.be",
    "www.youtube.com",
    "youtube.com",
    "m.youtube.com",
    "www.zhihu.com",
    "zhuanlan.zhihu.com",
}


def normalize(value):
    matches = re.findall(r"https://[A-Za-z0-9._~:/?&%+=#-]+", value)
    if len(matches) != 1:
        raise ValueError("一次请提供一个 HTTPS 分享链接，可以直接粘贴整条分享文字。")
    parts = urlsplit(matches[0])
    if parts.netloc in (
        "www.iesdouyin.com",
        "www.douyin.com",
        "douyin.com",
        "m.douyin.com",
    ):
        match = re.fullmatch(r"/share/(video|slides|note)/(\d+)/?", parts.path)
        if match:
            section = "video" if match[1] == "video" else "note"
            return f"https://www.douyin.com/{section}/{match[2]}"
        modal = parse_qs(parts.query).get("modal_id", [""])[0]
        if modal.isdigit() and not parts.path.startswith(("/video/", "/note/")):
            return f"https://www.douyin.com/video/{modal}"
    if (
        parts.netloc not in SITES
        or not re.fullmatch(r"/[A-Za-z0-9._/-]+", parts.path)
        or ".." in parts.path
    ):
        raise ValueError("只处理 B 站、抖音、知乎或 YouTube 的公开作品链接。")
    return video_url(parts.geturl())


def route(url):
    parts = urlsplit(url)
    if parts.netloc in ("b23.tv", "v.douyin.com"):
        return "short"
    if "zhihu.com" in parts.netloc:
        if not re.match(r"^/(p/\d+|question/\d+/answer/\d+)", parts.path):
            raise ValueError("请提供知乎文章或具体回答的链接")
        return "article"
    if parts.path.startswith(("/read/", "/note/", "/opus/", "/article/")):
        return "article"
    if (
        re.match(r"^/(video/|watch$|shorts/|bangumi/play/)", parts.path)
        or parts.netloc == "youtu.be"
    ):
        return "video"
    raise ValueError("请发送具体作品，不要发送主页、搜索列表或课程合集。")


def public_page(url):
    # curl uses the system trust store. Redirects are revalidated before each request.
    exe = shutil.which("curl")
    if not exe or not Path(exe).is_absolute():
        raise ValueError("缺少 curl，请用宿主读取公开页面。")
    for _ in range(4):
        reply = subprocess.run(
            [
                exe,
                "-q",
                "--silent",
                "--compressed",
                "--max-time",
                "10",
                "--max-filesize",
                str(MAX_PAGE),
                "--proto",
                "=https",
                "-w",
                "\n%{http_code}\n%{redirect_url}",
                url,
            ],
            capture_output=True,
            timeout=13,
        )
        if reply.returncode:
            raise ValueError("无法读取公开页面，请尝试宿主浏览器或提供本地资料。")
        raw, status, redirect = reply.stdout.rsplit(b"\n", 2)
        if status.startswith(b"3") and redirect:
            url = normalize(urljoin(url, redirect.decode()))
            continue
        if status != b"200" or len(raw) > MAX_PAGE:
            raise ValueError("页面访问受限。请提供能读取的原文或截图。")
        if raw.startswith(b"\x1f\x8b"):
            import io

            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
                raw = f.read(MAX_PAGE + 1)
            if len(raw) > MAX_PAGE:
                raise ValueError("页面过大")
        return url, raw
    raise ValueError("短链接跳转过多，请复制原始作品链接。")


def visible(raw, kind, url=None, folder=None, notices=None):
    """Only explicitly visible transcript or article regions. Drop replies and recommendations."""
    if not raw.strip():
        return "", []
    tree = html.fromstring(raw.decode("utf8", errors="replace"))
    for node in tree.xpath(
        "//script|//style|//noscript|//aside|//footer|//nav|//*[@hidden or @aria-hidden='true']"
    ):
        node.drop_tree()
    if kind == "article":
        regions = tree.xpath(
            "//article|//*[@id='article-content' or @id='read-article-holder' or @data-e2e='note-content' or contains(@class,'Post-RichTextContainer') or contains(@class,'opus-module-content')]"
        )
    else:
        regions = tree.xpath(
            "//*[@data-e2e='transcript' or @id='transcript' or @data-e2e='video-transcript']"
        )
    if not regions:
        return "", []
    main = regions[0]
    for el in main.xpath(
        ".//*[contains(@class,'comment') or contains(@class,'recommend')]"
    ):
        if el.getparent() is not None:
            el.drop_tree()
    text = "\n".join(t.strip() for t in main.itertext() if t.strip())
    if re.search("安全验证|请完成验证|请先登录|验证码", text):
        return "", []
    pics = gallery(main, url, folder, notices) if kind == "article" and folder else []
    return text if len(text) >= 24 or pics else "", pics


def picture(url, dest):
    # Only visible inline pictures on known CDNs. Never follow redirects or send cookies.
    exe = shutil.which("curl")
    if not exe or not Path(exe).is_absolute():
        return None
    try:
        result = subprocess.run(
            [
                exe,
                "-q",
                "--silent",
                "--fail",
                "--max-time",
                "6",
                "--max-filesize",
                "8388608",
                "--proto",
                "=https",
                "--globoff",
                "-o",
                str(dest),
                "-w",
                "%{http_code}",
                "--",
                url,
            ],
            capture_output=True,
            timeout=8,
        )
        if (
            result.returncode
            or result.stdout != b"200"
            or dest.stat().st_size > 8388608
        ):
            return None
        from PIL import Image

        with Image.open(dest) as img:
            if (
                img.format not in ("PNG", "WEBP", "JPEG")
                or img.width * img.height > 36000000
            ):
                return None
            img.verify()
        return dest
    except (OSError, ValueError, SyntaxError, subprocess.TimeoutExpired):
        return None


def gallery(main, base, folder, notices):
    from concurrent.futures import ThreadPoolExecutor

    candidates = []
    for el in main.xpath(".//img"):
        src = el.get("data-src") or el.get("data-original") or el.get("src")
        if src and not src.startswith("data:"):
            candidates.append(urljoin(base, src))

    def fetch(pair):
        n, addr = pair
        u = urlsplit(addr)
        if u.scheme != "https" or not re.fullmatch(
            r"[A-Za-z0-9.-]+\.(?:hdslb\.com|douyinpic\.com|byteimg\.com|zhimg\.com|douyincdn\.com)",
            u.netloc,
        ):
            return None
        return picture(addr, folder / f"post-{n}.png")

    if len(candidates) > 12:
        notices.append("本次仅尝试前 12 张图，后续图片请用宿主查看或分批提供。")
    pics = []
    if candidates:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for n, f in enumerate(pool.map(fetch, enumerate(candidates[:12], 1)), 1):
                if f:
                    pics.append((f"第 {n} 张", f))
                else:
                    notices.append(f"第 {n} 张未读到，请核对原帖。")
    return pics
