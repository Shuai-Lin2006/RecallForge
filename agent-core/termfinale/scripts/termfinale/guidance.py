"""One decision per turn. Only explicitly saved, course-specific preferences persist."""

import hashlib
import json
import os
from tempfile import NamedTemporaryFile
from platformdirs import user_config_path


def state_dir():
    return user_config_path("RecallForge", appauthor=False)


def store(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf8", delete=False) as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(f.name, path)


def options(cmd):
    cmd.add_argument("--course", default="")
    cmd.add_argument("--reply", type=str.upper, choices=list("ABCD"))
    cmd.add_argument("--goal", choices=["学懂", "练题", "冲刺", "诊断", "整理", "笔记"])
    for name in ("level", "focus", "time", "deliver"):
        cmd.add_argument("--" + name)
    for name in ("skip", "remember", "forget"):
        cmd.add_argument("--" + name, action="store_true")


def decide(a):
    course = a.course.strip()
    fields = dict(
        course=course,
        goal=a.goal,
        level=a.level,
        focus=a.focus,
        time=a.time,
        deliver=a.deliver,
    )

    def ask(key, message):
        return dict(status="ask", field=key, prompt=message, current=fields)

    if not course and a.goal in ("整理", "笔记") and not (a.remember or a.forget):
        return dict(status="ready", current=fields)
    if not course:
        return ask("course", "这次想学哪门课？可以发资料、链接，或直接说章节。")
    key = hashlib.sha256(course.casefold().encode()).hexdigest()
    path = state_dir() / "courses" / (key + ".json")
    if a.forget:
        path.unlink(missing_ok=True)
        return dict(status="forgotten", course=course)
    if a.remember:
        if not a.level:
            raise ValueError("只保存明确提供的本门课基础，请指定 --level")
        store(path, dict(level=a.level))
    if not a.level and path.is_file() and not path.is_symlink():
        try:
            value = json.loads(path.read_text(encoding="utf8"))["level"]
            if isinstance(value, str) and value.strip():
                fields["level"] = value
        except (OSError, KeyError, ValueError, TypeError):
            pass
    if a.reply and not a.skip:
        if not a.goal:
            a.goal, level = {
                "A": ("学懂", "零基础"),
                "B": ("练题", "听懂但不会做题"),
                "C": ("冲刺", None),
                "D": ("诊断", None),
            }[a.reply]
            fields["goal"] = a.goal
            fields["level"] = level or fields["level"]
        elif a.goal in ("学懂", "练题", "冲刺") and not (fields["level"] or a.focus):
            if a.goal == "冲刺" and not a.time:
                raise ValueError("时间问题需要 --time 或 --skip")
            fields["level"] = {
                "A": "零基础",
                "B": "听懂但不会做题",
                "C": "只补难点",
                "D": "按推荐",
            }[a.reply]
        else:
            raise ValueError("没有待回答的选项，请按当前课程重新判断")
    if not a.skip:
        if not a.goal:
            return ask(
                "goal",
                f"《{course}》这次最想解决什么？\nA 从基础学起\nB 听懂了但不会做题\nC 考前抓重点\nD 先测一道\n回字母或直接说需求，也可以跳过。",
            )
        if a.goal == "冲刺" and not a.time:
            return ask(
                "time", f"《{course}》离考试还有多久？今天 / 三天内 / 一周以上 / 跳过"
            )
        if a.goal in ("学懂", "练题", "冲刺") and not (fields["level"] or a.focus):
            return ask(
                "level",
                f"《{course}》从哪里讲起？A 从头讲  B 会概念，带我做题  C 只补难点  D 按推荐",
            )
    return dict(status="diagnose" if a.goal == "诊断" else "ready", current=fields)
