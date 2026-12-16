"""Zero-dependency standard MCP (Model Context Protocol) stdio JSON-RPC 2.0 server.

Exposes RecallForge's exact deterministic CLI actions as MCP tools over stdin/stdout,
sharing the same validation, auditing, verification, and export pipeline as `tf`.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from . import __version__

from .cli import action_failed, execute

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "termfinale", "version": __version__}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "tf_doctor",
        "description": "Check RecallForge local runtime capabilities, verifiers, Typst fonts, and optional adapters.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "tf_schema",
        "description": "Return strict JSON Schema for profile, pack, draft, ledger, regions, or publication.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "enum": ["profile", "draft", "pack", "ledger", "regions", "publication"],
                }
            },
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_toc",
        "description": "Extract page count and bookmark TOC outline (with 1-based page ranges) from a local PDF without full ingestion.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file": {"type": "string"},
                "max_entries": {"type": "integer", "minimum": 1, "maximum": 1000},
            },
            "required": ["file"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_ingest",
        "description": "Ingest local PDF/PPTX/DOCX files into a verifiable Ledger with optional layout/OCR/regions/pages.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "files": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "assets_dir": {"type": "string"},
                "regions": {"type": "string"},
                "layout": {"type": "boolean"},
                "ocr": {"type": "boolean"},
                "pages": {"type": "string"},
            },
            "required": ["files"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_search",
        "description": "Search a saved Ledger snapshot using substring + FTS5 (+ optional BM25S RRF).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ledger": {"type": "string"},
                "query": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                "layout_only": {"type": "boolean"},
            },
            "required": ["ledger", "query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_plan",
        "description": "Compute prerequisite-ordered study schedule, Wilson mastery, and FSRS recall budget.",
        "inputSchema": {
            "type": "object",
            "properties": {"profile": {"type": "string"}},
            "required": ["profile"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_review",
        "description": "Record an explicit student FSRS recall rating and recompute the study schedule.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "profile": {"type": "string"},
                "course": {"type": "string"},
                "topic": {"type": "string"},
                "card": {"type": "string"},
                "rating": {"type": "string", "enum": ["Again", "Hard", "Good", "Easy"]},
                "at": {"type": "string"},
                "out": {"type": "string"},
            },
            "required": ["profile", "course", "topic", "card", "rating", "at", "out"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_blueprint",
        "description": "Generate an exam blueprint proposal via min-cost flow respecting topic constraints.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "profile": {"type": "string"},
                "course": {"type": "string"},
                "levels": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "minItems": 3,
                    "maxItems": 3,
                },
                "points": {"type": "integer", "minimum": 1},
            },
            "required": ["profile", "course", "levels", "points"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_check",
        "description": "Audit CoursePack citations, diagrams, anti-slop rules, and deterministic verifiers against originals.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "profile": {"type": "string"},
                "pack": {"type": "string"},
                "files": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "regions": {"type": "string"},
                "layout": {"type": "boolean"},
                "ocr": {"type": "boolean"},
                "pages": {"type": "string"},
                "brief": {"type": "boolean"},
            },
            "required": ["profile", "pack", "files"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_export",
        "description": "Export checked study files. Set study_kit=true for lecture, exam, answers PDFs and offline HTML, or pdf=['lecture'] for notes only.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "profile": {"type": "string"},
                "pack": {"type": "string"},
                "files": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "out": {"type": "string"},
                "regions": {"type": "string"},
                "layout": {"type": "boolean"},
                "ocr": {"type": "boolean"},
                "pages": {"type": "string"},
                "brief": {"type": "boolean"},
                "all_outputs": {"type": "boolean"},
                "study_kit": {"type": "boolean"},
                "preview": {"type": "boolean"},
                "with_web": {"type": "boolean"},
                "pdf": {"type": "array", "minItems": 1, "uniqueItems": True,
                        "items": {"enum": ["lecture", "exam", "answers", "cram"]}},
                "expect_exam": {"type": "integer", "minimum": 0, "maximum": 60},
                "expect_drills": {"type": "integer", "minimum": 0, "maximum": 60},
            },
            "required": ["profile", "pack", "files", "out"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_anki",
        "description": "Audit and export verified study cards and FSRS items to an Anki .apkg deck.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "profile": {"type": "string"},
                "pack": {"type": "string"},
                "files": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "out": {"type": "string"},
                "regions": {"type": "string"},
                "layout": {"type": "boolean"},
                "ocr": {"type": "boolean"},
                "pages": {"type": "string"},
            },
            "required": ["profile", "pack", "files", "out"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_grade",
        "description": "Deterministically grade student responses with error-cause taxonomy and write an updated study profile.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "profile": {"type": "string"},
                "pack": {"type": "string"},
                "files": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "responses": {"type": "string"},
                "out": {"type": "string"},
                "regions": {"type": "string"},
                "layout": {"type": "boolean"},
                "ocr": {"type": "boolean"},
                "pages": {"type": "string"},
            },
            "required": ["profile", "pack", "files", "responses", "out"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_mine",
        "description": "Mine empirical exam frequencies from past exam papers combined with prerequisite DAG centrality and generate 60+/85+/95+ tier study plans.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "profile": {"type": "string"},
                "papers": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "course": {"type": "string"},
                "lectures": {"type": "array", "items": {"type": "string"}},
                "apply": {"type": "boolean"},
                "out": {"type": "string"},
            },
            "required": ["profile", "papers"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_web",
        "description": "Audit and export a self-contained single-file offline interactive HTML5 study, timed mock exam, and FSRS flashcard workbench.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "profile": {"type": "string"},
                "pack": {"type": "string"},
                "files": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "out": {"type": "string"},
                "regions": {"type": "string"},
                "layout": {"type": "boolean"},
                "ocr": {"type": "boolean"},
                "pages": {"type": "string"},
            },
            "required": ["profile", "pack", "files", "out"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_math_ocr",
        "description": "Recognize a cropped mathematical formula image into LaTeX via optional RapidLaTeXOCR (marked ocr_unverified).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "image": {"type": "string"},
            },
            "required": ["image"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_sync",
        "description": "Batch-apply review_session.json exported from study_app.html (FSRS ratings & error causes) back into profile.json.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "profile": {"type": "string"},
                "session": {"type": "string"},
                "out": {"type": "string"},
            },
            "required": ["profile", "session", "out"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tf_merge_packs",
        "description": "Merge multiple chapter-level CoursePack JSON files for the same course into one unified CoursePack.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "packs": {"type": "array", "items": {"type": "string"}, "minItems": 2},
                "out": {"type": "string"},
            },
            "required": ["packs", "out"],
            "additionalProperties": False,
        },
    },
]


def _build_argv(name: str, args: dict[str, Any]) -> list[str]:
    if name == "tf_doctor":
        return ["doctor"]
    if name == "tf_schema":
        return ["schema", str(args["name"])]
    if name == "tf_toc":
        argv = ["toc", str(args["file"])]
        if args.get("max_entries") is not None:
            argv.extend(["--max-entries", str(args["max_entries"])])
        return argv
    if name == "tf_ingest":
        argv = ["ingest", *[str(f) for f in args["files"]]]
        if args.get("assets_dir"):
            argv.extend(["--assets-dir", str(args["assets_dir"])])
        if args.get("regions"):
            argv.extend(["--regions", str(args["regions"])])
        if args.get("layout"):
            argv.append("--layout")
        if args.get("ocr"):
            argv.append("--ocr")
        if args.get("pages"):
            argv.extend(["--pages", str(args["pages"])])
        return argv
    if name == "tf_search":
        argv = ["search", str(args["ledger"]), str(args["query"])]
        if args.get("limit") is not None:
            argv.extend(["--limit", str(args["limit"])])
        if args.get("layout_only"):
            argv.append("--layout-only")
        return argv
    if name == "tf_plan":
        return ["plan", str(args["profile"])]
    if name == "tf_review":
        return [
            "review",
            str(args["profile"]),
            str(args["course"]),
            str(args["topic"]),
            str(args["card"]),
            str(args["rating"]),
            "--at",
            str(args["at"]),
            "--out",
            str(args["out"]),
        ]
    if name == "tf_blueprint":
        lv = [str(x) for x in args["levels"]]
        return [
            "blueprint",
            str(args["profile"]),
            str(args["course"]),
            "--levels",
            *lv,
            "--points",
            str(args["points"]),
        ]
    if name == "tf_math_ocr":
        return ["math-ocr", str(args["image"])]
    if name == "tf_sync":
        return ["sync", str(args["profile"]), str(args["session"]), "--out", str(args["out"])]
    if name == "tf_merge_packs":
        return ["merge-packs", *[str(p) for p in args["packs"]], "--out", str(args["out"])]
    if name == "tf_mine":
        argv = ["mine", str(args["profile"]), *[str(p) for p in args["papers"]]]
        if args.get("course"):
            argv.extend(["--course", str(args["course"])])
        if args.get("lectures"):
            argv.extend(["--lectures", *[str(f) for f in args["lectures"]]])
        if args.get("apply"):
            argv.append("--apply")
        if args.get("out"):
            argv.extend(["--out", str(args["out"])])
        return argv
    if name in ("tf_check", "tf_export", "tf_anki", "tf_web", "tf_grade"):
        action = name.removeprefix("tf_")
        argv = [
            action,
            str(args["profile"]),
            str(args["pack"]),
            *[str(f) for f in args["files"]],
        ]
        if args.get("regions"):
            argv.extend(["--regions", str(args["regions"])])
        if args.get("layout"):
            argv.append("--layout")
        if args.get("ocr"):
            argv.append("--ocr")
        if args.get("pages"):
            argv.extend(["--pages", str(args["pages"])])
        if action == "grade":
            argv.extend(["--responses", str(args["responses"]), "--out", str(args["out"])])
        elif action in ("export", "anki", "web"):
            argv.extend(["--out", str(args["out"])])
        if action in ("check", "export") and args.get("brief"):
            argv.append("--brief")
        if action == "export":
            for key in ("all_outputs", "study_kit", "with_web", "preview"):
                if args.get(key):
                    argv.append("--" + key.replace("_", "-"))
            if "pdf" in args:
                pdf = args["pdf"]
                if not isinstance(pdf, list) or not pdf or any(
                    doc not in ("lecture", "exam", "answers", "cram") for doc in pdf
                ):
                    raise ValueError("无效的 PDF 册名")
                argv.extend(["--pdf", *pdf])
            for key in ("expect_exam", "expect_drills"):
                if key in args:
                    argv.extend(["--" + key.replace("_", "-"), str(args[key])])
        return argv
    raise ValueError(f"Unknown MCP tool: {name}")


def handle_request(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 MCP message and return a response dict (or None for notifications)."""
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    if "id" not in msg or str(method or "").startswith("notifications/"):
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        try:
            argv = _build_argv(tool_name, tool_args)
            result = execute(argv)
            is_err = action_failed(argv[0], result)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(result, ensure_ascii=False, indent=2),
                        }
                    ],
                    "isError": is_err,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"ok": False, "errors": [str(exc)[:600]]}, ensure_ascii=False)}],
                    "isError": True,
                },
            }
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def _read_mcp_messages(stream):
    """Yield raw JSON message strings supporting both NDJSON and Content-Length framing."""
    buf = getattr(stream, "buffer", None)
    if buf is None:
        for line in stream:
            t = line.strip()
            if t:
                yield t, False
        return
    while True:
        raw_line = buf.readline()
        if not raw_line:
            break
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        if line.lower().startswith("content-length:"):
            length = int(line.split(":", 1)[1].strip())
            # Consume remaining headers until blank line
            while True:
                hdr = buf.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = buf.read(length).decode("utf-8", errors="replace")
            if body.strip():
                yield body, True
        else:
            yield line, False


def serve_stdio() -> int:
    for text, framed in _read_mcp_messages(sys.stdin):
        try:
            msg = json.loads(text)
        except json.JSONDecodeError:
            resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
        else:
            resp = handle_request(msg)
        if resp is not None:
            payload = json.dumps(resp, ensure_ascii=False)
            if framed:
                raw = payload.encode("utf-8")
                out_buf = getattr(sys.stdout, "buffer", None)
                if out_buf is not None:
                    out_buf.write(f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw)
                    out_buf.flush()
                    continue
            sys.stdout.write(payload + "\n")
            sys.stdout.flush()
    return 0
