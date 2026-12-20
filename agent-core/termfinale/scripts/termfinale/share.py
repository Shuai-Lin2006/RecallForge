"""Public education links. Parse visible article/transcript content, never cookies or private APIs."""

import gzip
import hashlib
import io
import json
import re
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from lxml import html

from .captions import video_url

MAX_PAGE = 5 * 1024 * 1024
UA_DESKTOP = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
UA_MOBILE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
)
SITES = {
    "b23.tv",
    "www.bilibili.com",
    "bilibili.com",
    "m.bilibili.com",
    "www.douyin.com",
    "douyin.com",
    "v.douyin.com",
    "m.douyin.com",
    "www.iesdouyin.com",
    "youtu.be",
    "www.youtube.com",
    "youtube.com",
    "m.youtube.com",
    "www.zhihu.com",
    "zhuanlan.zhihu.com",
}
TRUSTED_IMAGE_HOST = re.compile(
    r"[A-Za-z0-9.-]+\.(?:hdslb\.com|douyinpic\.com|byteimg\.com|zhimg\.com|douyincdn\.com|ibytedtos\.com)"
)
WBI_MIXIN = (
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
)
_BILI_VISITOR = {"b3": None, "at": 0.0}


def normalize(value):
    matches = re.findall(r"https://[A-Za-z0-9._~:/?&%+=#-]+", value)
    if len(matches) != 1:
        raise ValueError("一次请提供一个 HTTPS 分享链接，可以直接粘贴整条分享文字。")
    raw_url = matches[0].rstrip(".,;:!?")
    parts = urlsplit(raw_url)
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


def _curl_exe():
    exe = shutil.which("curl")
    if not exe or not Path(exe).is_absolute():
        raise ValueError("缺少 curl，请用宿主读取公开页面。")
    return exe


def _http_get(url, *, ua=UA_DESKTOP, referer=None, headers=None, timeout=10, max_size=MAX_PAGE):
    exe = _curl_exe()
    cmd = [
        exe,
        "-q",
        "--silent",
        "--compressed",
        "--max-time",
        str(timeout),
        "--max-filesize",
        str(max_size),
        "--proto",
        "=https",
        "-A",
        ua,
        "-H",
        "Accept-Language: zh-CN,zh;q=0.9",
    ]
    if referer:
        cmd.extend(["-H", f"Referer: {referer}"])
    for item in headers or ():
        cmd.extend(["-H", item])
    cmd.extend(["-w", "\n%{http_code}\n%{redirect_url}", "--", url])
    reply = subprocess.run(cmd, capture_output=True, timeout=timeout + 3)
    if reply.returncode:
        raise ValueError("无法读取公开页面，请尝试宿主浏览器或提供本地资料。")
    raw, status, redirect = reply.stdout.rsplit(b"\n", 2)
    if raw.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
            raw = f.read(max_size + 1)
        if len(raw) > max_size:
            raise ValueError("页面过大")
    return (
        status.decode("ascii", errors="ignore").strip(),
        redirect.decode("utf8", errors="ignore").strip(),
        raw,
    )


def bili_visitor_headers():
    """Fetch Bilibili's anonymous visitor fingerprint (no user account or cookies)."""
    now = time.monotonic()
    if _BILI_VISITOR["b3"] and now - _BILI_VISITOR["at"] < 600:
        return [f"Cookie: buvid3={_BILI_VISITOR['b3']}"]
    try:
        status, _, raw = _http_get(
            "https://api.bilibili.com/x/frontend/finger/spi",
            ua=UA_DESKTOP,
            referer="https://www.bilibili.com/",
            timeout=6,
            max_size=65536,
        )
        if status == "200":
            b3 = json.loads(raw.decode("utf8")).get("data", {}).get("b_3", "")
            if b3 and re.fullmatch(r"[A-Za-z0-9._-]+", b3):
                _BILI_VISITOR.update(b3=b3, at=now)
                return [f"Cookie: buvid3={b3}"]
    except (ValueError, OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        pass
    return []


def bili_wbi_sign(params, headers):
    status, _, raw = _http_get(
        "https://api.bilibili.com/x/web-interface/nav",
        ua=UA_DESKTOP,
        referer="https://www.bilibili.com/",
        headers=headers,
        timeout=6,
        max_size=262144,
    )
    if status != "200":
        raise ValueError("无法读取 B 站公开接口参数")
    wbi = json.loads(raw.decode("utf8")).get("data", {}).get("wbi_img") or {}
    img_url, sub_url = wbi.get("img_url", ""), wbi.get("sub_url", "")
    raw_key = img_url.rsplit("/", 1)[-1].split(".", 1)[0] + sub_url.rsplit("/", 1)[-1].split(".", 1)[0]
    if len(raw_key) < 64:
        raise ValueError("B 站公开参数结构异常")
    mixin = "".join(raw_key[i] for i in WBI_MIXIN)[:32]
    signed = {k: re.sub(r"[!'()*]", "", str(v)) for k, v in params.items()}
    signed["wts"] = str(int(time.time()))
    query = urlencode(sorted(signed.items()))
    signed["w_rid"] = hashlib.md5((query + mixin).encode("utf8")).hexdigest()
    return signed


def resolve_short_url(url):
    """Follow validated HTTPS redirects for b23.tv / v.douyin.com short links."""
    for _ in range(4):
        parts = urlsplit(url)
        if parts.netloc not in ("b23.tv", "v.douyin.com"):
            return url
        ua = UA_MOBILE if "douyin" in parts.netloc else UA_DESKTOP
        status, redirect, _ = _http_get(url, ua=ua, timeout=8, max_size=512 * 1024)
        if status.startswith("3") and redirect:
            url = normalize(urljoin(url, redirect))
            continue
        return url
    raise ValueError("短链接跳转过多，请复制原始作品链接。")


def _fetch_target(url):
    """Map canonical public URLs to their server-rendered public share endpoints."""
    parts = urlsplit(url)
    if parts.netloc in ("www.douyin.com", "douyin.com", "m.douyin.com"):
        m = re.fullmatch(r"/(video|note)/(\d+)/?", parts.path)
        if m:
            return f"https://www.iesdouyin.com/share/{m[1]}/{m[2]}/", UA_MOBILE, None, []
    if "bilibili.com" in parts.netloc:
        target = url
        if parts.netloc == "m.bilibili.com" and parts.path.startswith(("/read/", "/opus/")):
            target = parts._replace(netloc="www.bilibili.com").geturl()
        if re.fullmatch(r"/read/cv\d+", parts.path):
            target = target + "/"
        return target, UA_DESKTOP, "https://www.bilibili.com/", bili_visitor_headers()
    if parts.netloc == "v.douyin.com":
        return url, UA_MOBILE, None, []
    return url, UA_DESKTOP, None, []


def public_page(url):
    # curl uses the system trust store. Redirects are revalidated before each request.
    canonical = url
    for _ in range(4):
        fetch_url, ua, referer, headers = _fetch_target(canonical)
        status, redirect, raw = _http_get(
            fetch_url, ua=ua, referer=referer, headers=headers, timeout=10, max_size=MAX_PAGE
        )
        if status.startswith("3") and redirect:
            canonical = normalize(urljoin(fetch_url, redirect))
            continue
        if status != "200" or len(raw) > MAX_PAGE:
            raise ValueError("页面访问受限。请提供能读取的原文或截图。")
        return canonical, raw
    raise ValueError("短链接跳转过多，请复制原始作品链接。")


def _parse_douyin_router(text):
    match = re.search(r"window\._ROUTER_DATA\s*=\s*(\{.*?\})\s*</script>", text, re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError:
        return None
    loader = data.get("loaderData") or {}
    for key, val in loader.items():
        if not isinstance(val, dict) or "videoInfoRes" not in val:
            continue
        res = val.get("videoInfoRes") or {}
        items = res.get("item_list") or []
        if items and isinstance(items[0], dict):
            return items[0]
        if res.get("filter_list"):
            return {"_unavailable": True}
    return None


def douyin_metadata(raw):
    """Extract structured public metadata (desc, images, public play URL) from iesdouyin HTML."""
    item = _parse_douyin_router(raw.decode("utf8", errors="replace"))
    if not item or item.get("_unavailable"):
        return None
    author = (item.get("author") or {}).get("nickname") or ""
    desc = (item.get("desc") or "").strip()
    img_urls = []
    for img in item.get("images") or []:
        if not isinstance(img, dict):
            continue
        urls = [u for u in (img.get("url_list") or []) if isinstance(u, str) and u.startswith("https://")]
        if urls:
            img_urls.append(urls[0])
    play_urls = []
    play_addr = (item.get("video") or {}).get("play_addr") or {}
    for u in play_addr.get("url_list") or []:
        if isinstance(u, str) and u.startswith("https://"):
            play_urls.append(u.replace("/playwm/", "/play/"))
    return dict(
        aweme_id=str(item.get("aweme_id") or ""),
        author=author,
        desc=desc,
        images=img_urls,
        play_urls=play_urls,
    )


def _extract_bili_initial_state(text):
    match = re.search(r"window\.__INITIAL_STATE__\s*=\s*(\{.*?\});\s*\(function", text, re.S)
    if not match:
        return "", []
    try:
        state = json.loads(match.group(1))
    except json.JSONDecodeError:
        return "", []
    detail = state.get("detail")
    if not isinstance(detail, dict):
        return "", []
    lines = []
    img_urls = []
    for mod in detail.get("modules") or []:
        if not isinstance(mod, dict):
            continue
        mtype = mod.get("module_type")
        if mtype == "MODULE_TYPE_TITLE":
            title = ((mod.get("module_title") or {}).get("text") or "").strip()
            if title:
                lines.append(title)
        elif mtype == "MODULE_TYPE_AUTHOR":
            author = ((mod.get("module_author") or {}).get("name") or "").strip()
            if author:
                lines.append("作者：" + author)
        elif mtype == "MODULE_TYPE_CONTENT":
            for para in (mod.get("module_content") or {}).get("paragraphs") or []:
                if not isinstance(para, dict):
                    continue
                pt = para.get("para_type")
                if pt in (1, 3, 4):
                    parts = []
                    for node in (para.get("text") or {}).get("nodes") or []:
                        if not isinstance(node, dict):
                            continue
                        word = (node.get("word") or {}).get("words")
                        if word:
                            parts.append(word)
                        formula = (node.get("formula") or {}).get("latex_content")
                        if formula:
                            parts.append(formula)
                    joined = "".join(parts).strip()
                    if joined:
                        lines.append(joined)
                elif pt == 2:
                    for pic in (para.get("pic") or {}).get("pics") or []:
                        src = (pic.get("url") or "").strip()
                        if src.startswith("http://"):
                            src = "https://" + src[len("http://") :]
                        if src.startswith("https://"):
                            img_urls.append(src)
    return "\n".join(lines).strip(), img_urls


def _download_candidates(candidates, folder, notices, referer=None):
    def fetch(pair):
        n, addr = pair
        u = urlsplit(addr)
        if u.scheme != "https" or not TRUSTED_IMAGE_HOST.fullmatch(u.netloc):
            return None
        return picture(addr, folder / f"post-{n}.png", referer=referer)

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


def visible(raw, kind, url=None, folder=None, notices=None):
    """Only explicitly visible transcript or article regions. Drop replies and recommendations."""
    if not raw.strip():
        return "", []
    if notices is None:
        notices = []
    decoded = raw.decode("utf8", errors="replace")

    # 1. Public Douyin SSR share page (_ROUTER_DATA): note/slides text + gallery images.
    if url and "douyin.com" in url and "window._ROUTER_DATA" in decoded:
        meta = douyin_metadata(raw)
        if meta and (meta["images"] or (kind == "article" and len(meta["desc"]) >= 24)):
            header = f"作者：{meta['author']}\n" if meta["author"] else ""
            body = (header + meta["desc"]).strip()
            pics = (
                _download_candidates(meta["images"], folder, notices)
                if folder and meta["images"]
                else []
            )
            if len(body) >= 24 or pics:
                return body, pics

    # 2. Public Bilibili opus / read article (__INITIAL_STATE__.detail.modules).
    if url and "bilibili.com" in url and kind == "article" and "window.__INITIAL_STATE__" in decoded:
        body, img_urls = _extract_bili_initial_state(decoded)
        if body or img_urls:
            pics = (
                _download_candidates(
                    img_urls, folder, notices, referer="https://www.bilibili.com/"
                )
                if folder and img_urls
                else []
            )
            if len(body) >= 24 or pics:
                return body, pics

    # 3. Standard semantic HTML article / transcript fallback.
    tree = html.fromstring(decoded)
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


def picture(url, dest, referer=None):
    # Only visible inline pictures on known CDNs. Never follow redirects or send cookies.
    exe = shutil.which("curl")
    if not exe or not Path(exe).is_absolute():
        return None
    cmd = [
        exe,
        "-q",
        "--silent",
        "--fail",
        "--max-time",
        "8",
        "--max-filesize",
        "8388608",
        "--proto",
        "=https",
        "--globoff",
        "-A",
        UA_DESKTOP,
    ]
    if referer:
        cmd.extend(["-H", f"Referer: {referer}"])
    cmd.extend(["-o", str(dest), "-w", "%{http_code}", "--", url])
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=10)
        if (
            result.returncode
            or result.stdout.strip() != b"200"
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
    candidates = []
    for el in main.xpath(".//img"):
        src = el.get("data-src") or el.get("data-original") or el.get("src")
        if src and not src.startswith("data:"):
            full = urljoin(base, src)
            if full.startswith("http://") and ".hdslb.com/" in full:
                full = "https://" + full[len("http://") :]
            candidates.append(full)
    referer = "https://www.bilibili.com/" if base and "bilibili.com" in base else None
    return _download_candidates(candidates, folder, notices, referer=referer)
