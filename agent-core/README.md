# RecallForge · 1.3.1

[从资料开始](docs/learning-flow.md) · 首次使用只需选择 termfinale。先在新课程目录试装即可。

[English](https://github.com/Shuai-Lin2006/RecallForge#install) · [中文使用说明](https://github.com/Shuai-Lin2006/RecallForge/blob/v1.3.1/README.zh-CN.md) · [Complete guide / 完整手册](https://github.com/Shuai-Lin2006/RecallForge/blob/v1.3.1/docs/guide.md)

## 全局安装或更新 · Global install or upgrade

在此目录中，macOS / Linux 运行 `sh install.sh --global --upgrade`，Windows 运行 `.\install.ps1 -Global -Upgrade`。查看返回的 core_ready 与 pdf_ready，再用 `$termfinale 开始复习`。

## 单课程安装 · Course-local setup

Extract the installer, open this directory in a terminal, and choose one command. Use uv or Python 3.12. First installation downloads dependencies. Replace Calculus with a course folder you control.

解压后在本目录打开终端，任选与你系统对应的命令。请准备 uv 或 Python 3.12。首次安装需要联网下载依赖，可将 Calculus 换成你的课程目录。

```sh
sh install.sh "$HOME/Calculus"
```

```powershell
.\install.ps1 -TargetDir "$HOME\Calculus"
```

Open the course folder in your local agent. The stable skill name is `termfinale`. Copy your lecture files into the course folder and ask for one exercise. For desktop bridges, see [host setup](docs/compatibility.md).

将讲义放进课程文件夹，用 Agent 打开该文件夹。输入「$termfinale 开始复习」即可让它先提问了解你的课程、基础和想要的效果提示词，再一步步出讲义和试卷。DSH、豆包与 WorkBuddy 等见[安装说明](docs/compatibility.md)。

## Try a sample · 试用样本

From this directory on macOS or Linux, after installation, run the commands below. Swap tangent for daoshu to try the Chinese lesson. Windows uses `.agents\skills\termfinale\scripts\tf.cmd`.

```sh
TF="$HOME/Calculus/.agents/skills/termfinale/scripts/tf"
E=examples/tangent
"$TF" doctor
"$TF" web "$E/profile.json" "$E/pack.json" "$E/source.md" --out trial.html
```

Open trial.html. HTML and Anki include answers. Your host may send course content to its provider. Back up work before upgrades. Do not execute untrusted code.

打开 trial.html 即可。网页与牌组含答案，宿主可能把资料传给服务商。升级前备份，不执行陌生代码。安装时尝试自动补齐 Typst 和中文字体，导出前检查 pdf_ready。

[Algorithms](docs/algorithms.md) · [Schema](docs/pack.schema.json) · [Workflow](termfinale/references/workflow.md) · [Notices](docs/licenses.md)
