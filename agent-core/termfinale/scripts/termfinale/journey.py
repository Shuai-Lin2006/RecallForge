"""One short, resumable conversation per course. No global active course."""

from datetime import datetime, timezone
import json
from pathlib import Path

from .guidance import store
from .vault import open_vault, safe_label, remembered, exclusive

ICONS = {
    "01": "📂",
    "02": "⚡",
    "03": "📖",
    "04": "🎬",
    "05": "🧩",
    "06": "📝",
    "07": "🎯",
    "08": "🗂️",
}

MENU = {
    "01": ("整理资料", "多门课自动分科、按内容查重", "目录"),
    "02": ("考前复习", "按老师重点和剩余时间高效冲刺", "资料 目录 试卷"),
    "03": ("教材精讲", "补足前置推导，配例题与自测", "资料 目录 无资料"),
    "04": ("视频与图文", "B站/抖音链接、字幕或板书做笔记", "链接 媒体"),
    "05": ("融合讲义", "教材、课件、网课和真题对照出讲义", "资料 目录 链接 媒体"),
    "06": ("真题研究", "历年卷题型归纳与原题回查", "试卷"),
    "07": ("练习与模拟", "专项练题、模拟卷或先测一道", "试卷 资料 无资料"),
    "08": ("我的知识库", "找回上次讲义，接着学或换课", "续学"),
}

QUESTIONS = {
    "time": ("离考试还有多久？", ["明天", "两三天", "一周左右", "时间充足"]),
    "level": (
        "从哪里讲起最合适？",
        ["从头讲", "学过但忘了", "概念懂，做题卡住", "只补难点"],
    ),
    "scope": (
        "这次主要按什么来挑内容？",
        ["老师划的重点", "历年卷", "两者结合", "指定课程的全部内容"],
    ),
    "style": (
        "遇到难点，你希望我怎么讲？",
        ["用生活里的例子", "一步步推导", "从典型题倒推", "按内容选择"],
    ),
    "deliver": (
        "最后你想怎么用这份资料？",
        ["打印讲义", "边读边练的离线网页", "讲义和练习答案", "只在这里学"],
    ),
    "media": (
        "这份内容你想怎么用？",
        ["快速抓重点", "带回看位置的详细笔记", "结合已有教材讲透", "整理例题和解法"],
    ),
    "practice": (
        "你想怎么练？",
        ["先测一道", "只练薄弱题型", "按样卷模拟", "先做再看答案"],
    ),
}


def options(cmd):
    cmd.add_argument(
        "--input",
        choices=["空", "资料", "目录", "试卷", "链接", "媒体", "无资料", "续学"],
        default="空",
    )
    cmd.add_argument("--resume", action="store_true")
    cmd.add_argument("--all", action="store_true")
    cmd.add_argument("--workspace", type=Path)
    cmd.add_argument("--vault", type=Path)
    cmd.add_argument("--course")
    cmd.add_argument("--choose")
    cmd.add_argument("--reply")
    cmd.add_argument("--context", help="临时对话使用上轮返回值，不落盘")
    cmd.add_argument("--progress")
    cmd.add_argument("--new", action="store_true")
    cmd.add_argument("--back", action="store_true")
    cmd.add_argument("--skip", action="store_true")
    for key in QUESTIONS:
        cmd.add_argument("--" + key)


def menu(a):
    if a.workspace and a.input == "空":
        # Names only in a user-authorized workspace. No recursive scan on startup.
        ws = a.workspace.resolve()
        if ws == Path.home() or ws == Path(ws.anchor) or a.workspace.is_symlink():
            raise ValueError("请指定课程工作区")
        examples = []
        for file in ws.iterdir():
            if (
                not file.is_symlink()
                and not file.name.startswith(".")
                and file.is_file()
                and file.suffix.lower()
                in (".pdf", ".docx", ".pptx", ".mp4", ".md", ".txt", ".srt", ".vtt")
            ):
                examples.append(file.name)
                if len(examples) == 3:
                    break
        if examples and not a.all:
            listed = "、".join(f"`{name}`" for name in examples)
            return dict(
                status="ask",
                field="workspace",
                prompt=(
                    f"**检测到当前文件夹里有课程资料**：{listed}\n\n"
                    "要用这个文件夹里的资料吗？\n\n"
                    "- **A** 就用这里的资料\n"
                    "- **B** 我另外发给你\n"
                    "- **C** 先看看全部功能"
                ),
            )
    if a.input == "空" and not a.all:
        choices = [
            f"- {ICONS[k]} **`{k}` {name}** — {why}"
            for k, (name, why, _scenes) in MENU.items()
        ]
        return dict(
            status="menu",
            prompt=(
                "### 🎓 RecallForge 复习助手\n\n"
                "这次想先做哪件事？回复编号即可（支持多选，如 `02+05`），也可以直接把课件或链接发给我：\n\n"
                + "\n".join(choices)
                + "\n\n> **常用组合**：考前冲刺可回 `02+05`（重点 + 教材出讲义）｜网课配书可回 `04+05`｜随时说 **「菜单」** 可重新打开。"
            ),
        )
    matched = [
        (k, name, why)
        for k, (name, why, scenes) in MENU.items()
        if a.all or a.input in scenes.split()
    ]
    choices = [f"- {ICONS[k]} **`{k}` {name}** — {why}" for k, name, why in matched]
    example = "+".join(k for k, _, _ in matched[:2])
    return dict(
        status="menu",
        prompt=(
            f"**这次想先做哪件事？**（支持多选，如 `{example}`）\n\n"
            + "\n".join(choices)
            + "\n\n> 回复编号即可，也可直接说具体需求，或回复 **「菜单」** 查看全部功能。"
        ),
    )


def next_step(fields, ids):
    if "04" in ids and not fields.get("media"):
        return "media"
    if "02" in ids and not fields.get("time"):
        return "time"
    if "07" in ids and not fields.get("practice"):
        return "practice"
    if fields.get("practice") == "先测一道":
        return None
    if (
        ids.intersection({"02", "03", "05", "07"})
        or fields.get("media") == "结合已有教材讲透"
    ):
        order = ["level", "scope", "style", "deliver"]
        if "02" not in ids and "05" not in ids:
            order.remove("scope")
        return next((k for k in order if not fields.get(k)), None)
    return None


def execute(a):
    if a.resume and not a.vault:
        a.vault = remembered()
    with exclusive(a.vault if a.course else None):
        return _execute(a)


def _execute(a):
    if a.workspace and not a.course and not a.all:
        return menu(a)
    if not a.course:
        if a.vault and not a.all and a.input == "空":
            _, data = open_vault(a.vault)
            sessions = sorted(
                data.get("sessions", {}).items(),
                key=lambda p: p[1]["updated"],
                reverse=True,
            )
            if sessions:
                name, last = sessions[0]
                return dict(
                    status="resume",
                    course=name,
                    progress=last.get("progress"),
                    prompt=(
                        f"**上次在学《{name}》**，接下来怎么安排？\n\n"
                        "- **A** 接着上次继续学\n"
                        "- **B** 换一门课\n"
                        "- **C** 给这门课补充新资料\n"
                        "- **D** 打开完整功能菜单"
                    ),
                )
        if a.resume and not a.all and a.input == "空":
            return dict(
                status="ask",
                field="resume",
                prompt=(
                    "**还没找到上次的知识库记录**\n\n"
                    "你上次停在哪门课、哪一章？直接告诉我或发资料都行，回复 **「菜单」** 可重新打开全部功能。"
                ),
            )
        return menu(a)
    name = safe_label(a.course.strip())
    if a.vault:
        root, data = open_vault(a.vault)
    else:
        root, data = None, {}
        if a.context and not a.new:
            previous = json.loads(a.context)
            if previous.get("course") == name:
                data["sessions"] = {name: previous["session"]}
    sessions = data.setdefault("sessions", {})
    session = {} if a.new else sessions.get(name, {})
    if not a.choose and not session:
        a.input = "资料" if a.input == "空" else a.input
        return menu(a)
    old = session.get("tasks", [])
    tasks = (
        list(dict.fromkeys(k.strip().zfill(2) for k in a.choose.split("+")))
        if a.choose
        else old
    )
    if not tasks or not set(tasks) <= MENU.keys():
        raise ValueError("选择菜单中的编号，可用 + 组合")
    if a.choose and (old != tasks or session.get("confirmed")):
        progress = session.get("progress")
        keep = session.get("answers", {})
        session = {
            "tasks": tasks,
            "answers": {k: v for k, v in keep.items() if k in ("level", "style")},
        }
        if progress is not None:
            session["progress"] = progress
    fields = session.setdefault("answers", {})
    history = session.setdefault("history", [])
    if a.back and history:
        key, previous = history.pop()
        if previous is None:
            fields.pop(key, None)
        else:
            fields[key] = previous
        session.pop("confirmed", None)

    def change(k, v):
        if v and fields.get(k) != v:
            history.append([k, fields.get(k)])
            fields[k] = v
            session.pop("confirmed", None)

    if a.reply and a.reply.strip() in ("跳过", "按推荐", "按推荐做", "直接开始"):
        a.skip = True
        a.reply = None
    if a.reply:
        key = session.get("pending")
        if key == "confirm":
            if a.reply.strip() in ("1", "①", "确认", "开始", "开始生成"):
                session["confirmed"] = True
            else:
                return dict(
                    status="ask",
                    field="edit",
                    context=a.context,
                    prompt="想改哪一处？直接说就好，其他选项会保留。",
                )
        elif key in QUESTIONS:
            choices = QUESTIONS[key][1]
            answer = a.reply.strip()
            if (
                key in ("style", "deliver")
                and len(answer) > 1
                and all(ch in "ABCD" for ch in answer.upper())
            ):
                answer = "、".join(
                    choices["ABCD".index(c)] for c in dict.fromkeys(answer.upper())
                )
            elif answer.upper() in ("A", "B", "C", "D", "1", "2", "3", "4"):
                answer = choices["ABCD1234".index(answer.upper()) % 4]
            elif not answer or (len(answer) == 1 and answer.isascii()):
                raise ValueError("请回复当前选项或具体要求")
            change(key, answer)
        else:
            raise ValueError("这门课没有待回答的问题，请先选择任务")
    for k in QUESTIONS:
        change(k, getattr(a, k))
    if a.progress:
        session["progress"] = a.progress
    if a.skip:
        session["confirmed"] = True
    pending = None if session.get("confirmed") else next_step(fields, set(tasks))
    names = [MENU[x][0] for x in tasks]
    result = dict(
        course=name, tasks=names, answers=fields, progress=session.get("progress")
    )
    if pending:
        question, answers = QUESTIONS[pending]
        result.update(
            status="ask",
            prompt=(
                f"**《{name}》· {question}**\n\n"
                + "\n".join(f"- **{c}** {v}" for c, v in zip("ABCD", answers))
                + "\n\n> 回复字母或直接说具体情况，也可以说 **「按推荐做」** 直接开始，或说 **「菜单」** 换任务。"
            ),
        )
    elif fields.get("practice") == "先测一道":
        result.update(status="diagnose")
    elif not session.get("confirmed") and history:
        pending = "confirm"
        result.update(
            status="confirm",
            prompt=(
                f"**《{name}》· 确认一下方案**\n\n"
                f"- **任务**：{'、'.join(names)}\n"
                f"- **偏好**：{' · '.join(fields.values())}\n\n"
                "确认按这个方案开始吗？\n\n"
                "- **①** 开始生成\n"
                "- **②** 修改一下"
            ),
        )
    else:
        result.update(status="ready")
    session.update(
        pending=pending, updated=datetime.now(timezone.utc).isoformat(), tasks=tasks
    )
    sessions[name] = session
    if root:
        store(root / ".recallforge.json", data)
    else:
        result["context"] = json.dumps(
            dict(course=name, session=session),
            ensure_ascii=False,
            separators=(",", ":"),
        )
    return dict(field=pending, **result)
