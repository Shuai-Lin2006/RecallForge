"""Publish complete files without clobbering another writer or following links."""

import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def new_file(path: Path):
    if os.path.lexists(path):
        raise FileExistsError(f"已有输出，请换用新路径 {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, suffix=path.suffix)
    os.close(fd)
    temp = Path(name)
    try:
        yield temp
        with temp.open("rb+") as handle:
            os.fsync(handle.fileno())
        if os.name == "nt":
            temp.rename(path)  # Windows refuses existing destinations.
        else:
            os.link(
                temp, path
            )  # Atomic create-if-absent, fail closed on unsupported volumes.
    finally:
        temp.unlink(missing_ok=True)
