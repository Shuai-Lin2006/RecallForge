# 交付最短路径

下文 tf 指当前技能目录里的 scripts/tf，Windows 用 scripts/tf.cmd。给完整路径加引号，在用户授权的课程目录运行。PowerShell 用 & 调用。不要在上传目录寻找可执行程序。

1. 复用本次安装返回的 doctor，或运行一次 `tf doctor`。核对 version、core_ready、pdf_ready。缺少可选科学计算、OCR、Java、Anki 等能力时，普通讲义继续，不要安装全部扩展。宿主无法写文件或执行命令时说明具体限制。
2. `tf ingest "笔记.md" --out ledger.json`。按实参替换所有示例中的资料；`--out` 会把完整索引保存为 UTF-8 文件并只返回精简摘要，避免撑爆上下文。保留相同文件顺序、--pages、--regions 等参数。大文件只读需要的片段，必要时用 `tf search ledger.json "关键词"`。有图时给 ingest 加 `--assets-dir figures`（新目录），按 ledger.assets 的 unit_id、source_location 和 rel_path 选图，先看原图再决定。阅读每节证据和图表，review 或 OCR 引用需要写实际核对后的 visual_note。只收到文字笔记时先按原文保存为 UTF-8，说明来源。缺页明确指出。
3. 依据资料在新目录写 UTF-8 的 `profile.json`、`pack.json`。**不要调用 `tf schema pack`（超过 70KB，容易拖慢或超时）、不要阅读插件源码、也不要写长脚本生成 JSON**，直接照下方极简结构写成 JSON 文件即可。`profile.json` 中 `prerequisites` 只能填本课 `topics` 中已有的主题名，不确定时直接省略。讲义可省略 `exam` 和 `drills`，`duration` 没有考试时填 `30`。每节 1–30 个教学块，常用 `kind`：`concept`（`title`,`body`）、`paragraph`（`text`）、`formula`（`expression`,`explanation`）、`example`（`title`,`prompt`,`steps`,`answer`）、`error_clinic`（`title`,`wrong`,`why`,`right`）、`comparison`（`title`,`headers`,`rows`）、`diagram`、`circuit`、`figure`。引用必须用 `ledger.json` 里真实的 `unit` ID 和原文连续片段。

```json
{"courses":[{"name":"高数","topics":[{"name":"导数","kind":"计算"}]}]}
```

```json
{"schema_version":"2.0","course":"高数","title":"导数与切线","duration":30,"attribution":"据课程资料整理，练习自拟","topics":[{"topic":"导数","scaffold":"先回顾平均变化率","refs":[{"unit":"替换为真实ID","quote":"替换为原文连续片段"}],"blocks":[{"kind":"concept","title":"核心定义","body":"完整讲解。"},{"kind":"example","title":"例1","prompt":"题干","steps":["第一步","第二步"],"answer":"答案"}]}],"drills":[{"id":"D1","topic":"导数","points":5,"question_type":"auto","prompt":"题干","answer":"答案","steps":["步骤1（2 分）","步骤2（3 分）"],"verification":{"verifier":"manual_rubric"}}],"exam":[{"id":"E1","topic":"导数","points":5,"question_type":"auto","prompt":"题干","answer":"答案","steps":["步骤1（2 分）","步骤2（3 分）"],"verification":{"verifier":"manual_rubric"}}]}
```

### 从课程内容决定配图和深度

写每节前先判断“学生必须能认出、画出或比较什么”。用户说“按默认做”也要判断。若去掉图会影响理解或答题，把该主题设为 `"visual_mode":"required"` 并写入真实图块。只引用来源不会自动成为题图。密集图谱按辨认任务分节，按结构给出方位、标记、易混对照和看图自测。优先把图放在所讲内容旁边。没有合适原图时列明缺口，先交付不依赖该图的部分。用户要求纯文字时省略图块和裁图并用 `"visual_mode":"manual"` 禁用自动补图。不要为凑数量放装饰图。

- 已看过的原图可写 `{"kind":"figure","asset_id":"真实ID","unit":"真实unit_id","caption":"图题","note":"读图顺序与判断依据"}`，同时在 refs 绑定 unit、asset_id、visual_note。简写时 refs 里同时提供 asset_id、caption 和至少六字的 visual_note，会自动展示一次；仅作证据时不写 caption。先排除个人信息、答案页和无关内容。PDF 矢量图按 workflow.md 的 regions 裁取。引用题图要给题目单独写 asset_ids 或 diagram，核对不可提前泄露答案。
- 高数讲切线可用 `{"kind":"diagram","spec":{"kind":"function_plot","expr":"x**2","x_min":-2,"x_max":2,"tangent_at":-1,"caption":"切点高度和切线方向"},"note":"沿虚线向右看，点高于横轴，斜率却为负。遮住图试写切线方程。"}`。表达式乘方用 **，先核对定义域和可导性。
- 模电、数电按 [电子电路示例](electronics.md) 用 analog、logic、flipflop。先核实器件、引脚和极性，缺条件不要把典型图当原题。
- 电路讲义正文直接插入 `{"kind":"circuit","topology":"voltage_divider","values":{"V":12,"R1":1000,"R2":2000}}`，不用另编题。无数值省略整个 values 即画符号图，不照抄示例数据。双电阻串联 series_current、并联 parallel_current、空载分压 voltage_divider 都用 V,R1,R2；series_parallel_current 为 R1 串联 (R2 并联 R3)，多填 R3；rc_time_constant 用 R,C；wheatstone_balance 用 R1,R2,R3（左上、右上、左下），右下为未知电阻。戴维南等效 thevenin 用 V,R，诺顿等效 norton 用 I,R，a 端相对 b 端为正。单位 V、A、Ω、μF，填正数。可加 note 说明读图。复杂接线、极性或节点和模板不一致时核对原页并裁图，不能拿原理示例代替题图。
- 受力图示例（光滑水平面静止物块）`{"kind":"diagram","spec":{"kind":"fbd_forces","forces":[{"label":"mg","angle_deg":-90},{"label":"N","angle_deg":90}]},"note":"先看重力和支持力的方向，再判断合力。"}`。角度从水平向右逆时针计，斜面设 incline_deg，按实际条件列力，不凭空加摩擦力。
- 材料力学与结构力学：`{"kind":"diagram","spec":{"kind":"beam","support":"simple","span_m":6,"point_kn":9,"at_m":2}}`。简支 simple 或左固悬臂 cantilever，集中力位置从左端量；若为全跨均布，删去 point_kn、at_m，改用 udl_kn_m（kN/m）。只适用一种向下荷载。程序同时输出载荷、剪力、弯矩、反力和弯矩极值，正弯矩向上画。多载荷、连续梁用原图。
- 数字电路：`{"kind":"diagram","spec":{"kind":"timing","gate":"XOR","a":"0011","b":"0101"}}`。AND、OR、XOR、NAND、NOR、XNOR 填等长 2–16 位字符串；NOT 只填 a。讲原理可省略所有输入，展示完整组合。理想门无延时，不推测真实波形。
- RC 暂态：`{"kind":"diagram","spec":{"kind":"rc_response","mode":"charge","r_ohm":2000,"c_uf":100,"voltage_v":5}}`。charge 为零初压恒压充电，discharge 为自然放电，电压填初值。图中标出时间常数及该时刻的电压。
- 实验数据：两列 table 加 `"plot":"scatter"` 画散点，横坐标严格递增可选 line。仅当确有线性标定依据时用 linear，程序计算带截距拟合和 R²，可另填 inverse_y 反求区间内横坐标。例 `{"kind":"table","caption":"标定示例","headers":["浓度 (mg/L)","吸光度"],"rows":[["0","0.01"],["1","0.11"],["2","0.21"]],"plot":"linear","inverse_y":0.16}`。单位只放表头，保留重复测量，缺测和低于检出限不可填零。核对计算结果后再写讲解。用 check 或 export 的 coverage.teaching_counts[].diagram_readings 逐项对照正文中的反力、极值、输出位、时间常数、回归和反算值，修正不一致处。以上含解答的图仅用于讲义，不放入试卷题面。
- 逐节检查图是否对应所讲内容。电路接线、力的方向、曲线变化等依赖图片的主题要设 required，不能用流程图充数。导出出现“建议配图”或“仅有流程图”时，回看对应原页或用上面的结构补图再交付。找不到原图且条件不足以可靠绘制时，保留可独立阅读的说明，notes 写清缺什么、哪些结论暂不能确定，该节设 manual。不写“如图所示”，不要为了跳过检查改成纯文字。有图 PDF 追加 `--preview` 核对成品。
- 医学形态、影像、病理、化学结构优先使用原图标注，教学示意不得冒充真实检查图；医学只做课程学习，不作个人诊断。机制、算法和流程可用 `{"kind":"diagram","spec":{"kind":"flowchart","steps":[{"id":"a","label":"读取输入"},{"id":"b","label":"检查边界"}],"edges":[{"src":"a","dst":"b"}],"caption":"输入检查顺序"}}`，节点用短语。默认模式无图时，简短的 pattern.steps 或 experiment.procedure（3–8 步，每步至多 12 字）可自动生成步骤图，不能替代专业原图。
- 计算机配输入追踪、复杂度和最小反例；经管用供需图、带单位的数据或借贷平衡表，改变一个假设再比较；法学按事实、规则、适用和例外写；历史社科分清证据、推论与反例；语言课用原句、近义辨析、改错与迁移。以当次课程目标为准，其他专业照实际任务选择。
- 新手用 scaffold 补先修，一道例题演示从哪里下手；熟练者用 extension 比较替代方法和失效条件。每个难点给能检验理解的具体变化，例题与考题避免只换数字。对照原材料核对数据、图注、术语和结论，学科验证器只能覆盖部分问题。

出卷时添加 exam 数组，专项练习用 drills。示例题字段如下，题号全包唯一。先独立解题，给可核对的推理和评分点。客观键、数值或符号题用对应验证器，证明、论述用 manual_rubric。仅在用户有要求时固定题量、总分或难度。画像指定 mock_minutes 时与 duration 一致。

```json
{"id":"E1","topic":"导数","points":5,"question_type":"auto","prompt":"解释函数在一点可导为何能推出在该点连续。","answer":"增量可写成差商乘以自变量增量，极限为零。","steps":["非零增量时，函数增量等于差商乘以自变量增量（2 分）","差商趋于有限导数，自变量增量趋于零，故函数增量趋于零，即在该点连续（3 分）"],"verification":{"verifier":"manual_rubric"}}
```

**配图核对**　每个原图块都用 ledger.assets 中同一条记录的 unit_id 和 id，另用文字引用说明正文。多图同页逐一比对可见内容、标记、裁边和图题，必要时在 anchors 里把图块绑定到对应图片引用。题图检查图片本身、标注及图题是否透露答案。Office 组合图、遮挡层、形状掩膜和图片上的文字框可能不在单张图内，对照整页；不一致就从授权的页面 PDF 裁图。禁止仅凭图片顺序、名称或同页关系推断语义。

4. 直接选择下面一条执行，export 和 web 内含检查，无须重复 check。新目录名按需更换。长任务先保存分章草稿，按章节合并后再统一导出。

| 用户要什么 | 命令 |
|---|---|
| 默认四件套 | `tf export profile.json pack.json "笔记.md" --out 复习包 --study-kit --brief` |
| 只要讲义 | `tf export profile.json pack.json "笔记.md" --out 讲义 --pdf lecture --brief` |
| 试卷及独立答案 | `tf export profile.json pack.json "笔记.md" --out 模考 --pdf exam answers --brief` |
| 只要离线网页或互动练习 | `tf web profile.json pack.json "笔记.md" --out study_app.html` |

有配图或复杂排版的 PDF 给 export 增加 `--preview`（MCP 用 preview=true），随导出生成逐页复核图。按 review_sheets 列表看所有页，放大检查密集图、图注跨页、箭头、表格和公式。发现问题只改对应块，换新目录重出并复查，沿用相同来源参数。复核图放在内部 review 目录，可能有答案，不能随试卷发给学生。无法看图时如实说明哪些部分待复核。

5. 对齐承诺。明确指定题数时给 export 加 `--expect-exam 10`、`--expect-drills 5` 等对应参数，数字以实际约定为准。全套包含试题和单独的答案，已约定练习时写入 drills。只用 MCP 的宿主可调用 tf_export，传 study_kit=true、brief=true，或用 pdf 数组和 with_web 选择单项，题量参数为 expect_exam 和 expect_drills。
6. 查看每节 lecture_images、lecture_diagrams、auto_visuals 与网页 lecture_figures；assets_extracted 只表示提取数量。遇到建议配图、指图缺图和未展示的警告，逐项检查后补图或说明理由。对照 coverage.teaching_counts 逐节核对约定例题、练习和试卷分布。抽取每节最难的地方检查“为何成立、何时能用、容易错在哪里”。发现只有标题、把定义换词重复、题解跳步或例题只换数字时，回到原文改写。按学生要求选择表达方式，速查表无需扩写。不要靠凑字数或凑题数过关。
7. 检查退出码、ok、errors、warnings、coverage、review_queue。定位字段或引文修复后再跑，不重复装环境。PDF 引擎或字体缺失时检查 install_hints，已请求网页则先独立执行 web。只要求 PDF 时不要擅自换成交付聊天或网页。每份 PDF 检查页数、文件非空、公式与分页，试卷对照答案及分值，打开网页检查讲义和实际题目。逐项对照 delivery 路径及字节数（独立 web 读取 html 和 bytes），把真实路径给用户，说明未覆盖范围。audit.json 和 publication.json 含答案和来源，仅供本地复核，不要随卷分发。
