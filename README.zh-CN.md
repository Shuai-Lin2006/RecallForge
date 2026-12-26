<p align="center"><img src="docs/assets/recallforge.svg" alt="RecallForge 课程复习工具" width="100%"></p>
<h3 align="center">用自己的 AI Agent 读课件、查出处、练错题，明天接着复习。</h3>
<p align="center">
<a href="README.md">English</a> · <a href="https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-1.4.1.zip"><b>下载安装包</b></a> · <a href="https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-examples.zip"><b>免安装体验</b></a> · <a href="https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-prompt-handbook.pdf">用户手册与提示词 PDF</a> · <a href="#install">安装教程</a> · <a href="docs/validation.md">真实验证记录</a>
</p>
<p align="center">Codex · Antigravity · DSH NEXT · WorkBuddy · 豆包工作　｜　AGPL v3</p>

**RecallForge** 是装在课程文件夹里的开源复习技能，源自 TermFinale。为兼容已有安装，技能名仍是 `termfinale`，命令仍是 `tf`。

图示按知识点选用。可直接说「按课件讲斜面受力，从图上标出方向，再列方程」或「按原图带我认结构，做一份遮住图注就能自测的讲义」。离线网页点击插图可放大。缺乏可信原图时请补充脱敏资料。核对专业结论时以教材和授课要求为准。

## 1.4 工科图文讲义

本地安装后，直接发课件或实验数据。讲义支持模电接线、数电逻辑门与时序、梁的剪力和弯矩、实验曲线及线性拟合。程序会检查缺图并核对部分计算。复杂电路请提供原图，示意图不代替仿真。[下载讲义示例](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-examples.zip)。

## 开始使用

安装后只选 `termfinale`，直接发资料或选择已有的课程目录。也可以暂时不提供资料。按序号选一项或多项，例如 02+05 会围绕老师重点整合教材和课件。保存到本机知识库后，下次可以按课程继续。

视频、图文链接为实验功能，平台可能限制读取。可改用字幕、原图或自己的视频。本地语音转写需额外配置。见[试用和取材说明](agent-core/docs/learning-flow.md)。豆包工作若已显示本机 termfinale，无需再次导入轻量入口。

## 一句话安装或更新

把这句话发给能读写本机文件、执行命令的 Agent。

> 帮我安装或更新 https://github.com/Shuai-Lin2006/RecallForge 这个复习插件

给安装 Agent：只运行对应平台的一条官方命令。不要克隆整个仓库、只复制 SKILL.md 或安装全部可选扩展。核对返回的 version、core_ready、pdf_ready 和 skipped_aliases。随后按 skill_path 打开 SKILL.md：若用户尚未说明具体学习任务，直接在回复末尾按 Markdown 列表格式原样展示其中「欢迎语」的 01–08 功能菜单（保留标题、空行、每项 `- ` 独立成行与底部提示，禁止合并成一段）让用户直接选编号开始；已经说清的需求直接接着做。

- macOS / Linux · `script="$(curl -fsSL --connect-timeout 8 --max-time 30 --retry 2 --retry-delay 1 https://raw.githubusercontent.com/Shuai-Lin2006/RecallForge/main/install-global.sh)" && sh -c "$script"`
- Windows PowerShell · `irm https://raw.githubusercontent.com/Shuai-Lin2006/RecallForge/main/install-global.ps1 -TimeoutSec 30 | iex`

安装完成后，上传课件说「`/termfinale` 开始复习」（Codex 用 `$termfinale`）。想直接生成就说「按默认做全套」，也可以只要一份 PDF 讲义。

![35 秒离线实操，读讲义、尝试两个答案、交卷并打开导出页](docs/assets/walkthrough.gif)

*35 秒实操节选 · 同一道题，为什么 9 不对，−6 却对了？动图取自英文样例，模考空卷提交以演示操作。* [查看静态截图](#gallery)

## 直接问 AI 也能讲题，为什么还要装它？

问一道题，直接对话很方便。复习一门课时，你还得知道哪页讲过、上次错在哪、明天该练什么。RecallForge 把这些线索留在课程目录里。

| 你想做的事 | 用完之后能留下什么 |
|---|---|
| 回到原文核实说法 | 本地资料索引和讲义里的来源标记，方便对照原文 |
| 检查一道计算题 | 支持的题型可用本机工具独立复算，证明题仍由人评阅 |
| 换一天继续复习 | 离线网页、分开的试卷和答案、Anki 卡组。导出并导入作答记录后，可据此调整计划 |

无需新开 RecallForge 账号，无需另买模型 API。Agent 自身的费用、额度和隐私政策仍然适用。课程目录中的技能描述可能触发宿主自动调用，建议每门课使用独立文件夹。

## 一分钟体验

1. 下载[中英文示例包](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-examples.zip)，完整解压。
2. 打开 `daoshu/study_app.html`。试用时无需安装 Python、登录或联网。
3. 点「专项练习」，第一题输入 `-6`，再点「核对答案」。如果你填的是 9，回到「课程讲义」，找出你混淆的两个量。
4. 点「限时模考」开始短测。交卷后才能查看模考解析。到「错题与导出」下载学习记录。
5. 想看英文课例，可以打开 `tangent` 目录。网页按钮、印刷栏目和部分诊断信息仍为中文。

<a id="gallery"></a>

### 从讲义到下一次复习

| **01 · 读讲义，核对出处**<br>![读讲义，核对出处](docs/assets/daoshu.png) |**02 · 做练习，查看推导**<br>![做练习，查看推导](docs/assets/drill.png) |
|---|---|
| **03 · 计时作答，交卷核对**<br>![计时作答，交卷核对](docs/assets/exam.png) |**04 · 导出记录，留待复习**<br>![导出记录，留待复习](docs/assets/session.png) |

[查看中文课例原文](agent-core/examples/daoshu/source.md) · [课程包](agent-core/examples/daoshu/pack.json)

## 换一门课，试试这五题

从 [12 组历史课程测试](agent-core/eval/REPORT.md)的试卷中选取并改写。先想好答案，再展开核对。下方提示为本页补写，开放题需人工评阅。

<details>
<summary>C 语言 · 0x5A 保留低四位，再把第 5 位设为 1（从 0 数），结果是多少？</summary>

0x0A | 0x20 = 0x2A = 42。

</details>

<details>
<summary>经济学 · 商品自身降价和消费者收入增加，哪个会移动需求曲线？</summary>

其他条件不变，自身降价沿曲线移动。对正常品，收入增加使需求曲线右移。

</details>

<details>
<summary>历史 · 为什么海地革命要从废奴和建国两个角度理解？</summary>

分别找一条改变奴隶法律身份和一条改变统治权归属的史料，说明两者如何相互影响。

</details>

<details>
<summary>数据结构 · 中序遍历有序，查找为什么仍可能很慢？</summary>

二叉搜索树按左、根、右访问得到有序序列。递增插入且不平衡时，树可退化成链，最坏查找为 O(n)。

</details>

<details>
<summary>物理 · 1609 m 换成 km，单位如何消去？</summary>

1609 m × (1 km / 1000 m) = 1.609 km。

</details>

**这些题怎么验？** C 语言和物理样例有独立复算，另外三门保留人工评阅。以上是历史试题节选，下载包仍为中英文微积分样例。 [DSH 与反重力分别验证了什么？](docs/validation.md#field-notes)

<a id="install"></a>
## 安装到本机（最推荐：一句话全局安装，所有课程直接引用）

**v1.4.1** · [临考、续学与异常处理示例](docs/guide.md#guided-review) · 装一次到本机全局技能（`~/.agents/skills/termfinale`，并自动链接 Codex / Claude Code / Cursor / DSH / Antigravity），以后在**任何课程文件夹**打开 Agent 直接引用 `$termfinale` / `/termfinale` 即可，不用手动解压、不用切文件夹、不用记 `--host` 参数。资料和目标明确时直接执行。拿不准时，技能会结合课件给出不同讲法，帮你把需要的效果说清楚。

首次安装需 uv 或 Python 3.12 和网络。脚本校验正式版 ZIP 和技能文件，按需安装私有 Typst 与中文字体，复用匹配的本地环境。若当前课程目录有旧安装，先备份后迁移。看到 skipped_aliases 请确认宿主实际加载的路径。没有命令权限的宿主可以先安装核心，再按下方说明导入入口。

### 备选：手动下载安装包（或单课程独立隔离安装）

**先选一条路**

| 你的情况 | 从这里开始 | 需要什么 |
|---|---|---|
| 只想先看看 | 下载[示例包](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-examples.zip)，解压后打开 `daoshu/study_app.html` | 不需要安装 |
| 手动全局安装 | 下载并解压[安装包](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-1.4.1.zip)，运行 `sh install.sh --global`（Windows 用 `.\install.ps1 -Global`） | uv 或 Python 3.12 |
| 单课程独立隔离安装 | 下载并解压[安装包](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-1.4.1.zip)，按下方方式 A / 方式 B 安装到独立课程文件夹 | uv 或 Python 3.12 |

不需要另开 RecallForge 账号或 API key；Agent 的权限、费用和额度仍然适用。

**三个目录，别搞反**

| 目录 | 它是什么 | 要在 Agent 里打开吗？ |
|---|---|---|
| `RecallForge/`（解压后的安装包；ZIP 名是 `RecallForge-1.4.1.zip`） | 安装器和示例所在处；只在这里运行安装命令 | 不需要 |
| `~/高数复习/`（课程文件夹） | 技能、你的课件、画像和导出的讲义/试卷都放在这里 | **打开这个** |
| Agent 的工作区 | 宿主用来读写的本地文件夹；通常直接选择课程文件夹 | 选择/添加 `~/高数复习/`，不是安装包目录 |

```text
RecallForge/              ← 在这里运行安装命令
        │  安装
        ▼
~/高数复习/               ← 在 Agent 里打开这个
├─ .agents/skills/termfinale/   ← 安装好的技能
├─ 我的讲义.pdf / 复习范围.txt
└─ lecture.pdf / study_app.html ← 之后生成的文件
```

**Agent 工作区 = 在宿主里打开/添加 `~/高数复习/`，不是 `RecallForge/`。**

`~/高数复习/` 是示例路径，可以换成任何你方便找到的空文件夹。macOS 双击 `Start.command` 时，它会在安装包旁边创建「我的复习」。Git 源码用户先进入 `agent-core/` 再安装；第一次使用不必走这条路。

### 第一步　准备电脑和文件

- 使用能在本机读取文件、执行命令的桌面 Agent。只有普通聊天窗口时，可先体验已生成的资料。
- 准备 [uv](https://docs.astral.sh/uv/getting-started/installation/) 或 Python 3.12，首次安装通常需要联网下载依赖。只做网页和 Anki 可暂时跳过 Typst。
- 在[正式发布页](https://github.com/Shuai-Lin2006/RecallForge/releases/tag/v1.4.1)下载 **RecallForge-1.4.1.zip** 并完整解压。GitHub 自动生成的 Source code 是开发源码，进入其中的 `agent-core` 也能安装。
- 如果使用方式 B，在解压后的 **RecallForge** 目录打开终端；方式 A 不需要终端。课程文件夹另外建，以下用「高数复习」举例。不要把整个用户主目录作为安装目标，用独立子文件夹即可。DSH 和 Claude 用户先看第三步的宿主选项。

### 第二步　任选一种安装方式

**方式 A：让 Agent 帮你安装（不熟悉终端时推荐）**

把**解压后的安装包目录**交给支持本机执行的 Agent；如果它需要路径，就给它完整路径。把下面的方括号替换成你希望创建课程文件夹的位置，然后发送：

> 请读取这个安装包里的 README 和安装脚本，把 RecallForge 安装到新的课程文件夹 `[课程文件夹完整路径，例如 ~/高数复习]`。不要覆盖已有文件，不修改全局 Agent 配置。安装后运行 doctor，告诉我版本、pdf_ready，以及下一步该在 Agent 里打开哪个文件夹；如果 PDF 环境不完整，先用网页。如果我使用 DSH 或 Claude Code，请在安装命令里加上对应的宿主选项。

Agent 读取安装包或安装依赖时可能请求权限，按需确认即可；不要给整个主目录或全局配置权限。方式 A 执行时，Agent 访问的是安装包目录；**安装完成后，打开的是课程文件夹**，不要继续在安装包目录里学习。DSH 用 `--host dsh`，Claude Code 用 `--host claude`；把这一句写进上面的要求即可。Windows 上把“安装脚本”理解为 `install.ps1`。

**方式 B：自己运行终端**

**macOS** 可双击 `Start.command`，它会在安装包旁创建「我的复习」。系统限制下载的启动器时，核对脚本后可使用下面的终端命令，保留系统安全设置。

**macOS / Linux 终端**（Linux 实机覆盖有限）

```sh
sh install.sh "$HOME/高数复习"
"$HOME/高数复习/.agents/skills/termfinale/scripts/tf" doctor
```

**Windows PowerShell**

```powershell
.\install.ps1 -TargetDir "$HOME\高数复习"
& "$HOME\高数复习\.agents\skills\termfinale\scripts\tf.cmd" doctor
```

如果 PowerShell 限制脚本运行，已有 Python 3.12 时可用 `python setup_skill.py "$HOME\高数复习"`。自检应显示版本 `1.4.1`。看到 `pdf_ready: false` 仍可以导出网页。需要 PDF 时再准备 [Typst](https://github.com/typst/typst/releases) 和中文字体，详见[安装、升级与排错](docs/guide.md)。

### 第三步　在 Agent 里打开课程文件夹

把 1–3 份有权使用的讲义、课件或老师的复习范围（PDF、PPTX、DOCX 或 Markdown）放进刚创建的「高数复习」。接下来要打开的是**这个课程文件夹**，不是安装包目录。已有会话看不到技能时新建本地会话。

| 平台 | 在哪打开、怎么装、怎么叫它 | 最近的原生验证 |
|---|---|---|
| Codex | 把**课程文件夹**作为项目打开。默认安装；项目技能生效后，新会话输入 `$termfinale` 加需求。 | CLI 0.177.4 · 已导入资料并生成计划 |
| Antigravity | 把**课程文件夹**作为本地工作区打开。默认安装；选择 `/termfinale`，找不到就新建会话。 | 早期有课程生成记录。最近一次 CLI 1.5.30 读到工作流后额度耗尽 |
| DSH NEXT | 安装时加 `--host dsh`（Windows `-HostMode dsh`）；把**课程文件夹**添加为桌面工作区，新会话明确说“加载 termfinale”。 | 2.0.21-next · 已导入资料并生成计划 |
| 腾讯 WorkBuddy | 在有权限的课程工作区安装核心，再到「专家·技能·连接器」导入[轻量入口 ZIP](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-local-skill.zip)。新任务里写明**课程文件夹**的完整路径，并说“加载 termfinale”。 | 5.12.3 · 已导入资料并生成计划 |
| 豆包工作 | 安装核心后，按[本地技能步骤](docs/guide.md#desktop)添加入口。新建工作任务，选择「本地电脑」，给出**课程文件夹**的完整路径，并说“加载 termfinale”。 | 2.37.12 · 已导入资料并生成计划 |
| Claude Code | 安装时加 `--host claude`（Windows `-HostMode claude`）；把**课程文件夹**作为项目打开，检查 `/termfinale`，新会话说“加载 termfinale”。 | 已验项目别名安装，宿主内调用未验证 |

**所有平台都用同一段话确认安装。** 打开课程文件夹、新建本地会话后粘贴：

> 请加载 termfinale 技能。先运行 doctor，告诉我版本和 pdf_ready；再查看当前课程文件夹里的资料，问清缺失的考试范围，然后给出第一版复习计划。如果找不到技能，请停在原地说清楚卡在哪一步，不要假装已经加载。

能报出版本、读到资料并开始询问范围，才算第一次安装验证通过。`doctor` 成功和“技能已加载”只能确认本地命令与入口可用，不能证明每个宿主的原生调用都已验证通过；完整证据和限制见[验证记录](docs/validation.md)。

生成计划前已完成加载技能、自检和导入一份资料。表内证据来自正式打包前的版本。未将豆包普通聊天、云电脑或仅安装成功计为实测通过。轻量入口需要已安装的本地核心，不要上传课程资料、虚拟环境或完整源码包。

**装到这里就够了。** 接下来直接开始第一次复习。Typst 与中文字体、OCR、可选扩展、CLI/MCP 和排错是给需要的人的参考，放在[操作手册](docs/guide.md)。

## 可以直接复制的提示词

开始前，把 1–3 份有权使用的资料放进**课程文件夹**（PDF、PPTX、DOCX、Markdown；也支持文本和常见图片）。打开课程文件夹，新建本地会话，再复制下面的提示词。

**第一次使用**

> $termfinale 三天后闭卷考高数，每晚 45 分钟。只根据我放进来的两份讲义确定范围。先问一道能暴露误解的题，等我答完再讲。解释时指出依据在哪一页。

第一次会话的目标不是马上生成四册 PDF，而是让 Agent 先确认范围和水平、出一道诊断题，再根据你的回答解释。它应该指出所依据的页码或资料位置；如果只给泛泛建议，补一句“请先加载 termfinale，只使用这个课程文件夹里的资料”。你暂时说不清范围就直接说不知道，让它先问，不要为了开始而编一个范围。

**答完第一题后**

> 我选了 `[你的答案]`。请指出我错在哪一个概念，引用讲义对应页码；再给一道只改变一个条件的练习，先不要给答案。

**同一门课，随时调整讲法**

| 你需要什么 | 可以接着说 |
|---|---|
| 更严格 | 刚才太白话了。从定义出发，解释为什么可以约去 h，再用另一种方法验证。 |
| 更简短 | 只留结论、适用条件和一个易错点，100 字以内。 |
| 补基础 | 假设我只懂高中函数，先给一个数字例子，再引入极限符号。 |
| 主动回忆 | 先只出一道题。我答错时只给提示，不要马上揭晓答案。 |
| 换语言 | 用英文推导，最后附中英文术语对照。 |
| 多科冲刺 | 周二考电路、周五考统计，每天只有 90 分钟。请预留订正时间，列出排不下的内容。 |

**其他学科**

- 法学与历史：对比两段材料的证据和立场，把原文、推断和争议分开。给我一道论述题，先藏起评分细则。
- 计算机：手动跟踪这段循环，用最小反例解释边界条件。再改变输入出一道变式，不要运行我的代码。
- 物理与工程：先画出简图，列出模型假设和单位。推导后检查量纲，再给一道改变条件的迁移题。

技能优先采用你最新指定的讲解风格、深度、语言、题量和输出形式。只问一个问题时可以直接对话。准确性、安全、来源核验和文件结构校验始终保留。最终执行也受宿主模型、上下文和权限影响。

## 从资料到完整复习包

**第一次不必生成全套文件。** 先拿到一页有出处的讲解或一道已判分的练习，确认它读懂了你的课，再要模拟卷、PDF 和 Anki。

> 按讲义引用页码，出一份 30 分钟模拟卷，至少一道题改变例题条件。答案单独成册。请核对课程包，指出哪些题需要人工评阅，导出离线网页。如果环境支持，再导出全套 PDF 和 Anki。

| 文件 | 用途 |
|---|---|
| `lecture.pdf` | 系统讲义，含推导、例题、图表和来源 |
| `cram.pdf` | 考前速记、专项练习和解析 |
| `exam.pdf` | 可以单独打印的模拟试卷 |
| `answers.pdf` | 参考答案、评分点和扣分说明 |
| `study_app.html` | 离线讲义、分级作答、限时模考、回忆卡与错题导出 |
| `deck.apkg` | 用 Anki 导入，先核对牌组名称与内容 |
| `audit.json`、`publication.json` | 核验明细和题号映射，可能含原文或个人信息，留在本机 |

### 怎样判断答案靠不靠谱

| 标记 | 工具做了什么 | 是否计入实测成绩 |
|---|---|---|
| `verified` | 按给定输入独立复算支持的运算。仍应检查题意、输入和单位。 | 提交真实答案并由 `tf grade` 判分后可计入 |
| `key_checked` | 检查作者提供的答案键格式，允许作答比对 | 否 |
| `manual` | 证明、论述或开放题，按评分点人工复核 | 否 |

离线网页包含参考答案，不适合监考。要独立测试时只发试卷 PDF。网页作答保存在浏览器中，换浏览器、移动文件或升级前请导出。本人明确给出的闪卡评级由 `tf sync` 导入，和正式判分分开。详见[如何回写学习记录](docs/guide.md#feedback)。

## 自己复现一次

**可选：给想自己动手的人。** 普通复习可以跳过这一节，交给 Agent 即可。

按上面的终端命令安装后，在解压目录执行。用新的输出文件名，避免覆盖原结果。

```sh
TF="$HOME/高数复习/.agents/skills/termfinale/scripts/tf"
E="examples/daoshu"
"$TF" ingest "$E/source.md" > index.json
"$TF" plan "$E/profile.json" > plan.json
"$TF" check "$E/profile.json" "$E/pack.json" "$E/source.md" --brief
"$TF" web "$E/profile.json" "$E/pack.json" "$E/source.md" --out trial.html
```

打开 `trial.html` 即可练习。示例自带写好的课程包。换成自己的课时，让 Agent 根据新原件生成画像和教学内容。单个课程包上限 2 MiB，超过 300 页的教材可按章节页码处理。复杂公式、扫描件和关键插图应回看原件。

## 我们实际验证了什么

- 1.1.1 新增四件套交付清单、约定题量检查、按章统计、常见乱码和占位内容检测。CLI 与 MCP 都可以选择单册或全套。
- 1.1.0 在 macOS 上通过 175 项自动测试。Chrome 离线练习、交卷、进度保护和窄屏检查见[验证记录](docs/validation.md)。
- 1.0.9 本地运行通过 167 项测试。真实高数课程生成 17 / 3 / 2 / 4 页 PDF，四册均通过 11 项 PDF QA，网页与牌组正常导出。复杂公式和公式图片回退仍需按说明使用显式来源关联。见[验证记录](docs/validation.md)。
- 1.0.0 本地运行通过 155 项测试。两门示例均完成四册 PDF 和网页、牌组导出。断网 Chrome 刷新后仍能取回作答，导出后可独立复算。
- 开发期 12 组课程样本覆盖高数、电路、统计、编程、医学、历史和经济等领域，主要是小范围压力测试。某次物理盲评里，普通对话在两种展示顺序下都赢了。后续两阶段写作在两门抽测课程上有所改善。没有真实学生提分结论。
- 本地工具处理文件，Agent 可能把提示词、资料或工具输出发给模型服务商。只处理自己有权使用的材料。默认关闭学生代码执行，课程目录里不要放密码、学号名单和密钥。

[测试记录与证据](docs/validation.md) · [双语操作手册](docs/guide.md) · [算法说明](agent-core/docs/algorithms.md) · [如何贡献](CONTRIBUTING.md) · [安全说明](SECURITY.md) · [反馈问题](https://github.com/Shuai-Lin2006/RecallForge/issues/new/choose)

项目继承 TermFinale，按 [GNU AGPL v3](LICENSE) 开源。各平台名称归各自所有者所有，项目独立开发。
