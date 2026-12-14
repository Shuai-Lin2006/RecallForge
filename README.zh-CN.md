<p align="center"><img src="docs/assets/recallforge.svg" alt="RecallForge 课程复习工具" width="100%"></p>
<h3 align="center">用你自己的 AI Agent，把课堂资料变成讲义、练习、模拟卷和每天能完成的复习计划。</h3>
<p align="center">
<a href="README.md">English</a> · <a href="https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.0.0/RecallForge-1.0.0.zip"><b>下载安装包</b></a> · <a href="https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.0.0/RecallForge-examples.zip"><b>免安装体验</b></a> · <a href="#install">安装教程</a> · <a href="docs/validation.md">真实验证记录</a>
</p>
<p align="center">Codex · Antigravity · DSH NEXT · WorkBuddy · 豆包工作　｜　AGPL v3</p>

![Chrome 离线运行中的高数练习，输入斜率后核对答案和推导](docs/assets/drill.png)

*真实离线网页截图。你可以直接检查[课堂原文](agent-core/examples/daoshu/source.md)和[这份课程包](agent-core/examples/daoshu/pack.json)。*

## 今晚能怎么用

假设明天考高数。你记得 x² 的导数是 2x，可一到试卷上，看到 x = −3 就把斜率写成了 9。你会希望有人指出，9 是切点的高度，−6 才是斜率。然后换一道题，确认自己确实分清了这两个量。

这就是 RecallForge 的一种用法。它是装进课程文件夹的开源技能，沿用原项目 TermFinale 的调用名 **`termfinale`** 和命令 **`tf`**。你正在使用的 Agent 负责理解需求、讲解与命题。本机工具处理资料索引、复习安排、来源检查、支持范围内的计算复核和文件导出。

无需新开 RecallForge 账号，无需另买模型 API。Agent 自身的费用、额度和隐私政策仍然适用。课程目录中的技能描述可能触发宿主自动调用，建议每门课使用独立文件夹。

### 只想先体验

1. 下载[中英文示例包](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.0.0/RecallForge-examples.zip)，完整解压。
2. 打开 `daoshu/study_app.html`。试用时无需安装 Python、登录或联网。
3. 点「专项练习」，第一题输入 `-6`，再点「核对答案」。如果你填的是 9，回到「课程讲义」，找出你混淆的两个量。
4. 点「限时模考」开始短测。交卷后才能查看模考解析。到「错题与导出」下载学习记录。
5. 想看英文课例，可以打开 `tangent` 目录。网页按钮、印刷栏目和部分诊断信息仍为中文。

![同一课程的讲义页，展示来源、实例和对照表](docs/assets/daoshu.png)

<a id="install"></a>
## 安装到自己的课程目录

### 第一步　准备电脑和文件

- 使用能在本机读取文件、执行命令的桌面 Agent。只有普通聊天窗口时，可先体验已生成的资料。
- 准备 [uv](https://docs.astral.sh/uv/getting-started/installation/) 或 Python 3.12，首次安装通常需要联网下载依赖。只做网页和 Anki 可暂时跳过 Typst。
- 在[正式发布页](https://github.com/Shuai-Lin2006/RecallForge/releases/tag/v1.0.0)下载 **RecallForge-1.0.0.zip** 并完整解压。GitHub 自动生成的 Source code 是开发源码，进入其中的 `agent-core` 也能安装。
- 在解压后的 **RecallForge** 目录打开终端。课程文件夹另外建，以下用「高数复习」举例。不要把整个用户主目录作为安装目标。DSH 和 Claude 用户先看第三步的宿主选项。

### 第二步　任选适合你的安装方法

**不会用终端**，可以把解压后的安装目录交给支持本地执行的 Agent，发送下面这段话。访问文件或安装依赖时按需确认权限。

> 请读取这个安装包里的 README，帮我把 RecallForge 安装到用户主目录下的新文件夹“高数复习”。保留所有已有文件，不修改全局 Agent 配置。安装后执行 doctor，告诉我下一步该打开哪个目录。如果 PDF 环境不完整，先用网页。

**macOS** 可打开 `Start.command`，它会在安装包旁创建「我的复习」。系统限制下载的启动器时，核对脚本后可使用下面的终端命令，保留系统安全设置。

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

如果 PowerShell 限制脚本运行，已有 Python 3.12 时可用 `python setup_skill.py "$HOME\高数复习"`。自检应显示版本 `1.0.0`。看到 `pdf_ready: false` 仍可以导出网页。需要 PDF 时再准备 [Typst](https://github.com/typst/typst/releases) 和中文字体，详见[安装、升级与排错](docs/guide.md)。

### 第三步　在 Agent 里打开课程文件夹

把一份讲义、课件或老师的复习范围放进刚创建的「高数复习」。接下来要打开的是**这个课程文件夹**。已有会话看不到技能时新建会话。

| 平台 | 怎么用 | 最近的原生验证 |
|---|---|---|
| Codex | 默认安装。在课程目录输入 `$termfinale` 加需求。 | CLI 0.177.4 在 compat.5 完成计划 |
| Antigravity | 默认安装。在本地工作区选择 `/termfinale`。 | compat.5 有课程生成记录。最近一次 CLI 1.5.30 读到工作流后额度耗尽 |
| DSH NEXT | 安装命令末尾加 `--host dsh`，Windows 加 `-HostMode dsh`。在桌面端添加课程工作区，明确说“加载 termfinale”。 | 2.0.21-next 在 compat.5 完成计划 |
| 腾讯 WorkBuddy | 在有权限的工作区安装核心，再到「专家·技能·连接器」导入[轻量入口 ZIP](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.0.0/RecallForge-local-skill.zip)。新任务里写明课程完整路径。 | 5.12.3 在 compat.5 完成计划 |
| 豆包工作 | 安装核心后，按[本地技能步骤](docs/guide.md#desktop)添加入口。新建工作任务，选择「本地电脑」，给出课程完整路径。 | 2.37.12 在 compat.5 完成计划 |
| Claude Code | 安装时加 `--host claude`，Windows 加 `-HostMode claude`。在课程目录检查 `/termfinale`。 | 已验项目别名安装，宿主内调用未验证 |

“完成计划”包括加载技能、自检、导入一份资料和生成复习计划。表内证据来自正式打包前的版本。未将豆包普通聊天、云电脑或仅安装成功计为实测通过。轻量入口需要已安装的本地核心，不要上传课程资料、虚拟环境或完整源码包。

## 可以直接复制的提示词

**第一次使用**

> $termfinale 三天后闭卷考高数，每晚 45 分钟。只根据我放进来的两份讲义确定范围。先问一道能暴露误解的题，等我答完再讲。解释时指出依据在哪一页。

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

- 1.0.0 本地运行通过 155 项测试。两门示例均完成四册 PDF 和网页、牌组导出。断网 Chrome 刷新后仍能取回作答，导出后可独立复算。
- 开发期 12 组课程样本覆盖高数、电路、统计、编程、医学、历史和经济等领域，主要是小范围压力测试。某次物理盲评里，普通对话在两种展示顺序下都赢了。后续两阶段写作在两门抽测课程上有所改善。没有真实学生提分结论。
- 本地工具处理文件，Agent 可能把提示词、资料或工具输出发给模型服务商。只处理自己有权使用的材料。默认关闭学生代码执行，课程目录里不要放密码、学号名单和密钥。

[测试记录与证据](docs/validation.md) · [双语操作手册](docs/guide.md) · [算法说明](agent-core/docs/algorithms.md) · [如何贡献](CONTRIBUTING.md) · [安全说明](SECURITY.md) · [反馈问题](https://github.com/Shuai-Lin2006/RecallForge/issues/new/choose)

项目继承 TermFinale，按 [GNU AGPL v3](LICENSE) 开源。各平台名称归各自所有者所有，项目独立开发。
