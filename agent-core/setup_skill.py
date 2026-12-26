"""Transactional project install. No user or global config changes."""

from __future__ import annotations
import argparse
import json
import os
import shutil
import hashlib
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


def _check_source(source: Path) -> dict[Path, str]:
    """Verify the student ZIP before touching an existing installation."""
    manifest = source.parent / "SHA256SUMS"
    expected = {}
    if manifest.exists():
        for line in manifest.read_text(encoding="utf-8").splitlines():
            digest, name = line.split("  ", 1)
            if name.startswith("termfinale/"):
                expected[Path(name).relative_to("termfinale")] = digest
    hashes = {}
    for f in source.rglob("*"):
        rel = f.relative_to(source)
        if {".venv", "__pycache__", ".DS_Store", "fonts"} & set(rel.parts) or f.suffix == ".pyc":
            continue
        if f.is_symlink():
            raise ValueError(f"技能包包含链接 {rel}")
        if f.is_file():
            hashes[rel] = hashlib.sha256(f.read_bytes()).hexdigest()
    required = ("SKILL.md", "scripts/tf", "scripts/tf.cmd", "scripts/entry.py",
                "scripts/termfinale/study.js", "templates/lecture.typ", "references/workflow.md",
                "scripts/termfinale/visuals.py", "references/deliver.md", "references/flow.md",
                "references/electronics.md", "scripts/termfinale/analog.py",
                "scripts/termfinale/engineering.py", "scripts/termfinale/logic_diagram.py",
                "scripts/termfinale/media.py", "scripts/termfinale/journey.py", "scripts/termfinale/vault.py")
    if (manifest.exists() and hashes != expected) or any(Path(f) not in hashes for f in required):
        raise ValueError("技能包缺失或校验失败，请完整解压正式版 ZIP")
    return hashes


def _matches(dest, hashes):
    return all((dest / rel).is_file() and (dest / rel).resolve() == dest / rel
               and hashlib.sha256((dest / rel).read_bytes()).hexdigest() == digest
               for rel, digest in hashes.items())


def _reuse_windows_env(dest, stage, doctor, features=None):
    """Copy a healthy install into staging. Never share writable files with backups."""
    old = dest / ".venv"
    new = stage / ".venv"
    if not old.is_dir() or old.resolve() != old or new.exists():
        return False
    features = features or {}
    try:
        for req in stage.glob("requirements*.txt"):
            prev = dest / req.name
            if prev.is_symlink() or prev.read_bytes() != req.read_bytes():
                return False
        def reject_links(folder, names):
            for name in names:
                item = Path(folder) / name
                if item.is_symlink() or getattr(item.lstat(), "st_file_attributes", 0) & 1024:
                    raise ValueError("redirected environment")
            return []
        shutil.copytree(old, new, ignore=reject_links, copy_function=shutil.copyfile)
        info = doctor(stage)
        if (
            info.get("core_ready")
            and info.get("pdf_ready")
            and (not features.get("layout") or info.get("layout_package"))
            and (not features.get("science") or all(info.get(k) for k in ("science_scipy", "science_z3", "hybrid_bm25s")))
            and (not features.get("extras") or all(info.get(k) for k in ("semantic_model2vec", "organic_rdkit", "math_ocr_latex")))
        ):
            return True
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    if new.exists():
        shutil.rmtree(new)
    return False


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


_PYPI_TSINGHUA = "https://pypi.tuna.tsinghua.edu.cn/simple"


def _pick_pypi_mirrors() -> list[tuple[str, str | None]]:
    """Order PyPI sources by fast parallel TCP latency (1.5s cap) unless user configured an index."""
    import concurrent.futures
    import socket

    if any(
        os.getenv(k)
        for k in ("UV_INDEX", "UV_DEFAULT_INDEX", "UV_INDEX_URL", "PIP_INDEX_URL", "PIP_NO_INDEX", "UV_OFFLINE")
    ):
        return [("已配置源", None)]

    candidates = [
        ("默认源", None, "pypi.org"),
        ("清华镜像", _PYPI_TSINGHUA, "pypi.tuna.tsinghua.edu.cn"),
    ]

    def probe(host: str) -> float:
        t0 = time.monotonic()
        try:
            with socket.create_connection((host, 443), timeout=1.5):
                return time.monotonic() - t0
        except OSError:
            return float("inf")

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures = [(idx, name, url, pool.submit(probe, host)) for idx, (name, url, host) in enumerate(candidates)]
        scored = [(fut.result(), idx, name, url) for idx, name, url, fut in futures]
    scored.sort(key=lambda item: (item[0], item[1]))
    return [(name, url) for _, _, name, url in scored]


def _provision_open_fonts(font_dir: Path, *, single=False) -> None:
    """Download SIL OFL 1.1 Noto Sans SC & Noto Serif SC variable fonts into plugin-local fonts/."""
    import urllib.request

    font_dir.mkdir(parents=True, exist_ok=True)
    # Try jsDelivr CDN first (fast globally & in mainland China), then GitHub raw; both SHA-256 verified.
    sources = {
        "NotoSansSC-VF.ttf": (
            "https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf",
            "https://raw.githubusercontent.com/google/fonts/main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf",
        ),
        "NotoSerifSC-VF.ttf": (
            "https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf",
            "https://raw.githubusercontent.com/google/fonts/main/ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf",
        ),
    }
    digests = {
        "NotoSansSC-VF.ttf": "a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da",
        "NotoSerifSC-VF.ttf": "050080d9255a86808f2945bffac582b31ef32bc36411ce29563b4961670c66f9",
    }
    max_bytes = 32 * 1024**2
    for fname, urls in sources.items():
        dest = font_dir / fname
        if dest.is_file():
            if hashlib.sha256(dest.read_bytes()).hexdigest() != digests[fname]:
                raise ValueError(f"本地字体校验失败，保留原安装 {fname}")
            continue
        print(f"正在下载开源字体 (SIL OFL 1.1): {fname} ...", file=sys.stderr)
        tmp = dest.with_suffix(".ttf.tmp")
        last_exc: Exception | None = None
        curl_bin = shutil.which("curl")
        for url in urls:
            try:
                if curl_bin:
                    res = subprocess.run(
                        [curl_bin, "-q", "-fsSL", "--connect-timeout", "8", "--max-time", "35", "--proto", "=https", "--", url],
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        timeout=38,
                        check=True,
                    )
                    data = res.stdout
                else:
                    deadline = time.monotonic() + 35
                    chunks: list[bytes] = []
                    total = 0
                    with urllib.request.urlopen(url, timeout=15) as resp:
                        while True:
                            if time.monotonic() > deadline:
                                raise TimeoutError(f"字体下载超时 {fname}")
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            total += len(chunk)
                            if total > max_bytes:
                                raise ValueError(f"下载字体超出大小限制 {fname}")
                            chunks.append(chunk)
                    data = b"".join(chunks)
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
        if single:
            return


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
    if local_canon.is_symlink() or not _is_termfinale_skill_dir(local_canon):
        return []
    for part in (local_canon, local_canon.parent, local_canon.parent.parent):
        if part.resolve() != part:
            return []
    # First remove project-local host alias symlinks/junctions pointing to a local termfinale skill
    for kind in ("claude", "cursor", "dsh", "kimi-code", "workbuddy", "codex", "gemini/config", "gemini/antigravity"):
        alias = local_root / f".{kind}" / "skills" / "termfinale"
        if alias.parent.resolve() != alias.parent:
            continue
        if alias.is_symlink():
            try:
                target = alias.resolve()
            except OSError:
                target = None
            if target == local_canon:
                alias.unlink()
                migrated.append(str(alias))
        elif os.name == "nt" and alias.exists() and alias.resolve() == local_canon:
            subprocess.run(["cmd", "/c", "rmdir", str(alias)], stdin=subprocess.DEVNULL, timeout=15, check=False)
            migrated.append(str(alias))
    # Then safely move any real old project-local .agents/skills/termfinale directory into .termfinale backup
    if local_canon.is_dir():
        # Preserve any previously downloaded SIL OFL fonts into the global skill if missing
        old_fonts = local_canon / "fonts"
        if old_fonts.is_dir() and not old_fonts.is_symlink():
            dst_fonts = global_dest / "fonts"
            if dst_fonts.resolve() != dst_fonts:
                raise ValueError("拒绝写入重定向字体目录")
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
    source = Path(__file__).resolve().parent / "termfinale"
    hashes = _check_source(source)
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
        ("kimi", (".kimi-code", "skills")),
        ("workbuddy", (".workbuddy", "skills")),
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
    interpreter = Path(".venv") / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    def doctor(folder):
        cmd = [folder / interpreter, "-X", "utf8", "-I", folder / "scripts/entry.py", "doctor"]
        return json.loads(subprocess.check_output(cmd, stdin=subprocess.DEVNULL, timeout=40).decode("utf-8"))

    # Keep previously requested features on a normal upgrade.
    options = dest / ".installed-options.json"
    previous = json.loads(options.read_text(encoding="utf-8")) if options.is_file() else {}
    if not previous and (dest / ".venv").is_dir():
        # Releases before 1.1 did not record selected dependency groups.
        libs = list((dest / ".venv").glob("lib/python*/site-packages"))
        libs.append(dest / ".venv/Lib/site-packages")
        previous = {k: any((lib / module).is_dir() for lib in libs)
                    for k, module in (("layout", "opendataloader_pdf"), ("science", "scipy"), ("extras", "rdkit"))}
    with_layout |= bool(previous.get("layout"))
    with_science |= bool(previous.get("science"))
    with_extras |= bool(previous.get("extras"))
    if sys.version_info < (3, 12) and (with_science or with_extras):
        raise ValueError("科学计算和扩展组件需要 Python 3.12+")
    features = dict(layout=with_layout, science=with_science, extras=with_extras)
    report = None
    if (upgrade and not links and not with_fonts and previous == features
            and os.access(dest / "scripts/tf", os.X_OK) and _matches(dest, hashes)):
        try:
            current = doctor(dest)
            if (current.get("core_ready") and current.get("pdf_ready")
                    and (not with_layout or current.get("layout_package"))
                    and (not with_science or all(current.get(k) for k in ("science_scipy", "science_z3", "hybrid_bm25s")))
                    and (not with_extras or all(current.get(k) for k in ("semantic_model2vec", "organic_rdkit", "math_ocr_latex")))):
                report = current
                print("已核对全部技能文件与运行环境，复用当前版本。", file=sys.stderr)
        except (OSError, ValueError, subprocess.SubprocessError):
            print("已有环境不完整，正在重新安装。", file=sys.stderr)
    backup = state / ("backup-" + uuid.uuid4().hex[:12])
    def deploy():
        with tempfile.TemporaryDirectory(dir=state) as td:
            stage = Path(td) / "termfinale"
            shutil.copytree(
                source,
                stage,
                ignore=shutil.ignore_patterns(".venv", "__pycache__", ".DS_Store", "*.pyc"),
            )
            env = stage / ".venv"
            py = stage / interpreter
            uv = _find_uv()
            env_vars = dict(os.environ, PIP_DISABLE_PIP_VERSION_CHECK="1")
            env_vars.setdefault("UV_HTTP_TIMEOUT", "20")
            env_vars.setdefault("UV_HTTP_RETRIES", "1")
            if env_vars.get("PIP_INDEX_URL") and not env_vars.get("UV_DEFAULT_INDEX"):
                env_vars.setdefault("UV_INDEX_URL", env_vars["PIP_INDEX_URL"])

            def run(*cmd, timeout=90, silent=False):
                subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, stdout=sys.stderr, env=env_vars,
                               stderr=subprocess.DEVNULL if silent else None, timeout=timeout)

            mirrors_cache: list[tuple[str, str | None]] | None = None

            def install_pkgs(requirements, timeout):
                nonlocal mirrors_cache
                if uv:
                    command = [uv, "pip", "install", "--python", py, *requirements]
                    try:
                        run(*command, "--offline", timeout=timeout, silent=True)
                        return
                    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                        pass
                else:
                    command = [py, "-m", "pip", "install", "--prefer-binary",
                               "--timeout", "20", "--retries", "1", *requirements]
                if mirrors_cache is None:
                    mirrors_cache = _pick_pypi_mirrors()
                print("正在安装缺少的依赖…", file=sys.stderr)
                last_exc: Exception | None = None
                for idx, (label, index_url) in enumerate(mirrors_cache):
                    cmd = [*command, "--index-url", index_url] if index_url else command
                    try:
                        run(*cmd, timeout=timeout)
                        return
                    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
                        last_exc = exc
                        if idx + 1 < len(mirrors_cache):
                            next_label = mirrors_cache[idx + 1][0]
                            print(f"{label}不可用或超时，切换{next_label}重试…", file=sys.stderr)
                assert last_exc is not None
                raise last_exc

            requirements = ["-r", stage / "requirements.txt"]
            if with_science:
                requirements.extend(["-r", stage / "requirements-science.txt"])
            if with_extras:
                requirements.extend(["-r", stage / "requirements-extras.txt"])
            if with_layout:
                requirements.extend(["-r", stage / "requirements-layout.txt"])
            reused = (os.name == "nt" and upgrade and previous == features
                    and not with_fonts
                    and _reuse_windows_env(dest, stage, doctor, features))
            if reused:
                print("已复用并验证 Windows 依赖，跳过重新下载与安装。", file=sys.stderr)
            else:
                if uv:
                    run(uv, "venv", "--python", sys.executable, env)
                else:
                    run(sys.executable, "-m", "venv", env)
                print("准备复习工具与 PDF 排版环境…", file=sys.stderr)
                install_pkgs(requirements, 600 if any(features.values()) else 150)
                if not shutil.which("typst") or os.environ.get("RECALLFORGE_PRIVATE_TYPST") == "1":
                    try:
                        install_pkgs(["typst==0.15.2", "--only-binary=:all:"], 90)
                    except subprocess.SubprocessError as exc:
                        print(f"PDF 排版组件下载失败，仍可使用网页。{exc}", file=sys.stderr)
            (stage / options.name).write_text(json.dumps(features), encoding="utf-8")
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

            preview = {} if reused else doctor(stage)
            if preview.get("typst") and not preview.get("pdf_ready") and not with_fonts:
                try:
                    _provision_open_fonts(stage / "fonts", single=True)
                except (OSError, ValueError) as exc:
                    print(f"自动准备中文字体失败：{exc}", file=sys.stderr)
            if not _matches(stage, hashes):
                raise ValueError("复制后文件不完整，保留原版本")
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
                                stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE,
                                timeout=15,
                            )
                        else:
                            raise
                    added.append(alias)
                report = doctor(dest)
                if report.get("core_ready") is False:
                    raise ValueError("依赖校验失败，保留原版本")
                if not report["pdf_ready"] and backup.exists():
                    raise ValueError("新版本 PDF 未就绪，已保留原安装。请检查 Typst 和中文字体后重试")
            except BaseException:
                for alias in added:
                    if alias.is_symlink():
                        alias.unlink()
                    elif os.name == "nt" and alias.exists():
                        subprocess.run(["cmd", "/c", "rmdir", str(alias)], stdin=subprocess.DEVNULL, timeout=15, check=False)
                if moved:
                    _safe_rename(dest, stage)
                if backup.exists():
                    _safe_rename(backup, dest)
                raise
        return report

    if report is None:
        report = deploy()
    report["skill_path"] = str(dest)
    report["skipped_aliases"] = skipped_aliases
    report["next_step"] = (
        f"打开 {dest / 'SKILL.md'}：若用户尚未说明具体学习任务，请直接在回复末尾按 Markdown 列表格式原样展示「欢迎语」01–08 功能菜单"
        "（保留标题、空行与每项独立 `- ` 分行，禁止压成一段），让其回复编号开始；后续随时说「菜单」可重新调出。"
    )
    if global_install and (root / "Doubao/skills/termfinale/SKILL.md").is_file():
        report["doubao_notice"] = "检测到豆包单独入口。若技能菜单重复，请优先选择新版全局技能，无需重新导入。"

    report["linked_hosts"] = [str(root.joinpath(*rel, "termfinale")) for _, rel in host_targets
                              if root.joinpath(*rel, "termfinale").resolve() == dest]
    if backup.exists():
        print(f"旧版保留在 {backup}", file=sys.stderr)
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
            try:
                all_migrated.extend(_migrate_local_shadow(resolved, root, dest))
            except (ValueError, OSError) as exc:
                report.setdefault("migration_warnings", []).append(str(exc))
                print(f"请检查旧课程技能：{exc}", file=sys.stderr)
        if all_migrated:
            print(
                "已自动迁移并备份旧版项目内技能（避免旧版覆盖新版，你的课件与 profile.json 均完整保留）："
                + "; ".join(all_migrated),
                file=sys.stderr,
            )
        print(
            f"已全局安装到 {root}（宿主入口见检查结果）。"
            f"若用户尚未说明具体学习任务，请立即打开 {dest / 'SKILL.md'}，按其中「欢迎语」的 Markdown 列表格式原样展示 01–08 功能菜单"
            "（保留标题、空行与 `- ` 逐项分行，禁止压成一段）让用户直接回复编号开始；随时说「菜单」可重新调出。",
            file=sys.stderr,
        )
    else:
        print(
            f"已安装到 {root}。若用户尚未说明具体学习任务，请立即打开 {dest / 'SKILL.md'}，按其中「欢迎语」的 Markdown 列表格式原样展示 01–08 功能菜单"
            "（保留标题、空行与 `- ` 逐项分行，禁止压成一段）；随时说「菜单」可重新调出。",
            file=sys.stderr,
        )
    if not quiet:
        print(json.dumps(report, ensure_ascii=False))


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
        choices=["agents", "codex", "claude", "cursor", "dsh", "kimi", "workbuddy", "antigravity", "all"],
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
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"安装未完成：{exc}")
