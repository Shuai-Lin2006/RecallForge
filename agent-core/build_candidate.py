"""Build a byte-reproducible source Skill from a committed Git tree."""

import argparse
import hashlib
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def build(revision, output):
    commit = (
        git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}")
        .decode()
        .strip()
    )
    files = {}
    for row in git("ls-tree", "-rz", commit, "--", "agent-core", "LICENSE").split(
        b"\0"
    ):
        if not row:
            continue
        header, raw = row.split(b"\t", 1)
        mode, kind, oid = header.decode().split()
        name = raw.decode().removeprefix("agent-core/")
        # Keep test corpora, development scripts and private fixtures out of student installs.
        if name.split("/")[0] not in {
            "termfinale", "adapters", "examples", "docs", "LICENSE", "README.md",
            "install.sh", "install.ps1", "Start.command", "setup_skill.py",
        }:
            continue
        if mode not in ("100644", "100755") or kind != "blob" or name in files:
            raise ValueError(name)
        if any(
            part in (".venv", "__pycache__", "..", ".DS_Store", ".env")
            for part in Path(name).parts
        ):
            raise ValueError(name)
        files[name] = (int(mode, 8), git("cat-file", "blob", oid))
    if (
        not {
            "LICENSE",
            "install.ps1",
            "install.sh",
            "termfinale/SKILL.md",
            "termfinale/scripts/termfinale/study.js",
        }
        <= files.keys()
    ):
        raise ValueError("Incomplete source tree")
    if {"REVISION", "SHA256SUMS"} & files.keys():
        raise ValueError("Reserved metadata name")
    files["REVISION"] = (0o100644, (commit + "\n").encode())
    sums = "".join(
        f"{hashlib.sha256(files[n][1]).hexdigest()}  {n}\n" for n in sorted(files)
    )
    files["SHA256SUMS"] = (0o100644, sums.encode())
    with zipfile.ZipFile(output, "x") as z:
        for name, (mode, data) in sorted(files.items()):
            info = zipfile.ZipInfo("RecallForge/" + name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = mode << 16
            z.writestr(info, data)
    with zipfile.ZipFile(output) as z:
        if z.testzip() or len(z.infolist()) != len(files):
            raise ValueError("Archive integrity failure")
        for name, (mode, data) in files.items():
            entry = z.getinfo("RecallForge/" + name)
            if z.read(entry) != data or entry.external_attr >> 16 != mode:
                raise ValueError(name)
    print(f"{commit}  {len(files)} entries")
    print(f"{hashlib.sha256(output.read_bytes()).hexdigest()}  {output.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.revision, args.output)
