#!/bin/sh
set -eu
cd "$(dirname "$0")"
PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
export PATH
printf '准备在安装包旁创建或更新「我的复习」课程文件夹。首次安装可能需要联网下载依赖。\n'
sh ./install.sh "$(dirname "$PWD")/我的复习" --host all --upgrade --no-doctor
printf '把课程资料放进「我的复习」，在客户端打开该文件夹，输入 /termfinale 或 $termfinale 和你的要求。\n'
