#!/bin/sh
# One-line SHA-256 verified global installer for RecallForge (macOS / Linux)
# Usage: curl -fsSL https://raw.githubusercontent.com/Shuai-Lin2006/RecallForge/main/install-global.sh | sh
set -eu
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH:/Library/Frameworks/Python.framework/Versions/3.12/bin:/Library/Frameworks/Python.framework/Versions/3.13/bin:/Library/Frameworks/Python.framework/Versions/3.14/bin:/Library/Frameworks/Python.framework/Versions/3.11/bin:$HOME/.pyenv/shims:$HOME/miniconda3/bin:$HOME/anaconda3/bin:/opt/anaconda3/bin:/opt/miniconda3/bin"

REPO="Shuai-Lin2006/RecallForge"
BASE_URL="https://github.com/${REPO}/releases/latest/download"
TMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/recallforge-install.XXXXXX")
cleanup() { rm -rf "$TMP_DIR"; }
trap cleanup EXIT INT TERM

download() {
  url="$1"
  out="$2"
  max_time="$3"
  attempt=1
  while [ "$attempt" -le 3 ]; do
    if curl -fsSL --connect-timeout 8 --max-time "$max_time" "$url" -o "$out" </dev/null; then
      return 0
    fi
    if [ "$attempt" -lt 3 ]; then
      echo "下载遇到临时网络波动，第 ${attempt} 次重试..." >&2
      sleep "$attempt"
    fi
    attempt=$((attempt + 1))
  done
  return 1
}

echo "正在获取 RecallForge 最新正式版校验清单..." >&2
download "${BASE_URL}/SHA256SUMS.txt" "${TMP_DIR}/SHA256SUMS.txt" 20

ZIP_LINE=$(tr -d '\r' < "${TMP_DIR}/SHA256SUMS.txt" | grep -E '^[0-9a-f]{64}[[:space:]]+RecallForge-[0-9]+\.[0-9]+\.[0-9]+\.zip$' | head -n 1 || true)
if [ -z "$ZIP_LINE" ]; then
  echo "无法从 SHA256SUMS.txt 解析发布包文件名，请访问 https://github.com/${REPO}/releases 手动下载。" >&2
  exit 1
fi
EXPECTED_SHA=$(printf '%s\n' "$ZIP_LINE" | awk '{print $1}')
ZIP_NAME=$(printf '%s\n' "$ZIP_LINE" | awk '{print $2}')

sha256() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  elif command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    echo "缺少 shasum / sha256sum，无法校验安装包完整性。" >&2
    return 1
  fi
}

# Only cache public release bytes. A match requires the current remote hash,
# and extraction always reads a private copy that has passed verification.
ARCHIVE="$TMP_DIR/$ZIP_NAME"
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/RecallForge"
CACHED="$CACHE_DIR/installer.zip"
if [ -f "$CACHED" ] && [ ! -L "$CACHED" ] && cp "$CACHED" "$ARCHIVE" 2>/dev/null &&
   [ "$(sha256 "$ARCHIVE")" = "$EXPECTED_SHA" ]; then
  echo "已校验缓存中的 ${ZIP_NAME}，跳过重复下载。" >&2
else
  echo "正在下载 $ZIP_NAME..." >&2
  VERSION=${ZIP_NAME#RecallForge-}
  VERSION=${VERSION%.zip}
  download "https://github.com/${REPO}/releases/download/v${VERSION}/${ZIP_NAME}" "$ARCHIVE" 45
  ACTUAL_SHA=$(sha256 "$ARCHIVE")
  if [ "$ACTUAL_SHA" != "$EXPECTED_SHA" ]; then
    echo "SHA-256 校验失败：期望 ${EXPECTED_SHA}，实际 ${ACTUAL_SHA}。" >&2
    exit 1
  fi
  # Cache failures must never prevent installation on restricted hosts.
  if mkdir -p "$CACHE_DIR" 2>/dev/null && [ ! -L "$CACHE_DIR" ] &&
     cache_tmp=$(mktemp "$CACHE_DIR/installer.XXXXXX" 2>/dev/null); then
    if ! (cp "$ARCHIVE" "$cache_tmp" && mv -f "$cache_tmp" "$CACHED") 2>/dev/null; then
      rm -f "$cache_tmp" || true
    fi
  fi
fi

echo "校验通过，正在解压并安装全局技能..." >&2
if command -v unzip >/dev/null 2>&1; then
  unzip -q "${TMP_DIR}/${ZIP_NAME}" -d "${TMP_DIR}/src"
elif command -v python3 >/dev/null 2>&1; then
  python3 -I -m zipfile -e "${TMP_DIR}/${ZIP_NAME}" "${TMP_DIR}/src"
else
  uv run --no-project --python 3.12 python -I -m zipfile -e "${TMP_DIR}/${ZIP_NAME}" "${TMP_DIR}/src"
fi
sh "${TMP_DIR}/src/RecallForge/install.sh" --global --upgrade "$@" </dev/null
