#!/bin/sh
# One-line SHA-256 verified global installer for RecallForge (macOS / Linux)
# Usage: curl -fsSL https://raw.githubusercontent.com/Shuai-Lin2006/RecallForge/main/install-global.sh | sh
set -eu
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

REPO="Shuai-Lin2006/RecallForge"
BASE_URL="https://github.com/${REPO}/releases/latest/download"
TMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/recallforge-install.XXXXXX")
cleanup() { rm -rf "$TMP_DIR"; }
trap cleanup EXIT INT TERM

echo "正在获取 RecallForge 最新正式版校验清单..." >&2
curl -fsSL --connect-timeout 8 --max-time 20 --retry 1 --retry-delay 1 "${BASE_URL}/SHA256SUMS.txt" -o "${TMP_DIR}/SHA256SUMS.txt"

ZIP_LINE=$(tr -d '\r' < "${TMP_DIR}/SHA256SUMS.txt" | grep -E '^[0-9a-f]{64}[[:space:]]+RecallForge-[0-9]+\.[0-9]+\.[0-9]+\.zip$' | head -n 1 || true)
if [ -z "$ZIP_LINE" ]; then
  echo "无法从 SHA256SUMS.txt 解析发布包文件名，请访问 https://github.com/${REPO}/releases 手动下载。" >&2
  exit 1
fi
EXPECTED_SHA=$(printf '%s\n' "$ZIP_LINE" | awk '{print $1}')
ZIP_NAME=$(printf '%s\n' "$ZIP_LINE" | awk '{print $2}')

echo "正在下载 ${ZIP_NAME}..." >&2
VERSION=${ZIP_NAME#RecallForge-}
VERSION=${VERSION%.zip}
curl -fsSL --connect-timeout 8 --max-time 45 --retry 1 --retry-delay 1 "https://github.com/${REPO}/releases/download/v${VERSION}/${ZIP_NAME}" -o "${TMP_DIR}/${ZIP_NAME}"

if command -v shasum >/dev/null 2>&1; then
  ACTUAL_SHA=$(shasum -a 256 "${TMP_DIR}/${ZIP_NAME}" | awk '{print $1}')
elif command -v sha256sum >/dev/null 2>&1; then
  ACTUAL_SHA=$(sha256sum "${TMP_DIR}/${ZIP_NAME}" | awk '{print $1}')
else
  echo "缺少 shasum / sha256sum，无法校验安装包完整性。" >&2
  exit 1
fi

if [ "$ACTUAL_SHA" != "$EXPECTED_SHA" ]; then
  echo "SHA-256 校验失败：期望 ${EXPECTED_SHA}，实际 ${ACTUAL_SHA}。" >&2
  exit 1
fi

echo "校验通过，正在解压并安装全局技能..." >&2
if command -v unzip >/dev/null 2>&1; then
  unzip -q "${TMP_DIR}/${ZIP_NAME}" -d "${TMP_DIR}/src"
elif command -v python3 >/dev/null 2>&1; then
  python3 -I -m zipfile -e "${TMP_DIR}/${ZIP_NAME}" "${TMP_DIR}/src"
else
  uv run --no-project --python 3.12 python -I -m zipfile -e "${TMP_DIR}/${ZIP_NAME}" "${TMP_DIR}/src"
fi
sh "${TMP_DIR}/src/RecallForge/install.sh" --global --upgrade "$@"
