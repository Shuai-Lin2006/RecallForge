"""Package the local project pointer for desktop skill import, without user data."""

import argparse
import hashlib
from pathlib import Path
from zipfile import ZipFile, ZipInfo


def build(output: Path) -> None:
    name = "termfinale/SKILL.md"
    content = (Path(__file__).parent / name).read_bytes()
    with ZipFile(output, "x") as archive:
        archive.writestr(ZipInfo(name), content)
    print(hashlib.sha256(output.read_bytes()).hexdigest(), output.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
