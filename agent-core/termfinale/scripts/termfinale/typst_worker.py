"""Isolated fallback for machines without a Typst CLI. Called only by publish.py."""

from pathlib import Path
import sys

import typst


def main():
    action, *args = sys.argv[1:]
    paths = [args[i + 1] for i, arg in enumerate(args) if arg == "--font-path"]
    if action == "fonts":
        print(*typst.Fonts(font_paths=paths).families(), sep="\n")
    elif action == "--version":
        print("typst-py", typst.__version__)
    elif action == "compile":
        try:
            _, warnings = typst.compile_with_warnings(
                args[-2], output=args[-1], root=str(Path.cwd()), font_paths=paths
            )
            for warning in warnings:
                print("warning:", warning.diagnostic, file=sys.stderr)
        except typst.TypstError as exc:
            print(exc.diagnostic, file=sys.stderr)
            return 1
    else:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
