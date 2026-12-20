"""Package the local project pointer for desktop skill import, without user data."""

import argparse
import hashlib
from pathlib import Path
from zipfile import ZipFile, ZipInfo


def attachment_instructions(content: bytes) -> bytes:
    """Share the same decision rules with hosts that cannot run local tools."""
    text = content.decode("utf8")
    rules = text[text.index("**先确认复习目标") : text.index("\n\n- 配图默认")]
    rules = rules.replace(
        "只在能执行已安装核心时用 tf guide 判断下一步。没有工具也严格按以下顺序。", ""
    )
    header = text.split("---\n", 2)[1]
    fallback = text.split("### 附件模式", 1)[1].split("\n", 1)[1]
    return (
        "---\n" + header + "---\n\n# RecallForge 附件模式\n\n"
        "仅在用户明确启用本流程时使用。无需本机脚本，不能承诺跨会话记忆或软件升级。\n\n"
        + rules
        + "\n\n## 从实际附件到交付\n"
        + fallback
    ).encode("utf8")


def build(output: Path, portable=False) -> None:
    name = "termfinale/SKILL.md"
    content = (Path(__file__).parent / name).read_bytes()
    if portable:
        content = attachment_instructions(content)
        if output.suffix == ".md":
            with output.open("xb") as f:
                f.write(content)
            return
    with ZipFile(output, "x") as archive:
        archive.writestr(ZipInfo(name), content)
    print(hashlib.sha256(output.read_bytes()).hexdigest(), output.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--portable", action="store_true")
    args = parser.parse_args()
    build(args.output, args.portable)
