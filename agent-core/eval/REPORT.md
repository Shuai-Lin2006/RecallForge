# RC2 真实课程压力测试与修复记录

> 历史开发记录。分支与提交来自原开发库。当前版已支持按页导入和低质量 OCR 警告，机器路径、教材和原始会话未公开。

**Baseline**：`codex/rc2-evidence-integrity` @ `a26b1e4ff553eac27874001d0612748332788208`
**Evaluation branch**：`codex/rc2-real-course-eval`
**Date**：2026-12-14
**Scope**：本地真实/公开课程材料、12 条完整链路、1 条来源冲突门禁、4 条真实材料边界压力，以及 2 次 A/B 互换的 text-only 同模型盲评。

---

## 1. 验证基线

- 从 `a26b1e4` 新建独立工作树 `codex/rc2-real-course-eval`。
- 未修改 `main`、`codex/rc2`、`codex/rc2-study-fixes`、历史发布包。
- 全量测试首次运行：`Ran 137 tests in 48.738s OK`。
- 修复后：`Ran 138 tests in 50.892s OK`。

## 2. 完整链路结果（12 门）

| 课程 | 来源 | 页数（讲义/试卷/答案/速记） | PDF QA | 可复算/客观键/人工 |
|---|---|---|---:|---|
| 高等数学与线性代数 | MIT OCW + 线性代数 PPTX | 2/3/1/2 | 11/11 ×4 | 7/0/1 |
| 电路与嵌入式系统导论 | MIT OCW + RC 电路 PPTX + DOCX | 4/3/2/2 | 11/11 ×4 | 8/3/1 |
| 应用统计学与公共政策案例分析 | 统计笔记 PDF + Bayes PPTX + 案例 DOCX | 3/2/2/2 | 11/11 ×4 | 5/2/1 |
| 多模态 G1.2 showcase | PDF + PPTX + DOCX | 4/3/2/2 | 11/11 ×4 | 8/3/1 |
| RC2 高等数学 | MIT 18.01SC PDF | 3/2/2/2 | 11/11 ×4 | 14/0/1 |
| C 语言操作符与位运算 | 本地 C 语言讲义 PDF | 1/1/1/2 | 11/11 ×4 | 3/0/0 |
| 人体解剖学·内脏神经系统 | 本地医学讲义 PDF | 1/1/1/2 | 11/11 ×4 | 0/0/2 |
| 大西洋革命史·海地 | MIT 21H.001 PDF | 1/1/1/2 | 11/11 ×4 | 0/0/2 |
| 微观经济学·需求供给 | Saylor 经济学教材 | 1/1/1/2 | 11/11 ×4 | 0/0/2 |
| 数据结构·二叉搜索树 | MIT 6.006 Lecture 6 | 1/1/1/2 | 11/11 ×4 | 0/0/2 |
| 大学物理·单位换算 | OpenStax University Physics 1.3 | 1/1/1/2 | 11/11 ×4 | 3/0/0 |
| 大学化学·物质分类 | OpenStax Chemistry 2e 1.2 | 1/1/1/2 | 11/11 ×4 | 0/0/2 |

- 十二门均生成四册 PDF + `study_app.html` + `deck.apkg`。
- 十二门的 PDF 均无裸 `**`、`\frac`、`quad`、`(cid:`、U+FFFD。
- HTML 无外部 CDN；Anki ZIP 全部通过 `testzip()`，七门旧课程笔记数为 10/18/12/18/16/4/4，新增五门为 4/4/4/3/4。
- 已对 01/02/03/showcase/C/物理执行 `tf grade`；`verified` 项进入计划；`key_checked` 和 `manual` 不进入。

## 3. 边界与失败证据

| 场景 | 结果 | 影响 |
|---|---|---|
| 跨学科混源包（`U = IZ` + 医学叙述） | `tf check` 拒绝：`涉及冲突片段` | 门禁正确阻断同名不同值来源，需人工拆分/核实 |
| `数学分析I_220903.pdf`（323 页） | 单 unit `failed`，`flags=parse_error,page_limit`；CLI exit 0，JSON 有明确 error | 长文档必须按章拆分；exit 0 对宿主不够醒目 |
| 于品《数学分析》1001 页 | 同上，300 页上限 | 长文档不可直接整体导入 |
| 数学分析 30 页节选 | 266 units；248 review；正文出现竖排/逆序（`义\n讲\nI\n析...`） | 真实 LaTeX 教材的阅读顺序不可靠；不能直接作为引用证据 |
| 重庆大学高数期中扫描件 | 无 OCR 时 0 文本；开启 OCR 后仍为拉丁乱码 | 低质量扫描 + 中文手写/公式不可用；`ocr_unverified` 不足以恢复 |
| 全国大学生数学竞赛扫描件 | OCR 可读出部分标题/公式，但公式仍错乱 | 仅可做线索，不能作为自动判分依据 |

另外发现 **已有 benchmark 01 的内容问题**：讲义图 1.1 标注“乘积求导法则”，但裁图可见部分为 `(u+v)' = u'+v'`（和法则）。这是 pack 内容/裁图问题，不是本次代码修复范围；需重新核对裁图。

## 4. 已修复：答案中的 Python 风格指数

**现象**：benchmark 01 讲义出现 `答：x**2`；`x**2` 是给 SymPy 的表达式，但直接泄漏到学生可见 PDF。

**根因**：`common.typ` 的 `fmt-answer()` 只处理负号，不处理 `**`；`rich()` 也没有把无分隔符的 `x**2` 当数学。

**修复**：

- `agent-core/termfinale/templates/common.typ`：`**2→²`、`**3→³`，其余 `**→^`。
- `agent-core/tests/test_rich_math.py`：新增 `test_python_exponent_answer_is_rendered_as_superscript`，导出 PDF，断言无 `**` 且含 `x²`。

**验证**：

- 单测通过；全量 `138/138 OK`。
- 重新导出 benchmark 01，内容从 `答：x**2` 变为 `答：x²`。
- 十二门全量 PDF 扫描均无 `**`。

## 4.1 已修复：长文档失败仍以 0 退出

**现象**：323 页/1001 页 PDF 被拒绝时，JSON 有 `files[].error` 和 `units[].state=failed`，但 CLI 旧行为仍返回 exit 0。

**修复**：`cli.main()` 在 `ingest` 结果包含 failed unit 时返回 exit 2；不改变 Ledger schema（避免 Pydantic extra 错误）。
**验证**：`test_oversize_pdf_explains_page_limit` 改为直接调用 `main()` 并断言 exit 2；对真实 323 页教材执行命令返回 exit 2，JSON 仍保留明确错误。全量 `138/138 OK`。

## 5. 排期算法对照（本地、无模型）

脚本：`agent-core/eval/compare_schedule.py`，输入 profile，输出 baseline / uniform / weak-first 三种分配的弱项占比与可行性指标。

| Case | baseline weak share | uniform | weak-first | mock | shortfall |
|---|---:|---:|---:|---|---:|
| 电路与嵌入式 | 39.17% | 33.33% | 100% | 已排 | 0 |
| 统计与政策 | 100% | 100% | 100% | 已排 | 16 |
| 合成 4 主题/2 天/30 分钟 | 61.67% | 50% | 100% | 无 | 60 |

合成分配：baseline `A19/B18/C13/D10`；uniform 各 15；weak-first `A30/B30/C0/D0`。
说明：这是分配启发式对照，不是学习效果实验；weak-first 是极端基线，不代表推荐策略。

## 5.1 同模型盲评（text-only）

对同一 OpenStax 单位换算材料做了 2 次独立 A/B 盲评，A/B 顺序互换；评审者只看到两份文本，不知道产品名。结果：

| Run | A | B | 胜者 |
|---|---|---|---|
| 1 | 直接讲义：正确 5 / 溯源 1 / 深度 2 / 练习 2 / 可用 3 | TermFinale 包：正确 5 / 溯源 3 / 深度 1 / 练习 1 / 可用 2 | 直接讲义 |
| 2 | TermFinale 包：正确 4 / 溯源 4 / 深度 2 / 练习 1 / 可用 2 | 直接讲义：正确 5 / 溯源 3 / 深度 4 / 练习 4 / 可用 4 | 直接讲义 |

结论：

- 直接讲义在两次排序下都因**练习覆盖与深度**获胜；
- TermFinale 的明确优势是**来源署名/可追溯**；
- 两者都未真正覆盖标题中的“量纲分析”，说明评测包本身内容偏薄；
- 这是 **text-only**，且从 PDF 提取的表格/页码/“### lecture”元数据污染了 B 的可用性评分，**不能作为印刷质量结论**；
- 因此不能声称 TermFinale 优于普通对话；只能说明这次一题 100 分的单主题包练习覆盖不足。

记录：`eval/blind_physics.json`。

## 6. 数据完整性

- 重复导入：两个相同文件在第 2 个 `files[].duplicate_of` 标记，units 只生成一份。
- 全量 138 项包含中断/回滚、离线答案、会话回放、冲突键、页面上限等回归；全部通过。
- 未在本轮重跑真实浏览器多标签并发；保留既有 Node/Chrome 测试记录。

## 7. 实际覆盖与缺口

目标 12 门完整真实课程；本轮实际：

- **12 门完整链路**：数学、电路/嵌入式、统计/政策、多模态、RC2 高数、C、医学、历史、经济学、数据结构、物理、化学；
- **1 门来源冲突门禁**（跨学科混源包被正确阻断）；
- **4 条真实材料边界**（323 页、1001 页、两份扫描件）。

仍存在的限制：

- C/医学使用了仓库中已生成的讲义作为管线压力源，不能作为独立教学证据；
- 数学分析与于品教材的文本层阅读顺序不可靠，30 页节选仍产生 248 个 review unit；
- 两份真实扫描件的中文 OCR 不可用，未引入云 OCR 或额外模型；
- 12 门是小型、单主题压力包，不是完整学期课程；每门内容深度与真实课程仍有差距；
- 本轮有 2 次 text-only 同模型盲评，但无教师/学生盲评；格式比较受文本提取影响。

## 8. 剩余风险

1. 长文档（>300 页）只能拆分；CLI 现返回 exit 2，但宿主仍须按 `files[].error` 处理并保留原页码。
2. 真实 LaTeX 教材的文字顺序/公式提取不可靠；需要 layout/OCR 改进或人工分段。
3. 低质量中文扫描件的本地 OCR 不可用；需要明确失败提示或可选云端 OCR。
4. benchmark 01 的图 1.1 裁图与“乘积法则”标题不一致，需重做资产；单题 100 分试卷现已有“少于 3 题”警告，但未阻断。
5. 本轮有 2 次 text-only 同模型盲评，但没有教师/学生盲评，也没有真实学习数据；不能声称提分。
6. 12 门链路是单主题压力包，不是完整学期课程；下一轮应补独立 C/医学原始材料、完整章节与更多真实扫描件。

## 9. 复现与候选包

```sh
cd agent-core
PYTHONPATH=termfinale/scripts:tests \
  "$VENV/bin/python" \
  -m unittest discover -s tests -p "test_*.py" -v
# Ran 138 tests ... OK

PYTHONPATH=termfinale/scripts "$VENV/bin/python" eval/compare_schedule.py \
  eval/synthetic_profile.json
```

从评估提交构建并校验：

候选包从本节代码提交构建；最终 ZIP 的 SHA-256 和候选提交号见最终交接回复与 `reports/rc2_real_course_2026-12-14/`。构建过程已验证：

- ZIP 内 `REVISION` 与构建提交一致；
- `shasum -a 256 -c SHA256SUMS` 全部 OK；
- 解压后执行 `sh install.sh /tmp/rc2_eval_course --no-doctor` 成功；
- 安装后的 `tf doctor` exit 0，Python 3.12.16，revision compat.4。

本轮只提交独立评估分支 `codex/rc2-real-course-eval`，未推送、未发布；不修改基线或 main。
