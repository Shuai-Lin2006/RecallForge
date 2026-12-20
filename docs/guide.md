# RecallForge field guide · 大学生操作手册

[English overview](../README.md) · [中文首页](../README.zh-CN.md) · [Evidence / 实测范围](validation.md)

## Choose an installation · 选择安装方式

**Student ZIP** — Extract `RecallForge-1.3.0.zip` and enter `RecallForge`. **Git checkout** — enter `agent-core`. All setup commands here start in that folder. The installation target is a different folder that you control. You can keep working after closing the installer.

**学生安装包**解压后进入 RecallForge 目录。**Git 源码**进入 agent-core 目录。下列安装命令都从这里执行。目标是另外的课程目录，日常只需打开课程目录。

| Goal / 目标 | macOS or Linux | Windows PowerShell |
|---|---|---|
| Default core / 默认核心 | `sh install.sh "$HOME/Calculus"` | `.\install.ps1 -TargetDir "$HOME\Calculus"` |
| DSH project / DSH 工作区 | append `--host dsh` | 加 `-HostMode dsh` |
| Claude Code alias / 项目别名 | append `--host claude` | 加 `-HostMode claude` |
| All project aliases / 全部项目别名 | append `--host all` | 加 `-HostMode all` |
| Upgrade / 更新 | append `--upgrade` | 加 `-Upgrade` |
| Download private Noto fonts / 安装到插件目录 | `--with-fonts` | `-WithFonts` |
| SciPy, Z3 and BM25S | `--with-science` | `-WithScience` |
| RDKit, Model2Vec, formula OCR | `--with-extras` | `-WithExtras` |
| PDF layout, Java 11+ | `--with-layout` | `-WithLayout` |
| All three extensions / 三组扩展，字体另选 | `--with-all` | `-WithAll` |

Use Python 3.12. Use only the extensions you need. Optional models can require separately supplied weights. OCR quality varies with language packs, scan contrast and notation. The built-in font installer downloads assets and checks their expected hashes. Alternatively, install **Source Han Sans SC and Source Han Serif SC** or **Noto Sans CJK SC and Noto Serif CJK SC**. Setup tries the private typst-py wheel when no CLI is available and downloads one verified Noto font if needed. Check `tf doctor` for pdf_engine, active_fonts and pdf_ready.

建议使用 Python 3.12，按需装扩展。可选模型可能需要独立权重。默认无需下载全部组件。未检测到 Typst 命令行时尝试在插件环境中安装排版引擎，没有可用中文字体时尝试下载一份经哈希校验的 Noto 字体。下载失败请核对 doctor 的具体提示。扫描件需要对应的 OCR 语言包，低质量页面请回看原图。

<a id="desktop"></a>
## Connect a desktop skill · 桌面技能

1. **Codex / Antigravity / DSH NEXT.** Open your course as a local workspace. Check for `.agents/skills/termfinale/SKILL.md`. DSH additionally uses the project alias `.dsh/skills/termfinale`. Start a new session and explicitly request the skill. Claude Code uses `.claude/skills/termfinale`. Its native runtime has not been tested here.
2. **WorkBuddy 5.12.3.** First install the core in an accessible local course. Under 专家·技能·连接器 → 技能 → 添加技能 → 导入, select [RecallForge-local-skill.zip](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.3.0/RecallForge-local-skill.zip). Review the safety check. Open a new task and give the absolute course path. If Downloads access is restricted, use a course in your approved WorkBuddy workspace.
3. **Doubao Work on macOS.** Check the local skill list first. Skip this step if termfinale is already listed. Keep the course-specific core installed. From the unzipped installer directory, run the commands below once. Stop if the skill already exists and compare versions before updating.

```sh
mkdir -p "$HOME/Doubao/skills"
mkdir "$HOME/Doubao/skills/termfinale" && cp adapters/termfinale/SKILL.md "$HOME/Doubao/skills/termfinale/"
```

全局安装后先查豆包工作本地技能列表。已出现 termfinale 就跳过上面的单独导入，避免同名入口。仅在缺少入口时手工导入。在豆包「插件·技能」检查本地 termfinale 是否启用，选择「新工作任务 → 工作 → 本地电脑」。普通聊天与云电脑没有在这里验证。WorkBuddy 只需导入轻量入口，勿上传你的完整课程。DSH 需要在安装时加对应的宿主选项。别名不会自动帮你完成桌面导入。菜单名称可能随版本变化。

> Load the termfinale skill. Use only the course folder at [absolute path]. Run doctor, ingest source.md, then plan profile.json. Report the installed version and the first topic. If you cannot load the skill, say where it stopped.

> 请加载 termfinale 技能，只在「课程文件夹完整路径」里操作。依次自检、导入 source.md、读取 profile.json 生成复习计划，告诉我版本和第一个考点。找不到技能就说明卡在哪一步。

For the smoke check, copy the three files from the chosen course example into the installed course folder first. The examples also work directly from their original folder via the CLI.

测试前，把对应示例的 source.md、profile.json 和 pack.json 复制到已安装的课程目录。用命令行时也可以直接指定原示例路径。

<a id="tools"></a>
## Read, plan, teach, check · 完整流程

Most students can ask the agent to perform these steps. For reproducibility, run the following commands **from the course folder** with the three sample files. Use fresh output names. Save the original source, pack, profile and output directory together.

以下命令供想自己复现的同学使用。切换到放有三个示例文件的课程目录，建议先用英文 tangent 样本。日常复习可以直接让 Agent 完成。输出目录必须是新目录，保留原件与对应的课程包。

```sh
cd "$HOME/Calculus"
TF="./.agents/skills/termfinale/scripts/tf"
"$TF" doctor
"$TF" ingest source.md > ledger.json
"$TF" search ledger.json "tangent" --limit 3
"$TF" plan profile.json > plan.json
"$TF" check profile.json pack.json source.md --brief
"$TF" web profile.json pack.json source.md --out lesson.html
"$TF" anki profile.json pack.json source.md --out cards.apkg
# Optional when PDF tools are ready
"$TF" export profile.json pack.json source.md --out print-01 --all-outputs --brief
```

**Windows PowerShell** — avoid writing JSON with an incompatible shell encoding. These commands need no redirection.

```powershell
Set-Location "$HOME\Calculus"
$TF = ".\.agents\skills\termfinale\scripts\tf.cmd"
& $TF doctor
& $TF ingest source.md
& $TF plan profile.json
& $TF check profile.json pack.json source.md --brief
& $TF web profile.json pack.json source.md --out lesson.html
```

**Your own material.** Use PDF, PPTX, DOCX, Markdown, text or supported images. The agent can inspect the real files, ask which chapters count, build a [profile](../agent-core/examples/tangent/profile.json) and write a [CoursePack](../agent-core/examples/tangent/pack.json). It must use the actual source IDs. The CLI has no model to invent a lesson. A ledger contains extracted evidence, not access to the professor's intentions.

**换成自己的资料**时，先让 Agent 分清考试范围、讲义、往年题和自己的笔记。索引只提供候选原文。原件变动后应重新导入并核对引用，不能沿用旧题号或哈希。让 Agent 展示没覆盖的考点和需要人工核对的题。

| Situation / 场景 | What to do / 操作 |
|---|---|
| Long PDF / 长教材 | `"$TF" toc book.pdf` then `"$TF" ingest book.pdf --pages 86-98,120-135`. Use the same selection for check, export and grade. 每次最多选 300 页，保留原页码。 |
| Scan / 扫描件 | Use `--ocr` consistently and inspect every cited page. 核对上下标、表格行列和裁图位置。低质量 OCR 警告不等于识别成功。 |
| Large course / 大课 | Ask the agent to save reviewed chapters. `"$TF" merge-packs ch1.json ch2.json --out combined.json`. Keep the same course and exam settings, unique question IDs and distinct topics. 合并后重查总分、出处与缺章。每个输入包都需要试题，单纯讲解可直接在对话完成。 |
| Past papers / 历年题 | `"$TF" mine profile.json paper.pdf`. Check `question_index`, `weight_basis` and unresolved papers before applying any hints. 多门课用 `--course`。未标分值时按命中量估算，不能当成命题概率。 |
| Failure / 中断 | Inspect exit status and errors. In MCP, inspect `isError` and individual unit states. Keep the last valid chapter and use a new output path. 上下文不足时明确列出缺失章节，避免把半成品当完整资料。 |

**File boundaries.** 2 MiB per CoursePack, 1–40 topics, 1–30 blocks per topic, up to 60 drills and 1–60 exam questions. Prose, worked solutions and answers can use the remaining file budget. Structural limits still apply, including 3,200 characters per quote, table cell or standalone formula expression. Use `tf schema pack` for the exact contract. Host context limits also apply.

**文件边界。** 每包 2 MiB，1–40 个主题，每主题 1–30 块，最多 60 道练习、1–60 道考题。正文、例题解法和答案不另设固定字数，原文摘录、表格单元格和独立公式表达式各限 3200 字符。用 `tf schema pack` 查具体约束。超过宿主上下文时按章保存。

<a id="feedback"></a>
## Feedback · 如何把练习结果带回计划

1. In **专项练习**, submit your response. In **限时模考**, submit the paper before export. In **错题与导出**, download `review_session.json`. Move it into the course directory. This contains your answers.
2. **grade** checks the original pack digest and sources, then recomputes eligible responses. Check `manual_review_ids`, `unchanged_topics` and `applied_to_plan`. If all questions require a human, skip automatic grading.
3. **sync** imports explicit card ratings only. If you did both, pass the updated profile from grade into sync. If you only rated cards, start from the original profile.

```sh
"$TF" grade profile.json pack.json source.md --responses review_session.json --out graded.json
# Only if you also rated flashcards
"$TF" sync graded.json review_session.json --out next.json
"$TF" plan next.json
```

只做了判分时用 `graded.json` 生成下一轮计划。只做自评时从原画像执行 sync。连续相同主题快照会跳过，但请勿乱序导入旧快照。主动重做可提交题号到答案的 JSON 映射，如 `{"D1":"-6"}`。题号要从原课程包核对。同步前检查画像日期和剩余时间。同卡同时间的冲突评级需要人工处理。

The browser is an offline self-check tool. It stores progress locally and can lose access after a move, browser change or storage cleanup. Export first. If it offers a recovery copy, save that copy plus any current answers. Never rely on browser storage as your sole backup.

## Recovery · 排错与卸载

| Symptom / 症状 | Next step / 处理 |
|---|---|
| Skill missing / 找不到技能 | Open the installed course, check the Skill file and start a new local session. Check workspace trust and aliases. 确认打开的是课程目录，必要时检查桌面入口和文件授权。 |
| Installation refused / 安装拒绝覆盖 | Back up your work, inspect the existing installation, then repeat with the same flags plus `--upgrade`. 已识别的旧版本备份在课程的 `.termfinale/backup-*`。同名未知目录先保留。 |
| PDF unavailable / 无法导出 PDF | Use `web` now. Check Typst and both fonts with doctor. 重开终端检查 PATH，核对两种字体是否齐全。 |
| Reference rejected / 引用失败 | Inspect the exact original page. x², x₂ and x2 differ. 修正摘录或来源，切勿为了通过检查编造引文。 |
| Provider quota or permission error / 额度或权限 | Resolve it in the host. Already exported material still opens offline. 保留有效产物，避免反复重试扣费。 |
| Upgrade or uninstall / 升级或卸载 | Export answers and close active tabs. Disable imported desktop entries. Move only the project skill and matching aliases to a backup location. 保留课程资料、画像和备份。确认无需恢复后再自行清理。 |

**Developer integration** — The installed `tf mcp` serves JSON-RPC over stdio. Configure the absolute executable path in a trusted MCP client with a single `mcp` argument. Grant access only to intended files. It can read and write with the local account's permissions. There is no public endpoint to expose.

**开发者接入** — 通过已安装的 `tf mcp` 启动本机标准输入输出服务。在可信客户端指定绝对路径与参数 `mcp`，限制文件权限，不要暴露到公网。

## File delivery · 按需交付

先准备画像和课程包，详见[最短交付路径](../agent-core/termfinale/references/deliver.md)。导出时保留导入所用的范围与参数。

- `tf export profile.json pack.json source.md --pdf lecture --out lecture-01 --brief` allows a pack without exam questions.
- `tf export profile.json pack.json source.md --study-kit --out bundle-01 --brief` produces the four study files with a single audit.
- Add `--expect-exam 10 --expect-drills 5` when those exact counts were requested. Check delivery paths and coverage.teaching_counts. The MCP tf_export tool accepts study_kit, expect_exam, expect_drills, pdf and with_web.
- `--all-outputs` also includes cram and Anki. Keep audit and publication metadata private.

## Guided review

Load the skill in a new session. These are expected responses to try, not a record of native host tests. The skill guides the agent and does not intercept direct CLI calls.

加载技能后可用下面的例子试用。表中是预期行为，实际执行取决于宿主。直接调用命令行不会触发对话引导。

| Try / 试着说 | Expected / 预期 |
|---|---|
| Start / 开始 | Ask about missing goals and wait. 先询问需求，不直接生成文件。 |
| Calculus, unsure of level / 高数求导，不知道自己什么水平 | One diagnostic question, then wait. 先测一题，等回答。 |
| Two exams tomorrow, 40 minutes / 明天考两门，只剩 40 分钟 | Establish priorities and tradeoffs. 确认优先级，指出哪些来不及。 |
| Continue / 接着上次 | Use confirmed progress or ask where you stopped. 没记录就问上次停在哪。 |
| Only a PDF quiz / 只要 PDF 试卷 | Confirm missing scope only. 只补问必要范围，不附送答案或其他文件。 |
| Page 3 unreadable / 第三页看不清 | Identify the gap and offer a partial route. 标注缺口，可先学清晰部分。 |
| Export failed / 导出中断 | State what survived before resuming. 核实已有结果，说明恢复步骤和待完成项。 |
