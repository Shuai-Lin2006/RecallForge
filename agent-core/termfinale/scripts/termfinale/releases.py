"""Opt-in, rate limited update notices. Never execute code from a release response."""

import hashlib
import json
import re
import time
import urllib.request
from .outputs import new_file
from . import __version__
from .guidance import state_dir, store

REPO = "Shuai-Lin2006/RecallForge"


def prepare(doc, tag, out):
    name = f"RecallForge-{tag[1:]}.zip"
    asset = next(a for a in doc["assets"] if a["name"] == name)
    digest = asset.get("digest", "")
    if (
        not re.fullmatch(r"sha256:[a-f0-9]{64}", digest)
        or not 0 < asset["size"] <= 128 * 1024**2
    ):
        raise ValueError("缺少有效的官方摘要或文件过大")
    if out is None or out.suffix.lower() != ".zip":
        raise ValueError("用 --out 指定新的 ZIP 文件")
    link = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
    with new_file(out) as tmp:
        with urllib.request.urlopen(link, timeout=20) as response:
            data = response.read(asset["size"] + 1)
        if (
            len(data) != asset["size"]
            or "sha256:" + hashlib.sha256(data).hexdigest() != digest
        ):
            raise ValueError("发布包校验失败")
        tmp.write_bytes(data)
    return dict(prepared=str(out), latest=tag, sha256=digest, installed=False)


def check(mode="auto", out=None):
    path = state_dir() / "updates.json"
    try:
        cfg = (
            json.loads(path.read_text(encoding="utf8"))
            if path.is_file() and not path.is_symlink()
            else {}
        )
        now = time.time()
        if mode == "off":
            store(path, {})
            return {"enabled": False}
        if mode == "on":
            cfg["enabled"] = True
        if mode == "auto" and (
            not cfg.get("enabled") or now - cfg.get("last", 0) < 86400
        ):
            return None
        if cfg.get("enabled"):
            store(path, {"enabled": True, "last": now})
        req = urllib.request.Request(
            "https://api.github.com/repos/" + REPO + "/releases/latest",
            headers={"User-Agent": "RecallForge"},
        )
        with urllib.request.urlopen(req, timeout=3) as response:
            doc = json.loads(response.read(512 * 1024))
        tag = doc["tag_name"]
        if (
            doc.get("draft")
            or doc.get("prerelease")
            or not re.fullmatch(r"v\d+\.\d+\.\d+", tag)
        ):
            raise ValueError("invalid release")
        newer = tuple(map(int, tag[1:].split("."))) > tuple(
            map(int, __version__.split("."))
        )
        if mode == "prepare" and newer:
            return prepare(doc, tag, out)
        if mode == "auto" and not newer:
            return None
        return dict(
            installed=__version__,
            latest=tag,
            available=newer,
            url=f"https://github.com/{REPO}/releases/tag/{tag}",
        )
    except Exception:
        if mode != "auto":
            return dict(
                ok=False, error="更新检查或设置不可用，保留当前安装，可以继续学习。"
            )
        return None
