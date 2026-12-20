"""A local, portable catalog. Never execute items from the catalog or move originals."""

import json
from contextlib import contextmanager
from datetime import datetime, timezone
from html import escape
import os
from pathlib import Path
import re
import shutil
from urllib.parse import quote
from .guidance import store, state_dir
from .outputs import new_file
from .documents import _file_sha256

ROLES = ("讲义", "笔记", "练习", "试卷", "答案", "网页", "来源")
PAGE = "我的知识库.html"


def options(cmd):
    cmd.add_argument("root", type=Path)
    cmd.add_argument("--remember", action="store_true")
    cmd.add_argument("--forget", action="store_true")
    actions = cmd.add_mutually_exclusive_group()
    actions.add_argument("--init", action="store_true")
    actions.add_argument("--add", type=Path, nargs="+")
    actions.add_argument("--index", type=Path)
    actions.add_argument(
        "--assign", type=Path, nargs="+", help="按用户选择调整已索引原件的课程"
    )
    actions.add_argument("--find")
    actions.add_argument("--rebuild", action="store_true")
    cmd.add_argument("--course")
    cmd.add_argument("--role", choices=ROLES, default="讲义")
    cmd.add_argument("--subject", action="append", default=[])


def safe_label(value):
    if (
        not value
        or len(value) > 90
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', value)
        or value.startswith(".")
        or value.endswith((".", " "))
        or re.match(r"^(?:CON|PRN|AUX|NUL|COM\d|LPT\d)(?:\.|$)", value, re.I)
    ):
        raise ValueError("请使用简短的课程名或文件名，不含路径符号")
    return value


def open_vault(folder, init=False):
    if folder.is_symlink():
        raise ValueError("知识库不能是链接")
    root = folder.resolve()
    if root in (Path.home(), Path(root.anchor)):
        raise ValueError("请指定单独的知识库目录")
    catalog = root / ".recallforge.json"
    if init and not catalog.exists():
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if any(root.iterdir()):
            raise ValueError("新知识库需要独立空目录，已有资料请用 --index 引用")
        with new_file(catalog) as path:
            path.write_text('{"version":1,"items":[]}', encoding="utf8")
    if catalog.is_symlink() or not catalog.is_file():
        raise ValueError("未找到知识库。经用户同意后先在新目录使用 --init")
    data = json.loads(catalog.read_text(encoding="utf8"))
    if data.get("version") != 1 or not isinstance(data.get("items"), list):
        raise ValueError("知识库版本或格式异常，保留原文件")
    return root, data


def link(item):
    if item.get("original"):
        raw = Path(item["path"])
        return (
            raw.as_uri()
            if raw.is_absolute() and not raw.as_posix().startswith("//")
            else ""
        )
    return quote(item["path"], safe="/")


def homepage(root, items):
    page = root / PAGE
    mark = "<!doctype html><!-- RecallForge 1 -->"
    if page.is_symlink() or (
        page.exists() and not page.read_text(encoding="utf8").startswith(mark)
    ):
        raise ValueError("已有同名网页，未覆盖")
    rows = []
    for item in sorted(items, key=lambda x: x["time"], reverse=True):
        rows.append(
            "<tr><td>"
            + escape(item["course"])
            + '</td><td><a href="'
            + escape(link(item))
            + '">'
            + escape(Path(item["path"]).name)
            + "</a></td><td>"
            + escape(item["role"])
            + "</td><td>"
            + escape(item["time"][:10])
            + "</td></tr>"
        )
    text = (
        mark
        + """<html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>我的知识库 · RecallForge</title>
<style>body{font:16px/1.6 system-ui;color:#173649;max-width:980px;margin:6vh auto;padding:0 4%}small,a{color:#086a65}h1{margin:6px 0 18px}input{width:100%;box-sizing:border-box;font:inherit;border:1px solid #adc9c4;padding:12px;border-radius:8px}table{border-collapse:collapse;text-align:left;width:100%;margin-top:25px}td,th{padding:12px 6px;border-bottom:1px solid #e1e9eb;overflow-wrap:anywhere}th{background:#eff7f6}td:last-child{font-size:13px;color:#546d74}@media(max-width:560px){td:last-child,th:last-child{display:none}}</style>
<small>RecallForge　/　本机资料</small><h1>我的知识库</h1><input id="query" aria-label="查找资料" placeholder="输入课程、资料名称或类型…">
<p id="count"></p><table><thead><tr><th>课程</th><th>资料</th><th>类型</th><th>归档日期</th></tr></thead><tbody>"""
        + "".join(rows)
        + """</tbody></table>
<p><small>原件保留在原位置。移动后请重新整理。网页含本机路径，请勿公开分享。</small></p>
<script>const q=document.getElementById("query");function refresh(){let n=0;for(const r of document.querySelectorAll("tbody tr")){r.hidden=!r.textContent.toLowerCase().includes(q.value.trim().toLowerCase());if(!r.hidden)n++}document.getElementById("count").textContent=n+" 份资料"}q.oninput=refresh;refresh()</script></html>"""
    )
    from tempfile import NamedTemporaryFile

    with NamedTemporaryFile("w", encoding="utf8", dir=root, delete=False) as out:
        out.write(text)
    os.replace(out.name, page)


def archive(root, items, source, course, role, now):
    safe_label(course)
    safe_label(source.name)
    if (
        source.is_symlink()
        or not source.is_file()
        or source.suffix.lower()
        not in (
            ".pdf",
            ".md",
            ".html",
            ".txt",
            ".docx",
            ".pptx",
            ".apkg",
            ".csv",
            ".srt",
            ".vtt",
            ".png",
            ".jpg",
            ".webp",
        )
    ):
        raise ValueError("仅归档已核对的普通学习文件")
    digest = _file_sha256(source)
    folder = root / course / role
    if folder.resolve() != folder:
        raise ValueError("归档目录不能指向其他位置")
    for i in range(1, 10000):
        dest = folder / (
            source.name if i == 1 else f"{source.stem} ({i}){source.suffix}"
        )
        if not os.path.lexists(dest):
            with new_file(dest) as temp:
                shutil.copyfile(source, temp)
                if _file_sha256(temp) != digest:
                    raise ValueError("归档时原件发生变化，请重试")
            break
        if not dest.is_symlink() and dest.is_file() and _file_sha256(dest) == digest:
            break
    else:
        raise ValueError("同名文件过多")
    rel = dest.relative_to(root).as_posix()
    if not any(row["path"] == rel for row in items):
        items.append(dict(path=rel, course=course, role=role, sha256=digest, time=now))
    return rel


def remembered():
    path = state_dir() / "vault.json"
    if not path.is_file() or path.is_symlink():
        return None
    try:
        root = Path(json.loads(path.read_text(encoding="utf8"))["path"])
        if (
            root.is_absolute()
            and not root.is_symlink()
            and (root / ".recallforge.json").is_file()
        ):
            return root
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def _execute(a):
    if a.forget:
        (state_dir() / "vault.json").unlink(missing_ok=True)
        return {"forgotten": True}
    root, data = open_vault(a.root, a.init)

    items = data["items"]
    now = datetime.now(timezone.utc).isoformat()
    changes = []
    issues = []
    if a.index:
        from .library import scan

        if root.is_relative_to(a.index.resolve()) or a.index.resolve().is_relative_to(
            root
        ):
            raise ValueError("资料目录和知识库需彼此独立")
        a.folder = a.index
        before = {item["path"]: item for item in items if item.get("original")}
        for row in scan(a)["files"]:
            file = (a.index / row["path"]).resolve()
            if "error" in row or "review" in row or "duplicate_of" in row:
                issues.append(row)
            if not row.get("sha256"):
                continue
            item = before.get(str(file))
            course = (
                a.course
                or (item and item.get("assigned") and item["course"])
                or row["subject"]
            )
            if item and item["sha256"] == row["sha256"] and item["course"] == course:
                continue
            if item is None:
                item = {}
                items.append(item)
            item.update(
                path=str(file),
                course=course,
                role=row["role"],
                sha256=row["sha256"],
                time=now,
                original=True,
            )
            if a.course:
                item["assigned"] = True
            changes.append(str(file))
    if a.assign:
        safe_label(a.course)
        originals = {row["path"]: row for row in items if row.get("original")}
        for path in a.assign:
            key = str(path.resolve())
            if key not in originals:
                raise ValueError("该文件尚未被索引，请核对路径")
            originals[key].update(course=a.course, assigned=True, time=now)
            changes.append(key)
    if a.add:
        for file in a.add:
            changes.append(archive(root, items, file, a.course, a.role, now))
    if a.init or a.index or a.add or a.rebuild or a.assign:
        store(root / ".recallforge.json", data)
        homepage(root, items)
    if a.remember:
        store(state_dir() / "vault.json", {"path": str(root)})
    found = [
        item
        for item in items
        if (not a.course or a.course == item["course"])
        and (a.find or "").casefold()
        in " ".join([item["course"], Path(item["path"]).name, item["role"]]).casefold()
    ]
    return dict(
        homepage=str(root / PAGE),
        courses=sorted({r["course"] for r in items}),
        matches=len(found),
        recent=sorted(found, key=lambda r: r["time"], reverse=True)[:20],
        paths=changes,
        issues=issues,
    )


@contextmanager
def exclusive(root):
    """Lock a stable file, not the catalog inode which is replaced on every write."""
    if not root:
        yield
        return
    if root.is_symlink() or not (root / ".recallforge.json").is_file():
        raise ValueError("请先在独立目录初始化知识库")
    path = root / ".recallforge.lock"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("知识库锁路径异常")
    with path.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError("知识库正被其他任务使用，请稍后重试") from None
        yield


def execute(a):
    if a.forget:
        return _execute(a)
    if a.init:
        open_vault(a.root, True)
    with exclusive(a.root):
        return _execute(a)
