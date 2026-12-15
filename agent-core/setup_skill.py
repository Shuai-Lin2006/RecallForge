"""Transactional project install. No user or global config changes."""

from __future__ import annotations
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path


def _find_uv() -> str | None:
    """Locate uv even in GUI/non-login shells where ~/.local/bin or Homebrew is omitted from PATH."""
    found = shutil.which("uv")
    if found:
        return found
    home = Path.home()
    candidates = [
        home / ".local/bin/uv",
        home / ".cargo/bin/uv",
        Path("/opt/homebrew/bin/uv"),
        Path("/usr/local/bin/uv"),
    ]
    if os.name == "nt":
        candidates = [
            home / ".local/bin/uv.exe",
            home / ".cargo/bin/uv.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/uv/uv.exe",
        ] + candidates
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


def _tcp_latency(host: str, port: int = 443, timeout: float = 0.45) -> float | None:
    t0 = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return time.monotonic() - t0
    except OSError:
        return None


def _choose_pypi_index() -> str | None:
    """Automatically pick fast domestic mirror when pypi.org is slow/unreachable and no custom index is set."""
    for var in ("UV_DEFAULT_INDEX", "UV_INDEX_URL", "PIP_INDEX_URL"):
        if os.environ.get(var):
            return None
    pypi_ms = _tcp_latency("pypi.org")
    if pypi_ms is not None and pypi_ms < 0.18:
        return None
    tuna_ms = _tcp_latency("pypi.tuna.tsinghua.edu.cn")
    if tuna_ms is not None and (pypi_ms is None or tuna_ms < pypi_ms):
        return "https://pypi.tuna.tsinghua.edu.cn/simple"
    return None


def _safe_rename(src: Path, dst: Path) -> None:
    """Rename directory with brief Windows AV/Defender handle-release retry."""
    if os.name != "nt":
        src.rename(dst)
        return
    last_err: OSError | None = None
    for delay in (0.0, 0.25, 0.5, 1.0, 1.5, 2.0):
        if delay:
            time.sleep(delay)
        try:
            src.rename(dst)
            return
        except PermissionError as exc:
            last_err = exc
    assert last_err is not None
    raise last_err


def _provision_open_fonts(font_dir: Path) -> None:
    """Download SIL OFL 1.1 Noto Sans SC & Noto Serif SC variable fonts into plugin-local fonts/."""
    import urllib.request
    import hashlib

    font_dir.mkdir(parents=True, exist_ok=True)
    sources = {
        "NotoSansSC-VF.ttf": (
            "https://raw.githubusercontent.com/google/fonts/main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf",
            "https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf",
        ),
        "NotoSerifSC-VF.ttf": (
            "https://raw.githubusercontent.com/google/fonts/main/ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf",
            "https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf",
        ),
    }
    digests = {
        "NotoSansSC-VF.ttf": "a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da",
        "NotoSerifSC-VF.ttf": "050080d9255a86808f2945bffac582b31ef32bc36411ce29563b4961670c66f9",
    }
    for fname, urls in sources.items():
        dest = font_dir / fname
        if dest.is_file():
            if hashlib.sha256(dest.read_bytes()).hexdigest() != digests[fname]:
                raise ValueError(f"本地字体校验失败，保留原安装 {fname}")
            continue
        print(f"正在下载开源字体 (SIL OFL 1.1): {fname} ...", file=sys.stderr)
        tmp = dest.with_suffix(".ttf.tmp")
        last_exc: Exception | None = None
        for url in urls:
            try:
                with urllib.request.urlopen(url, timeout=90) as resp:
                    data = resp.read(32 * 1024**2)
                if hashlib.sha256(data).hexdigest() != digests[fname]:
                    raise ValueError(f"下载字体校验失败 {fname}")
                tmp.write_bytes(data)
                tmp.replace(dest)
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                if tmp.exists():
                    tmp.unlink()
        if last_exc is not None:
            raise last_exc


def _is_termfinale_skill_dir(path: Path) -> bool:
    skill = path / "SKILL.md"
    if not skill.is_file():
        return False
    try:
        return "name: termfinale" in skill.read_text(encoding="utf-8")[:400].splitlines()
    except OSError:
        return False


def _migrate_local_shadow(local_root: Path, global_root: Path, global_dest: Path) -> list[str]:
    """Safely migrate any older project-local termfinale install in local_root so global skill takes effect."""
    local_root = local_root.expanduser().resolve()
    if local_root == global_root or not local_root.is_dir():
        return []
    migrated: list[str] = []
    local_canon = local_root / ".agents" / "skills" / "termfinale"
    # First remove project-local host alias symlinks/junctions pointing to a local termfinale skill
    for kind in ("claude", "cursor", "dsh", "codex"):
        alias = local_root / f".{kind}" / "skills" / "termfinale"
        if alias.is_symlink():
            try:
                target = alias.resolve()
            except OSError:
                target = None
            if target is None or target == local_canon or target.name == "termfinale":
                alias.unlink()
                migrated.append(str(alias))
        elif os.name == "nt" and alias.exists() and getattr(alias, "is_junction", lambda: False)():
            subprocess.run(["cmd", "/c", "rmdir", str(alias)], check=False)
            migrated.append(str(alias))
    # Then safely move any real old project-local .agents/skills/termfinale directory into .termfinale backup
    if local_canon.is_symlink():
        local_canon.unlink()
        migrated.append(str(local_canon))
    elif local_canon.is_dir() and _is_termfinale_skill_dir(local_canon):
        # Preserve any previously downloaded SIL OFL fonts into the global skill if missing
        old_fonts = local_canon / "fonts"
        if old_fonts.is_dir() and not old_fonts.is_symlink():
            dst_fonts = global_dest / "fonts"
            dst_fonts.mkdir(exist_ok=True)
            for f in old_fonts.iterdir():
                if f.is_file() and not f.is_symlink() and not (dst_fonts / f.name).exists():
                    shutil.copy2(f, dst_fonts / f.name)
        state = local_root / ".termfinale"
        if not state.is_symlink():
            state.mkdir(exist_ok=True)
            backup = state / ("migrated-to-global-" + uuid.uuid4().hex[:12])
            _safe_rename(local_canon, backup)
            migrated.append(f"{local_canon} -> {backup}")
    return migrated


def install(
    root,
    host,
    upgrade,
    quiet,
    with_layout=False,
    with_science=False,
    with_extras=False,
    with_fonts=False,
    with_all_soft_fonts=False,
    global_install=False,
    cleanup_dirs=None,
):
    if sys.version_info < (3, 11):
        raise ValueError("需要 Python 3.11 或更高版本")
    if sys.version_info < (3, 12) and (with_science or with_extras):
        raise ValueError("科学计算和扩展组件需要 Python 3.12+")
    root = root.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)

    def inside(*parts):
        p = root
        for part in parts:
            p = p / part
            if p.is_symlink() or p.resolve() != p:
                raise ValueError(f"拒绝写入重定向目录 {p}")
            p.mkdir(exist_ok=True)
        return p

    dest = inside(".agents", "skills") / "termfinale"
    if dest.is_symlink() or dest.resolve() != dest:
        raise ValueError("安装位置为符号链接，未作修改")
    if dest.exists():
        if not upgrade:
            raise ValueError("已有安装。更新请加 --upgrade，原版本会备份。")
        if (
            not (dest / "SKILL.md").is_file()
            or "name: termfinale"
            not in (dest / "SKILL.md").read_text(encoding="utf-8")[:400].splitlines()
        ):
            raise ValueError("目标并非已知 RecallForge / TermFinale 安装")
    host_targets: list[tuple[str, tuple[str, ...]]] = [
        ("claude", (".claude", "skills")),
        ("cursor", (".cursor", "skills")),
        ("dsh", (".dsh", "skills")),
    ]
    if global_install:
        host_targets.extend(
            [
                ("codex", (".codex", "skills")),
                ("antigravity", (".gemini", "config", "skills")),
                ("antigravity", (".gemini", "antigravity", "skills")),
            ]
        )
    else:
        host_targets.extend(
            [
                ("codex", (".codex", "skills")),
                ("antigravity", (".gemini", "config", "skills")),
            ]
        )
    links = []
    skipped_aliases: list[str] = []
    for kind, rel_parts in host_targets:
        if host != "all" and host != kind:
            continue
        if not global_install and host == "all" and kind in ("codex", "antigravity"):
            continue
        try:
            alias = inside(*rel_parts) / "termfinale"
        except ValueError as exc:
            if global_install and host == "all":
                skipped_aliases.append(f"{'/'.join(rel_parts)} ({exc})")
                continue
            raise
        if (
            alias.is_symlink()
            or (os.name == "nt" and alias.exists() and getattr(alias, "is_junction", lambda: False)())
        ) and alias.resolve() == dest:
            continue
        if alias.exists() or alias.is_symlink():
            if global_install and host == "all":
                skipped_aliases.append(str(alias))
                continue
            raise ValueError(f"另有同名条目，保留原样 {alias}")
        links.append(alias)
    state = inside(".termfinale")
    backup = state / ("backup-" + uuid.uuid4().hex[:12])
    with tempfile.TemporaryDirectory(dir=state) as td:
        stage = Path(td) / "termfinale"
        shutil.copytree(
            Path(__file__).parent / "termfinale",
            stage,
            ignore=shutil.ignore_patterns(".venv", "__pycache__", ".DS_Store", "*.pyc"),
        )
        env = stage / ".venv"
        py = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        uv = _find_uv()
        auto_index = _choose_pypi_index()

        def run(*cmd):
            subprocess.run(cmd, check=True, stdout=sys.stderr)

        def install_pkgs(index_url: str | None) -> None:
            idx_args = ["--index-url", index_url] if index_url else []
            if uv:
                run(uv, "pip", "install", "--python", py, *idx_args, *requirements)
            else:
                run(py, "-m", "pip", "install", "--prefer-binary", *idx_args, *requirements)

        requirements = ["-r", stage / "requirements.txt"]
        if with_science:
            requirements.extend(["-r", stage / "requirements-science.txt"])
        if with_extras:
            requirements.extend(["-r", stage / "requirements-extras.txt"])
        if with_layout:
            requirements.extend(["-r", stage / "requirements-layout.txt"])
        if uv:
            run(uv, "venv", "--python", sys.executable, env)
        else:
            run(sys.executable, "-m", "venv", env)
        if auto_index:
            print(f"已自动选择国内高速镜像加速依赖安装：{auto_index}", file=sys.stderr)
        try:
            install_pkgs(auto_index)
        except subprocess.CalledProcessError:
            fallback = None if auto_index else "https://pypi.tuna.tsinghua.edu.cn/simple"
            print(
                f"首次安装源受限，自动切换备用源重试（{fallback or '官方 PyPI'}）...",
                file=sys.stderr,
            )
            install_pkgs(fallback)
        if dest.exists() and (dest / "fonts").is_dir():
            fonts = dest / "fonts"
            if fonts.resolve() != fonts or any(f.resolve() != f or f.is_symlink() for f in fonts.rglob("*")):
                raise ValueError("拒绝复制重定向字体目录或链接")
            shutil.copytree(dest / "fonts", stage / "fonts", dirs_exist_ok=True)
        if with_fonts:
            try:
                _provision_open_fonts(stage / "fonts")
            except OSError as exc:
                if not with_all_soft_fonts:
                    raise
                print(f"提示：开源字体下载受限（{exc}），将先使用本机字体或 tf web，可稍后用 --upgrade --with-fonts 重试。", file=sys.stderr)
        (stage / "scripts/tf").chmod(0o755)

        def doctor(folder):
            cmd = [
                folder / py.relative_to(stage),
                "-X",
                "utf8",
                "-B",
                "-I",
                folder / "scripts/entry.py",
                "doctor",
            ]
            return json.loads(subprocess.check_output(cmd).decode("utf-8"))

        doctor(stage)
        added = []
        moved = False
        try:
            if dest.exists():
                _safe_rename(dest, backup)
            _safe_rename(stage, dest)
            moved = True
            for alias in links:
                try:
                    alias.symlink_to(
                        os.path.relpath(dest, alias.parent), target_is_directory=True
                    )
                except OSError as exc:
                    if os.name == "nt" and getattr(exc, "winerror", None) == 1314:
                        # Non-admin Windows without Developer Mode: NTFS directory junction needs no elevation
                        subprocess.run(
                            ["cmd", "/c", "mklink", "/J", str(alias), str(dest)],
                            check=True,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE,
                        )
                    else:
                        raise
                added.append(alias)
            report = doctor(dest)
        except BaseException:
            for alias in added:
                if alias.is_symlink():
                    alias.unlink()
                elif os.name == "nt" and alias.exists():
                    subprocess.run(["cmd", "/c", "rmdir", str(alias)], check=False)
            if moved:
                _safe_rename(dest, stage)
            if backup.exists():
                _safe_rename(backup, dest)
            raise
    if backup.exists():
        print(f"旧版保留在 {backup}", file=sys.stderr)
    if not quiet:
        print(json.dumps(report, ensure_ascii=False))
    if not report["pdf_ready"]:
        if not report.get("typst"):
            print("核心功能与离线网页(tf web)已就绪。如需导出 PDF，请再安装 Typst（macOS: brew install typst；Windows: winget install Typst.Typst）。", file=sys.stderr)
        else:
            print("核心功能与离线网页(tf web)已就绪。导出 PDF 需要可用中文字体，可追加 --upgrade --with-fonts 自动下载开源字体。", file=sys.stderr)
    if skipped_aliases:
        print("已跳过非 RecallForge 已有目录：" + ", ".join(skipped_aliases), file=sys.stderr)
    if global_install:
        seen_dirs: set[Path] = set()
        candidates = [Path.cwd()] + [Path(d) for d in (cleanup_dirs or [])]
        all_migrated: list[str] = []
        for cand in candidates:
            try:
                resolved = cand.expanduser().resolve()
            except OSError:
                continue
            if resolved in seen_dirs:
                continue
            seen_dirs.add(resolved)
            all_migrated.extend(_migrate_local_shadow(resolved, root, dest))
        if all_migrated:
            print(
                "已自动迁移并备份旧版项目内技能（避免旧版覆盖新版，你的课件与 profile.json 均完整保留）："
                + "; ".join(all_migrated),
                file=sys.stderr,
            )
        print(
            f"已全局安装到 {root}（已自动链接 Codex / Claude Code / Cursor / DSH / Antigravity）。"
            "现在可在任意课程目录打开 Agent，直接说「用 termfinale 帮我复习」或输入 $termfinale / /termfinale，无需切换目录或重复安装。",
            file=sys.stderr,
        )
    else:
        print(
            f"已安装。请在宿主打开 {root} 并选择 termfinale 技能。", file=sys.stderr
        )


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    p = argparse.ArgumentParser()
    p.add_argument("target", nargs="?", type=Path, default=None)
    p.add_argument(
        "--global",
        dest="global_install",
        action="store_true",
        help="安装到用户主目录全局技能（一次安装，所有课程目录与主流 Agent 通用）",
    )
    p.add_argument(
        "--cleanup-dir",
        action="append",
        default=[],
        help="全局安装时顺带迁移指定旧课程目录中的项目内旧版技能，避免覆盖新版全局技能",
    )
    p.add_argument(
        "--host",
        choices=["agents", "codex", "claude", "cursor", "dsh", "antigravity", "all"],
        default=None,
    )
    p.add_argument("--with-layout", action="store_true")
    p.add_argument("--with-science", action="store_true")
    p.add_argument("--with-extras", action="store_true")
    p.add_argument("--with-fonts", action="store_true")
    p.add_argument("--with-all", action="store_true")
    p.add_argument("--upgrade", action="store_true")
    p.add_argument("--no-doctor", action="store_true")
    args = p.parse_args()
    target = args.target if args.target is not None else (Path.home() if args.global_install else Path("."))
    host = args.host if args.host is not None else ("all" if args.global_install else "agents")
    try:
        install(
            target,
            host,
            args.upgrade,
            args.no_doctor,
            with_layout=args.with_layout or args.with_all,
            with_science=args.with_science or args.with_all,
            with_extras=args.with_extras or args.with_all,
            with_fonts=args.with_fonts or args.with_all,
            with_all_soft_fonts=args.with_all and not args.with_fonts,
            global_install=args.global_install,
            cleanup_dirs=args.cleanup_dir,
        )
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"安装未完成：{exc}")
