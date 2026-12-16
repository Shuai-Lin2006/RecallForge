# 交付最短路径

下文 tf 指当前技能目录里的 scripts/tf，Windows 用 scripts/tf.cmd。给完整路径加引号，在用户授权的课程目录运行。PowerShell 用 & 调用。不要在上传目录寻找可执行程序。

1. 复用本次安装返回的 doctor，或运行一次 `tf doctor`。核对 version、core_ready、pdf_ready。缺少可选科学计算、OCR、Java、Anki 等能力时，普通讲义继续，不要安装全部扩展。宿主无法写文件或执行命令时说明具体限制。
2. `tf ingest "笔记.md" > ledger.json`。按实参替换所有示例中的资料。保留相同文件顺序、--pages、--regions 等参数。大文件只读需要的片段，必要时用 tf search。阅读每节证据和图表，review 或 OCR 引用需要写实际核对后的 visual_note。只收到文字笔记时先按原文保存为 UTF-8，说明来源。缺页明确指出。
3. 依据资料在新目录写 UTF-8 的 profile.json、pack.json。下例仅示意字段，全部替换成真实信息。讲义可省略 exam 和 drills，duration 是兼容字段，没有考试时填 30，不代表用户考试时长。每节 1–30 个教学块，可用 paragraph、concept、formula、example、diagram、code、comparison 等自由组合。引用应使用 ledger 中真实的 unit 和连续原文。概念讲清适用边界，推导交代关键转换，例题或反例服务于学习目标。完整字段按需查看 tf schema pack。

```json
{"courses":[{"name":"高数","topics":[{"name":"导数","kind":"计算"}]}]}
```

```json
{"schema_version":"2.0","course":"高数","title":"导数与切线","duration":30,"attribution":"据学生笔记改述，练习自拟","topics":[{"topic":"导数","refs":[{"unit":"替换为真实ID","quote":"替换为原文连续片段"}],"blocks":[{"kind":"paragraph","text":"在此写完整讲解。"}]}]}
```

出卷时添加 exam 数组，专项练习用 drills。示例题字段如下，题号全包唯一。先独立解题，给可核对的推理和评分点。客观键、数值或符号题用对应验证器，证明、论述用 manual_rubric。仅在用户有要求时固定题量、总分或难度。画像指定 mock_minutes 时与 duration 一致。

```json
{"id":"E1","topic":"导数","points":5,"question_type":"auto","prompt":"解释函数在一点可导为何能推出在该点连续。","answer":"增量可写成差商乘以自变量增量，极限为零。","steps":["非零增量时，函数增量等于差商乘以自变量增量（2 分）","差商趋于有限导数，自变量增量趋于零，故函数增量趋于零，即在该点连续（3 分）"],"verification":{"verifier":"manual_rubric"}}
```

4. 直接选择下面一条执行，export 和 web 内含检查，无须重复 check。新目录名按需更换。长任务先保存分章草稿，按章节合并后再统一导出。

| 用户要什么 | 命令 |
|---|---|
| 默认四件套 | `tf export profile.json pack.json "笔记.md" --out 复习包 --study-kit --brief` |
| 只要讲义 | `tf export profile.json pack.json "笔记.md" --out 讲义 --pdf lecture --brief` |
| 试卷及独立答案 | `tf export profile.json pack.json "笔记.md" --out 模考 --pdf exam answers --brief` |
| 只要离线网页或互动练习 | `tf web profile.json pack.json "笔记.md" --out study_app.html` |

5. 对齐承诺。明确指定题数时给 export 加 `--expect-exam 10`、`--expect-drills 5` 等对应参数，数字以实际约定为准。全套包含试题和单独的答案，已约定练习时写入 drills。只用 MCP 的宿主可调用 tf_export，传 study_kit=true、brief=true，或用 pdf 数组和 with_web 选择单项，题量参数为 expect_exam 和 expect_drills。
6. 对照 coverage.teaching_counts 逐节核对约定例题、练习和试卷分布。抽取每节最难的地方检查“为何成立、何时能用、容易错在哪里”。发现只有标题、把定义换词重复、题解跳步或例题只换数字时，回到原文改写。按学生要求选择表达方式，速查表无需扩写。不要靠凑字数或凑题数过关。
7. 检查退出码、ok、errors、warnings、coverage、review_queue。定位字段或引文修复后再跑，不重复装环境。PDF 引擎或字体缺失时检查 install_hints，已请求网页则先独立执行 web。只要求 PDF 时不要擅自换成交付聊天或网页。每份 PDF 检查页数、文件非空、公式与分页，试卷对照答案及分值，打开网页检查讲义和实际题目。逐项对照 delivery 路径及字节数（独立 web 读取 html 和 bytes），把真实路径给用户，说明未覆盖范围。audit.json 和 publication.json 含答案和来源，仅供本地复核，不要随卷分发。
