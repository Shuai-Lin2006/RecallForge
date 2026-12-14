# RecallForge 1.0 · 宿主安装与历史验证

每门课安装一份共享核心。Codex 和 Antigravity 使用项目 Skill。DSH NEXT 和 Claude Code 可以通过项目别名使用同一份核心。WorkBuddy 和豆包工作使用轻量入口，按用户指定的课程目录读取原生 Skill 和工作流。入口本身不带 Python 环境，也不保存绝对路径。

## 证据范围

以下列出最近一次实际运行的范围。compat.5 提交 `60e4525` 中，Codex、DSH NEXT、WorkBuddy 和豆包工作完成同一合成课程的原生调用，12 份 JSON 输出与共享核心逐字节一致。1.0 沿用这些入口，未逐个重跑宿主。

“安装”指课程 Skill、别名或桌面入口实际落盘。“发现”和“调用”分别需要宿主自身识别技能和实际加载的证据。“计划通过”需要执行 doctor、ingest、plan 并核对合成资料、索引和计划。仅通过计划不能证明整套教材质量。

| 宿主 | 实现 | 安装 | 发现 | 调用 | 实际产物 |
|---|---|---|---|---|---|
| Codex CLI 0.177.4 | 项目 Skill | 是 | 是 | 是 | compat.5 计划通过，历史版本另验四册 PDF 和 HTML |
| Antigravity CLI 1.5.30 | 项目 Skill | 是 | 是 | 是 | compat.1 计划通过，最近一次 CLI 复验读取工作流后遇到额度不足（429），开发版另有课程生成记录 |
| DSH NEXT 2.0.21-next | 项目别名 | 是 | 是 | 是 | 已登录桌面会话加载技能，compat.5 计划通过 |
| WorkBuddy 5.12.3 | 本地导入 ZIP | 是 | 是 | 是 | 桌面原生任务在 WorkBuddy 工作目录完成 compat.5 计划 |
| 豆包工作 2.37.12 | 本地技能 | 是 | 是 | 是 | 工作任务选择本地电脑，compat.5 计划通过 |
| Claude Code | 项目别名 | 是 | 未验证 | 未验证 | 仅检查别名及共享命令。未在 Claude Code 运行 |

三项新增桌面验证在 macOS 26.2 arm64 完成。DSH、WorkBuddy、豆包的 source.md 索引及高数导数计划逐字节相同。doctor 除修订号外一致。运行证据来自开发过程中的具体快照，未逐一重跑最终压缩包。Windows 11 ARM 的别名安装、升级与六项导出沿用 compat.1 记录。其他系统、客户端版本、云端执行及自动触发率未验证。

## 课程核心

解压主包，进入 RecallForge 目录。下列命令任选一条。已有安装沿用原选项并加 `--upgrade`。

```sh
sh install.sh "$HOME/我的复习"
sh install.sh "$HOME/我的复习" --host dsh
sh install.sh "$HOME/我的复习" --host claude
sh install.sh "$HOME/我的复习" --host all
```

Windows 使用 PowerShell，例如 `.\install.ps1 -TargetDir "D:\课程" -HostMode dsh`。也可选 agents、claude、all。all 只创建项目别名，不会自动导入桌面技能。工具在课程目录的 `.agents/skills/termfinale/scripts/tf`，Windows 用 `scripts\tf.cmd`。

- **Codex** 在课程目录新开本地会话，输入 `$termfinale` 和目标。
- **Antigravity** 在本地工作区选择 `/termfinale`，读取同一份 .agents 项目技能。
- **DSH NEXT** 使用 dsh 或 all 选项。把课程目录添加到桌面工作区，新建会话，明确要求加载 termfinale。验证使用现有账号，未额外配置 headless 提供方。项目别名为 `.dsh/skills/termfinale`。
- **Claude Code** 使用 claude 或 all 选项。在有 Claude Code 的环境打开课程目录后检查 `/termfinale`。项目别名为 `.claude/skills/termfinale`。

## 桌面技能入口

只使用本人安装、可信且已授权的课程目录。先完成上面的默认安装。升级核心不需要重新打包；若入口文件变化则更新桌面入口。

**WorkBuddy** 在“专家·技能·连接器”打开技能，选择添加技能、导入、选择 ZIP 文件。选用随附的 RecallForge-local-skill.zip，等待安全检测后确认安装。也可在主包运行 `python3 adapters/build_skill.py RecallForge-local-skill.zip` 创建相同 ZIP。不要上传整门课程或虚拟环境。新建任务并提供课程绝对路径。macOS 访问下载文件夹可能触发系统授权，建议在自己的 WorkBuddy 工作目录新建课程。此前通过的是原生任务，未要求安装独立 CLI。

**豆包工作** 此前在 macOS 执行以下操作。命令遇到同名目录会停止，请先核对已有版本。

```sh
mkdir -p "$HOME/Doubao/skills"
mkdir "$HOME/Doubao/skills/termfinale" && cp adapters/termfinale/SKILL.md "$HOME/Doubao/skills/termfinale/"
```

在“插件·技能”进入技能管理，检查本地 Termfinale 已启用。选择新工作任务和本地电脑，给出课程绝对路径。普通聊天、云电脑及开放平台远端 MCP 插件不在验证范围内。

## 最小验收

在课程中放入 source.md 和画像 profile.json。可用画像 `{"courses":[{"name":"高数","topics":[{"name":"导数","kind":"计算"}]}]}`。要求宿主加载 termfinale，在指定课程先执行 doctor，再 ingest source.md、plan profile.json，分别保存原始 JSON 至新文件。核对命令退出、资料哈希、原文片段和计划中的课程及考点。遇到权限提示，由用户决定授权范围。仅文件存在、安装成功或宿主说已完成均不足以验收。

参阅 [Codex](https://developers.openai.com/codex/skills/)、[DSH](https://dsh.hicyou.com/en/docs/user-guide/skills-goals)、[WorkBuddy](https://developer.cloud.tencent.com/article/2738234)、[Claude Code](https://code.claude.com/docs/en/skills) 和 [Antigravity](https://antigravity.google/docs/skills/)。豆包工作路径依据本轮客户端实测。
