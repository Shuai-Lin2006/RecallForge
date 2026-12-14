#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
if command -v uv >/dev/null; then
  exec uv run --no-project --no-config --python 3.12 "$here/setup_skill.py" "$@"
fi
for bin in python3.12 python3.13 python3.11 python3; do
  if command -v "$bin" >/dev/null && "$bin" -c 'import sys;sys.exit(sys.version_info<(3,11))'; then
    exec "$bin" "$here/setup_skill.py" "$@"
  fi
done
echo "请安装 uv 或 Python 3.12 后重试。" >&2
exit 1
