"""Local, stateless tool entry point (G1.2 Universal Content Architecture)."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from importlib.util import find_spec
from pydantic import RootModel, ValidationError
from . import __version__
from .assets import Regions, extract_pdf_toc, has_soffice, has_tesseract
from .audit import check
from .contracts import (
    CoursePack,
    Draft,
    migrate_draft_to_pack,
    parse_content_data,
)
from .documents import Ledger, ingest, ingest_with_assets
from .engine import plan, update
from .outputs import new_file
from .profile_model import Recall, Request, SkillCheck
from .publication import PublicationDocument
from .verifiers import list_verifiers


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("重复 JSON 字段")
    return dict(pairs)


def _read_json_bytes(path: Path, limit: int = 2) -> bytes:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit * 1024**2:
        raise ValueError(f"只接受 {limit} MiB 内本地 JSON")
    raw = path.read_bytes()
    # Windows PowerShell 5 writes redirected output as UTF-16LE by default.
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        raw = raw.decode("utf-16").encode("utf-8")
    raw = raw.removeprefix(b"\xef\xbb\xbf")
    json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    return raw


def read(path: Path, model):
    raw = _read_json_bytes(path)
    return model.model_validate_json(raw)


def read_content(path: Path):
    raw = _read_json_bytes(path)
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("内容文件必须为 JSON 对象")
    return parse_content_data(data)


def save(path: Path, data, limit_mb: int = 2):
    raw = json.dumps(data, ensure_ascii=False, indent=2).encode()
    if len(raw) > limit_mb * 1024**2:
        raise ValueError(f"输出超过 {limit_mb} MiB，请拆分课程并保留原始记录")
    with new_file(path) as tmp:
        tmp.write_bytes(raw)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def execute(argv):
    p = Parser(prog="tf")
    sub = p.add_subparsers(dest="action", required=True)
    for action in [
        "doctor",
        "schema",
        "toc",
        "ingest",
        "search",
        "blueprint",
        "plan",
        "mine",
        "record",
        "review",
        "sync",
        "migrate",
        "merge-packs",
        "check",
        "grade",
        "export",
        "anki",
        "web",
        "math-ocr",
        "mcp",
    ]:
        cmd = sub.add_parser(action)
        if action in ("check", "export"):
            cmd.add_argument("--deep", action="store_true")
        if action == "schema":
            cmd.add_argument(
                "name",
                choices=[
                    "profile",
                    "draft",
                    "pack",
                    "ledger",
                    "regions",
                    "publication",
                ],
            )
        if action == "toc":
            cmd.add_argument("file", type=Path)
            cmd.add_argument("--max-entries", type=int, default=300)
        if action == "search":
            cmd.add_argument("ledger", type=Path)
            cmd.add_argument("query")
            cmd.add_argument("--limit", type=int, default=6)
            cmd.add_argument("--layout-only", action="store_true")
        if action == "blueprint":
            cmd.add_argument("profile", type=Path)
            cmd.add_argument("course")
            cmd.add_argument("--levels", nargs=3, type=int, required=True)
            cmd.add_argument("--points", type=int, required=True)
        if action == "migrate":
            cmd.add_argument("draft", type=Path)
            cmd.add_argument("--out", type=Path, required=True)
        if action == "merge-packs":
            cmd.add_argument("packs", nargs="+", type=Path)
            cmd.add_argument("--out", type=Path, required=True)
        if action == "sync":
            cmd.add_argument("profile", type=Path)
            cmd.add_argument("session", type=Path)
            cmd.add_argument("--out", type=Path, required=True)
        if action == "math-ocr":
            cmd.add_argument("image", type=Path)
        if action == "mine":
            cmd.add_argument("profile", type=Path)
            cmd.add_argument("papers", nargs="+", type=Path)
            cmd.add_argument("--course", default=None)
            cmd.add_argument("--lectures", nargs="*", type=Path, default=None)
            cmd.add_argument("--apply", action="store_true", default=False)
            cmd.add_argument("--out", type=Path, default=None)
        if action in ("plan", "review", "record", "check", "grade", "export", "anki", "web"):
            cmd.add_argument("profile", type=Path)
        if action == "grade":
            cmd.add_argument("--responses", type=Path, required=True)
        if action == "review":
            cmd.add_argument("course")
            cmd.add_argument("topic")
            cmd.add_argument("card")
            cmd.add_argument("rating", choices=["Again", "Hard", "Good", "Easy"])
            cmd.add_argument(
                "--at", required=True, type=datetime.datetime.fromisoformat
            )
        if action == "record":
            cmd.add_argument("course")
            cmd.add_argument("topic")
            cmd.add_argument("kind")
            cmd.add_argument("correct", type=int)
            cmd.add_argument("total", type=int)
        if action in ("check", "grade", "export", "anki", "web"):
            cmd.add_argument("draft", type=Path)
        if action in ("ingest", "check", "grade", "export", "anki", "web"):
            cmd.add_argument("files", nargs="+", type=Path)
            cmd.add_argument("--regions", type=Path)
            cmd.add_argument("--layout", action="store_true")
            cmd.add_argument("--ocr", action="store_true", default=False)
            cmd.add_argument("--pages", default=None, help="PDF 1-based 页码范围，如 1-40 或 86-98,120-135（保留原页码）")
            cmd.add_argument("--no-render-slides", action="store_true", default=False)
        if action == "ingest":
            cmd.add_argument("--assets-dir", type=Path, default=None)
            cmd.add_argument("--out", type=Path, default=None, help="将完整索引写入 UTF-8 文件并仅输出精简摘要")
            cmd.add_argument("--brief", action="store_true", help="仅返回文件、单元数量与前 12 条定位预览")
        if action in ("export", "anki", "web", "review", "record", "grade"):
            cmd.add_argument("--out", type=Path, required=True)

        if action in ("check", "export"):
            cmd.add_argument(
                "--brief", action="store_true", help="只显示结论、覆盖范围与待复核项"
            )
        if action == "export":
            cmd.add_argument("--preview", action="store_true", help="逐页渲染 PDF 复核图，保存在内部 review 目录")
            cmd.add_argument("--study-kit", action="store_true",
                             help="一次交付讲义、试卷、答案 PDF 和离线网页")
            cmd.add_argument("--expect-exam", type=int, help="学生要求的准确试题数")
            cmd.add_argument("--expect-drills", type=int, help="学生要求的准确练习数")
            cmd.add_argument("--pdf", nargs="+", choices=["lecture", "exam", "answers", "cram"],
                             help="选择 PDF，例如 --pdf lecture 或 --pdf exam answers")
            cmd.add_argument("--with-anki", action="store_true", default=False)
            cmd.add_argument("--with-web", action="store_true", default=False)
            cmd.add_argument("--all-outputs", action="store_true", default=False)

    from . import guidance, media, vault, journey
    vault.options(sub.add_parser('vault'))
    journey.options(sub.add_parser('start'))
    media.options(sub.add_parser("capture"))
    guidance.options(sub.add_parser("guide"))
    cmd = sub.add_parser("library")
    cmd.add_argument("folder", type=Path)
    cmd.add_argument("--brief", action="store_true", help="仅返回分科、重复和异常摘要")
    cmd.add_argument("--subject", action="append", default=[])
    cmd.add_argument("--out", type=Path)
    cmd = sub.add_parser("focus")
    cmd.add_argument("sources", type=Path, nargs="+")
    cmd.add_argument("--topic", action="append", required=True)
    cmd.add_argument("--pages")
    cmd.add_argument("--out", type=Path)
    cmd = sub.add_parser("captions")
    cmd.add_argument("--file", type=Path)
    cmd.add_argument("--url")
    cmd.add_argument("--out", type=Path, required=True)
    cmd = sub.add_parser("updates")
    cmd.add_argument("mode", choices=["on", "off", "check", "prepare"])
    cmd.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    if a.action == "start":
        return journey.execute(a)
    if a.action == "vault":
        return vault.execute(a)
    if a.action == "capture":
        return media.capture(a)
    if a.action == "guide":
        return guidance.decide(a)
    if a.action == "updates":
        from .releases import check as check_release
        return check_release(a.mode, a.out)
    if a.action in ("library", "focus"):
        from . import library
        if a.action == "focus":
            return library.focus(a)
        inventory = library.scan(a)
        if a.out:
            save(a.out, inventory)
        return library.brief(inventory) if a.brief else inventory
    if a.action == "captions":
        from .captions import capture
        if not a.file and not a.url:
            raise ValueError("需要 --file 或 --url")
        return capture(a)
    if a.action == "export":
        if sum(map(bool, (a.pdf, a.study_kit, a.all_outputs))) > 1:
            raise ValueError("--study-kit、--all-outputs 与 --pdf 只能选择一种")
        if a.study_kit:
            a.pdf = ["lecture", "exam", "answers"]
            a.with_web = True
        if any(n is not None and not 0 <= n <= 60 for n in (a.expect_exam, a.expect_drills)):
            raise ValueError("期望题量应为 0–60，超出请分册")
    if a.action == "doctor":
        from .releases import check as check_release
        active_fonts = None
        open_fonts = None
        font_source = None
        from .publish import typst_command
        renderer = typst_command()
        pdf_hint = None if renderer else "未找到 Typst 排版器，请检查安装环境或先导出网页。"
        if renderer:
            try:
                from .publish import font_selection

                sans, serif, is_open = font_selection()
                active_fonts = [sans, serif]
                if is_open:
                    open_fonts = [sans, serif]
                    font_source = "open_license"
                else:
                    font_source = "system_local"
            except ValueError:
                pdf_hint = "未检测到可用中文字体。可在安装时加 --with-fonts，或先导出网页。"
            except (OSError, subprocess.SubprocessError):
                pdf_hint = "Typst 字体检测失败或超时，请检查排版器能否运行，或先导出网页。"
        from importlib.metadata import PackageNotFoundError, version
        missing = []
        skill = Path(__file__).resolve().parents[2]
        for line in (skill / "requirements.txt").read_text(encoding="utf-8").splitlines():
            name, sep, pinned = line.partition("==")
            if sep:
                try:
                    if version(name) != pinned:
                        missing.append(line)
                except PackageNotFoundError:
                    missing.append(line)
        for file in ("scripts/termfinale/study.js", "references/deliver.md",
                     "references/electronics.md", "scripts/termfinale/analog.py",
                     "scripts/termfinale/engineering.py", "scripts/termfinale/logic_diagram.py",
                     "scripts/termfinale/journey.py", "scripts/termfinale/vault.py",
                     "scripts/termfinale/media.py", "references/flow.md",
                     "templates/lecture.typ", "templates/exam.typ", "templates/answers.typ"):
            if not (skill / file).is_file():
                missing.append(file)
        return dict(
            version=__version__,
            pdf_hint=pdf_hint,
            media_tools={
                **{key: bool(shutil.which(key)) for key in ("curl", "ffmpeg", "ffprobe", "yt-dlp", "whisper-cli", "tesseract")},
                "local_model": bool(media.model_file() and media.model_file().is_file()),
            },
            update_notice=check_release(),
            revision=f"v{__version__}",
            core_ready=not missing,
            missing_core=missing,
            trusted_code_enabled=os.getenv("TERMFINALE_TRUSTED_CODE") == "1",
            capabilities=[
                "guide", "library", "focus", "captions", "capture", "updates", "vault", "start",
                "prerequisites",
                "wilson95",
                "blueprint",
                "search",
                "regions",
                "pdf_toc_and_page_ranges",
                "watermark_filtering",
                "ocr_quality_gate",
                "fsrs",
                "pint",
                "schemdraw",
                "typst_diagrams",
                "exam_constraints",
                *(["layout"] if find_spec("opendataloader_pdf") and shutil.which("java") else []),
                "anki_export",
                "mcp_server",
                *(["trusted_code_tests"] if os.getenv("TERMFINALE_TRUSTED_CODE") == "1" else []),
                "chemistry_stoich",
                "finance_accounting",
                "rubric_points",
                *(["z3_logic"] if find_spec("z3") else []),
                *(["scipy_stats"] if find_spec("scipy") else []),
                *(["bm25s_rrf"] if find_spec("bm25s") else []),
                "phrase_expansion",
                "typst_math_formulas",
                "uncalibrated_diagnostic_ranking",
                "past_paper_mining",
                "circuit_netlist_mna",
                *(["organic_chem_rdkit"] if find_spec("rdkit") else []),
                *(["math_formula_ocr"] if find_spec("rapid_latex_ocr") else []),
                "error_taxonomy",
                "interactive_web_export",
                "session_sync_loopback",
                "chapter_pack_merge",
                "one_pass_bundle_export",
                "selective_pdf_export",
                "study_kit",
                "lecture_without_exam",
                "multimodal_md_txt_image_ingest",
            ],
            layout_package=find_spec("opendataloader_pdf") is not None,
            layout_docling=find_spec("docling") is not None,
            java_launcher=bool(shutil.which("java")),
            science_z3=find_spec("z3") is not None,
            science_scipy=find_spec("scipy") is not None,
            hybrid_bm25s=find_spec("bm25s") is not None,
            semantic_model2vec=find_spec("model2vec") is not None,
            organic_rdkit=find_spec("rdkit") is not None,
            math_ocr_latex=find_spec("rapid_latex_ocr") is not None,
            anki_genanki=find_spec("genanki") is not None,
            python=sys.version.split()[0],
            typst=bool(renderer),
            pdf_engine=("cli" if len(renderer) == 1 else "python" if renderer else None),
            open_fonts=open_fonts,
            active_fonts=active_fonts,
            font_source=font_source,
            pdf_ready=bool(active_fonts) and not missing,
            install_hints={
                "typst": "brew install typst (macOS) / winget install Typst.Typst (Windows)"
                if not renderer
                else None,
                "open_fonts": "sh install.sh <课程目录> --upgrade --with-fonts (自动下载 SIL OFL 1.1 Noto SC 到插件私有目录)"
                if not active_fonts
                else None,
                "science": "sh install.sh <课程目录> --upgrade --with-science (可选安装 SciPy / Z3 / BM25S)"
                if not (find_spec("scipy") and find_spec("z3") and find_spec("bm25s"))
                else None,
                "fallback_without_pdf": "未装 Typst/字体时仍可直接运行 tf web 导出免字体单文件离线交互 HTML 工作台",
            },
            ocr_tesseract=has_tesseract(),
            slide_renderer_soffice=has_soffice(),
            verifiers=list_verifiers(),
        )
    if a.action == "schema":
        return {
            "profile": Request,
            "draft": Draft,
            "pack": CoursePack,
            "ledger": Ledger,
            "regions": Regions,
            "publication": PublicationDocument,
        }[a.name].model_json_schema()
    if a.action == "toc":
        if a.file.suffix.lower() != ".pdf" or a.file.is_symlink() or not a.file.is_file():
            raise ValueError("tf toc 仅支持本地 PDF 文件")
        if a.file.stat().st_size > 256 * 1024 * 1024:
            raise ValueError("输入文件超过 256 MiB")
        raw = a.file.read_bytes()
        info = extract_pdf_toc(raw, max_entries=max(1, min(1000, a.max_entries)))
        return dict(
            ok=True,
            file=a.file.name,
            sha256=hashlib.sha256(raw).hexdigest(),
            **info,
        )
    if a.action == "math-ocr":
        from .math_ocr import recognize_formula_image

        return recognize_formula_image(a.image.read_bytes())
    if a.action == "merge-packs":
        from .pack_tools import merge_course_packs

        loaded = [read_content(p) for p in a.packs]
        merged, summary = merge_course_packs(loaded)
        save(a.out, merged.model_dump(mode="json", exclude_none=True))
        summary["out"] = str(a.out)
        return summary
    if a.action == "migrate":
        legacy = read(a.draft, Draft)
        migrated = migrate_draft_to_pack(legacy)
        save(a.out, migrated.model_dump(mode="json", exclude_none=True))
        return dict(
            ok=True,
            migrated_to=str(a.out),
            schema_version=migrated.schema_version,
            topics=len(migrated.topics),
            drills=len(migrated.drills),
            exam=len(migrated.exam),
        )
    if a.action == "search":
        from .retrieval import search

        return search(
            Ledger.model_validate_json(_read_json_bytes(a.ledger, 64)),
            a.query,
            a.limit,
            layout_only=a.layout_only,
        )
    regions = read(a.regions, Regions) if getattr(a, "regions", None) else None
    if a.action == "ingest":
        ledger_obj = ingest(
            a.files,
            assets_dir=a.assets_dir,
            regions=regions,
            layout=a.layout,
            enable_ocr=a.ocr,
            render_native_shapes=not a.no_render_slides,
            pages=a.pages,
        )
        data = ledger_obj.model_dump()
        if a.out:
            save(a.out, data, limit_mb=64)
        if a.out or a.brief:
            units = data.get("units", [])
            failed = [
                dict(id=u["id"], file=u["file"], location=u["location"], state=u["state"])
                for u in units
                if u.get("state") in ("failed", "empty")
            ]
            return dict(
                ok=not any(u.get("state") == "failed" for u in units),
                ledger=str(a.out) if a.out else None,
                files=data.get("files", []),
                unit_count=len(units),
                asset_count=len(data.get("assets", [])),
                conflict_count=len(data.get("conflicts", [])),
                failed=failed[:12],
                preview=[
                    dict(
                        id=u["id"],
                        file=u["file"],
                        location=u["location"],
                        state=u["state"],
                        sample=(u.get("raw") or "")[:120],
                    )
                    for u in units[:12]
                ],
                omitted_units=max(0, len(units) - 12),
            )
        return data

    req = read(a.profile, Request)
    if a.action == "blueprint":
        from .assessment import propose

        return propose(req, a.course, a.levels, a.points)
    if a.action == "plan":
        return plan(req)
    if a.action == "mine":
        from .exam_miner import apply_mined_signals, mine_past_exams

        res = mine_past_exams(
            req,
            a.papers,
            lecture_paths=a.lectures,
            course_name=a.course,
        )
        if a.apply:
            if not a.out:
                raise ValueError("--apply 须同时指定 --out 输出更新后的 profile.json")
            updated = apply_mined_signals(req, res)
            save(a.out, updated.model_dump(mode="json", exclude_none=True))
            res["applied_to"] = str(a.out)
        return res
    if a.action == "review":
        from .memory import record_review

        updated = record_review(
            req, a.course, a.topic, a.card, Recall(rating=a.rating, at=a.at)
        )
        result = plan(updated)
        save(a.out, updated.model_dump(mode="json", exclude_none=True))
        return result
    if a.action == "record":
        updated = update(
            req,
            a.course,
            a.topic,
            SkillCheck(kind=a.kind, correct=a.correct, total=a.total),
        )
        save(a.out, updated.model_dump(mode="json", exclude_none=True))
        return plan(updated)
    if a.action == "sync":
        from .session_sync import sync_review_session

        sess = json.loads(_read_json_bytes(a.session, 8).decode("utf-8"))
        updated, sync_res = sync_review_session(req, sess)
        save(a.out, updated.model_dump(mode="json", exclude_none=True))
        sync_res["out"] = str(a.out)
        return sync_res

    content = read_content(a.draft)
    ledger, asset_store = ingest_with_assets(
        a.files,
        regions=regions,
        layout=a.layout,
        enable_ocr=a.ocr,
        render_native_shapes=not a.no_render_slides,
        pages=a.pages,
    )
    if os.getenv("TERMFINALE_TRUSTED_CODE") != "1":
        from .contracts import ensure_course_pack

        pack = ensure_course_pack(content)
        items = [*pack.drills, *pack.exam,
                 *(b for t in pack.topics for b in t.blocks if b.kind == "example")]
        if any(q.verification and q.verification.verifier == "code_test" for q in items):
            raise ValueError("拒绝执行课程代码。仅在隔离环境审阅可信代码和作答后设置 TERMFINALE_TRUSTED_CODE=1")
    report = check(req, content, ledger)
    if getattr(a, "deep", False):
        from .contracts import ensure_course_pack
        from .library import review_lesson
        review_lesson(ensure_course_pack(content), ledger, report)
    if a.action == "export":
        from .contracts import ensure_course_pack

        pack = ensure_course_pack(content)
        for label, expected, actual in (("试卷", a.expect_exam, len(pack.exam)),
                                        ("练习", a.expect_drills, len(pack.drills))):
            if expected is not None and expected != actual:
                report["errors"].append(f"{label}要求 {expected} 题，实际 {actual} 题，请补齐或修订课程包")
                report["ok"] = False
    if a.action == "grade" and report["ok"]:
        from .feedback import grade, session_answers

        raw = _read_json_bytes(a.responses, 8)
        data = json.loads(raw)
        from_snapshot = (
            isinstance(data, dict)
            and data.get("format") == "termfinale.review.v1"
            and isinstance(data.get("answers"), dict)
        )
        if from_snapshot:
            responses, manual = session_answers(data, content, report)
            if len(json.dumps(responses, ensure_ascii=False).encode()) > 2 * 1024**2:
                raise ValueError("可判分作答超过 2 MiB，请按题号分批提交")
        else:
            if len(raw) > 2 * 1024**2:
                raise ValueError("作答文件超过 2 MiB")
            responses = RootModel[dict[str, str]].model_validate(data).root
            manual = []
        updated, scores = grade(
            req, content, report, responses, from_snapshot=from_snapshot
        )
        if manual:
            scores["manual_review_ids"] = manual
        save(a.out, updated.model_dump(mode="json", exclude_none=True))
        return scores
    if a.action == "anki" and report["ok"]:
        from .anki_export import export_anki

        return export_anki(a.out, req, content, report, asset_store=asset_store)
    if a.action == "web" and report["ok"]:
        from .interactive_export import export_interactive_html

        def read_crop(ti, ri, unit, box):
            from io import BytesIO
            from .publish import crop_source

            buf = BytesIO()
            crop_source(a.files, unit, box, buf)
            return buf.getvalue()

        return export_interactive_html(
            req, content, ledger, a.out, asset_store=asset_store, report=report,
            crop_reader=read_crop,
        )
    if a.action == "export" and report["ok"]:
        from .publish import publish

        def extras(dest):
            volumes = a.pdf or (["lecture", "exam", "answers", "cram"] if pack.exam else ["lecture"])
            files = [name + ".pdf" for name in dict.fromkeys(volumes)]
            if a.with_anki or a.all_outputs:
                from .anki_export import export_anki

                info = export_anki(dest / "deck.apkg", req, content, report, asset_store=asset_store)
                files.append("deck.apkg")
                report["anki"] = dict(info, file=str(a.out / "deck.apkg"))
            if a.with_web or a.all_outputs:
                from .interactive_export import export_interactive_html

                info = export_interactive_html(
                    req, content, ledger, dest / "study_app.html",
                    asset_store=asset_store, report=report,
                    crop_reader=lambda ti, ri, *_: (dest / "assets" / f"src-{ti}-{ri}.png").read_bytes(),
                )
                if not info.get("ok") or info["questions"] != len(pack.exam) + len(pack.drills):
                    raise ValueError("离线网页题量与课程包不符")
                files.append("study_app.html")
                # The outer report already contains the same per-topic coverage.
                info.pop("coverage", None)
                report["web"] = dict(info, html=str(a.out / "study_app.html"))
            # Verify staged artifacts before the atomic rename. Never hand out internal audit files.
            report["delivery"] = []
            for name in files:
                path = dest / name
                if not path.is_file() or not path.stat().st_size:
                    raise ValueError(f"交付文件缺失或为空：{name}")
                report["delivery"].append({"path": str((a.out / name).absolute()), "bytes": path.stat().st_size})

        report["output"] = publish(
            a.out,
            content,
            report,
            a.files,
            asset_store=asset_store,
            enable_ocr=a.ocr,
            render_native_shapes=not a.no_render_slides,
            extras=extras,
            preview=a.preview,
            documents=a.pdf or (("lecture", "exam", "answers", "cram") if a.all_outputs else None),
        )
    if getattr(a, "brief", False):
        summary = {
            key: report[key]
            for key in (
                "ok",
                "errors",
                "warnings",
                "coverage",
                "review_queue",
                "blueprint",
                "exam_summary",
                "next_drill",
            )
        }
        if "output" in report:
            summary["delivery"] = report["delivery"]
            if a.preview:
                summary["review_sheets"] = {k: v["review_sheets"] for k, v in report["output"].items()}
            summary["pdf_files"] = [str(a.out / (name + ".pdf")) for name in report["output"]]
            summary["pages"] = {
                name: info["page_count"] for name, info in report["output"].items()
            }
        if "anki" in report:
            summary["anki"] = report["anki"]
        if "web" in report:
            summary["web"] = report["web"]
        return summary
    report["sources"] = report["ledger"].pop("files")
    report["assets"] = report["ledger"].pop("assets", [])
    report["index"] = [u for u in report["ledger"].pop("units") if u["topics"]]
    return report


def action_failed(action: str, result: dict) -> bool:
    """An ingestion ledger can carry partial results alongside failed units."""
    return not result.get("ok", True) or (
        action == "ingest"
        and any(u.get("state") == "failed" for u in result.get("units", []))
    )


def main():
    os.umask(0o077)
    start = time.monotonic()
    args = sys.argv[1:]
    if args and args[0] == "mcp":
        from .mcp_server import serve_stdio

        return serve_stdio()
    try:
        result = execute(args)
        code = 2 if action_failed(args[0] if args else "", result) else 0
    except ValidationError as e:
        result = {
            "error_count": e.error_count(),
            "errors_truncated": e.error_count() > 12,
            "ok": False,
            "errors": e.errors(
                include_input=False, include_url=False, include_context=False
            )[:12],
        }
        code = 2
    except (ValueError, OSError, RuntimeError, RecursionError) as e:
        result = {"ok": False, "errors": [str(e)[:600]]}
        code = 2
    except Exception as e:
        result = {"ok": False, "errors": [type(e).__name__]}
        code = 1
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    print(payload)
    action = (
        args[0]
        if args
        and args[0]
        in (
            "doctor", "guide", "library", "focus", "captions", "capture", "updates", "vault", "start",
            "schema",
            "toc",
            "ingest",
            "search",
            "blueprint",
            "plan",
            "mine",
            "record",
            "review",
            "sync",
            "migrate",
            "merge-packs",
            "check",
            "grade",
            "export",
            "anki",
            "web",
            "math-ocr",
            "mcp",
        )
        else "usage"
    )
    print(
        json.dumps(
            dict(
                time=datetime.datetime.now(datetime.UTC).isoformat(),
                command=action,
                exit=code,
                ms=round(1000 * (time.monotonic() - start)),
                sha256=hashlib.sha256((payload + "\n").encode()).hexdigest(),
            )
        ),
        file=sys.stderr,
    )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
