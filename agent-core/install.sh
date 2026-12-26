#!/bin/sh
set -eu
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH:/Library/Frameworks/Python.framework/Versions/3.12/bin:/Library/Frameworks/Python.framework/Versions/3.13/bin:/Library/Frameworks/Python.framework/Versions/3.14/bin:/Library/Frameworks/Python.framework/Versions/3.11/bin:$HOME/.pyenv/shims:$HOME/miniconda3/bin:$HOME/anaconda3/bin:/opt/anaconda3/bin:/opt/miniconda3/bin"
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
for bin in python3.12 python3.13 python3.14 python3.11 python3; do
  if command -v "$bin" >/dev/null 2>&1 && "$bin" -c 'import sys;sys.exit(not (3,11)<=sys.version_info[:2]<=(3,14))' </dev/null 2>/dev/null; then
    exec "$bin" -I -X utf8 "$here/setup_skill.py" "$@"
  fi
done
if command -v uv >/dev/null 2>&1; then
  exec uv run --no-project --python 3.12 python -I -X utf8 "$here/setup_skill.py" "$@"
fi
echo "请安装 uv 或 Python 3.12 后重试。" >&2
exit 1
