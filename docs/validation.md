# Evidence ledger · 验证记录

[English](../README.md) · [中文](../README.zh-CN.md) · [How to reproduce](../CONTRIBUTING.md)

## 1.1.1 · 2026-12-16

The [macOS suite](evidence/unittest-v1.1.1.txt) includes actual MCP four-file export, incorrect question counts, placeholder and encoding failures, and preservation of concise explanations. Rules catch known text defects. Reviewing subject accuracy and whether the lesson meets the learner's expectations still requires human or agent judgment.

## 1.1.0 · 2026-12-16

Local validation on macOS arm64, Python 3.12.16, Typst CLI 0.15.1. The [full suite](evidence/unittest-v1.1.0.txt) used the optional science, layout and extras packages. Run it from agent-core with `PYTHONPATH=termfinale/scripts:tests python -m unittest discover -s tests -v`. The eight new student delivery tests also passed with `RECALLFORGE_PRIVATE_TYPST=1` and typst-py 0.15.2. A separate test selected the downloaded Noto Sans SC as the sole CJK family and exported the tangent sample.

Chrome offline checks covered 320, 390 and 1366 CSS pixel layouts, exercise input, a timed mock across reload, submission, rating and session export. At 375 pixels with JavaScript disabled, the lecture remained readable. The two-tab test covered Web Locks, stale writes, and downloading an unrecognized saved record. These checks used desktop Chrome with different viewports. Native mobile WebViews and every agent's skill discovery and permissions remain host-dependent.

**2026-12-16 · RecallForge 1.0.9**. Read the scopes separately. A CLI test, a GitHub Actions smoke job, a native host invoking the skill and a student learning more are different questions. No student records or private host transcripts are included.

## 1. Previous release · 1.0.9 历史记录

### 1.1 macOS local full suite

- Environment: macOS 26.2 arm64, Python 3.12.16, Typst 0.15.1.
- Command: `PYTHONPATH=termfinale/scripts:tests python -m unittest discover -s tests -p "test_*.py" -v`
- Result: **167 tests in 48.679 seconds, OK, 0 failed, 0 skipped**.
- Evidence: [actual test names and output](evidence/unittest-v1.0.9.txt).
- Scope: the full local unittest suite, including PDF Typst tests and the real-course/formula/cache regressions. This is the 167-test figure.

### 1.2 GitHub Actions CI

- Run: [Course checks #49590912094](https://github.com/Shuai-Lin2006/RecallForge/actions/runs/49590912094), Ubuntu runner, after the v1.0.9 merge.
- Test step: `python -m unittest -v test_release_fixes test_hardening.Candidate.test_local_skill_bridge`
- Result: **10 tests, 9 passed, 1 skipped, 0 failed**. The skipped test is `test_long_course_survives_export` (`Typst required`); the Ubuntu runner does not install Typst.
- Additional steps in the same job: `node --check study.js`; `tf check` and `tf web` for both `tangent` and `daoshu`; deterministic `build_candidate.py` comparison.
- Scope: CI smoke coverage only. **It is not the 167-test local suite and does not validate PDF export.**

### 1.3 Real high-math course (macOS local)

- Source: `高数测试.pptx` + `gaoshu/pack.json` + `gaoshu/profile.json`.
- Result: **17 / 3 / 2 / 4 pages** for lecture / exam / answers / cram; exam has 10 questions, 100 points, 90 minutes.
- PDF QA: **11 checks per PDF, all true** for all four PDFs.
- Evidence: [audit excerpt with page counts, checks, warnings and source hashes](evidence/v1.0.9-real-course.json).
- The audit excerpt records the actual local warning set, including the two Chinese-text formula text fallbacks. It is intentionally an excerpt; the full ledger contains course content and local paths.
- Local visual review covered formula-heavy lecture pages, answers, cram, a matrix case and an original-image fallback case. No raw PDF LaTeX, `$`, CID or replacement glyphs were found in the final real-course outputs.
- HTML and Anki were generated. APKG ZIP/database/media structure was checked; **no native Anki client import is claimed**. Native browser clicking is not claimed for this release check.

### 1.4 Release assets and install (local)

- Release: v1.0.9, commit `7c3593230b4d904c6d316a602e47ad113207c423`.
- Candidate `RecallForge-1.0.9.zip` SHA-256: `1768a5cd98178db0b6fe992e4493912f3339803f3fdf6e5fd8cbdd8877a9d97d`.
- Clean extraction and `install.sh` succeeded; installed `tf doctor` reported version `1.0.9`, `core_ready: true`, `pdf_ready: true`, `typst: true`.
- Installed copy exported the real course to 17 / 3 / 2 / 4 pages and the same 11 PDF QA checks passed.
- Release asset hashes and `SHA256SUMS.txt` were checked against the GitHub release download.

### 1.5 Known limits in this release

- Automatic MathType OLE/geometry matching is not implemented; use explicit `asset_id` or `source_unit`. The source PPTX contains PNG images, not OLE MathType objects.
- Nested matrices and some complex macros use explicit fallback/error paths.
- Native Anki client import, real-browser clicking and live multi-host native invocation are not part of this automated release gate.
- `lecture` PDF is intentionally recompiled when a Chinese-text formula fallback warning exists; other three PDFs can reuse Typst cache.

## 2. Historical v1.0.0 release evidence

The following records are preserved as history and do not describe the v1.0.9 test counts or native-client coverage.

| Check | Observed result | Evidence |
|---|---|---|
| Single local suite on macOS 26.2 arm64, Python 3.12.16, Typst 0.15.1 | 155 tests in 71.217 seconds, OK | [Test names and output](evidence/unittest.txt) |
| English tangent sample | 1 lecture page, 1 exam, 1 key, 2 review pages. D1 recomputed via numeric expression. | [Input](../agent-core/examples/tangent/pack.json) · [Audit excerpt](evidence/tangent.json) |
| Chinese derivative sample | 3 lecture pages, 1 exam, 1 key, 2 review pages. D1 recomputed with symbolic calculus. | [Input](../agent-core/examples/daoshu/pack.json) · [Audit excerpt](evidence/daoshu.json) |
| Offline Chrome 158.0.8127.108 | Opened both pages offline. Entered −6, checked, reloaded, verified retention, downloaded both sessions and graded D1 against each original pack. Both marked correct and applied to the plan. | [Lecture](assets/tangent.png) · [Drill](assets/drill.png) · [Timed mock](assets/exam.png) |
| Anki | Both archives passed ZIP integrity checks. Regression tests read generated notes from the embedded database. | [Test](../agent-core/tests/test_rich_math.py). No native Anki client run claimed. |

The released UI screenshots are direct captures of the sample HTML in Chromium. The machine-readable audit excerpts keep page counts, coverage, warnings and one actual graded response. The Chinese paper is a ten-minute, single-question exercise. Its short-paper and difficulty warnings are intentional. The English scalar results check arithmetic only. Proofs and open responses still require a human.

本地回归测试覆盖来源错引、部分导入失败、长内容跨页、题目与标准答案、学习记录和安装升级。中文例卷有意保留单题短测警告。英文示例复算数字，不对学生全部推理作自动背书。偏好优先的测试确认入口指令已更新，不能保证每个模型每次都服从。

## 3. Historical native hosts · 原生宿主复核

Development source `60e4525f09cd1deb453ec703d59c3bb00fb17120` (TermFinale RC2 compat.5), macOS. One isolated installation, one synthetic derivative note, one profile, three commands per host. The task asked each agent to load the skill and save its own raw results. The 12 files matched the corresponding local command outputs byte for byte. [Recorded SHA-256 values](evidence/hosts-compat5.sha256.txt). Identical outputs are a consistency check on a shared core. This does not measure four independent teaching models.

| Host | Observed interaction | Result |
|---|---|---|
| Codex CLI 0.177.4 | Project skill and local commands | doctor, ingest, plan matched |
| DSH NEXT 2.0.21-next | Signed-in desktop workspace, native skill action via project alias | All three matched |
| WorkBuddy 5.12.3 | Imported skill entry, local project workflow, accessible workspace | All three matched |
| Doubao Work 2.37.12 | Work task with Local Computer selected, local skill read | All three matched |
| Antigravity CLI 1.5.30 | Skill discovered, workflow read. Latest attempt stopped at provider quota 429. | No output counted in the 12. Earlier compat.5 evaluation reported course generation. |
| Claude Code | Project alias and shared command checked | Native discovery, invocation and output unverified |

These historical hashes cannot identify the v1 binary. The doctor version, teaching defaults, desktop instructions and public branding have changed. No repeat of every native host on the v1.0.0 ZIP is claimed. Earlier Windows 11 checks covered core commands, web, Anki and MCP. The last Windows run lacked Typst. Linux desktop host coverage is unverified.

上述证据来自发布前的一次相同输入验证。四个宿主均完成原生调用，有三份输出可按哈希核对。反重力最近一次尝试遇到额度不足。Claude Code 仅验证别名。公开仓库从干净快照开始，历史提交号用于标明来源，不在新仓库中伪造历史。原始桌面日志含个人路径，不公开。

## 4. Teaching quality · 教学质量

| Earlier test | Result | Limitation |
|---|---|---|
| [12 course fixtures](../agent-core/eval/REPORT.md) | Four PDFs, one HTML file and one deck per fixture. Six included grading checks. | Small course slices, with synthetic and multimodal cases. No semester-length trial. |
| [Physics A/B](../agent-core/eval/blind_physics.json) | Direct writing won both presentation orders on the text-only comparison. Its practice coverage and explanation were stronger. The skill had better attribution. | Same pair judged twice. Extracted PDF layout text affected readability. |
| Codex direct vs. skill, same derivative source and prompt | Direct output had two worked examples and three exercises. The skill produced three examples, three drills, 19 teaching blocks and 19 source anchors. | One comparison. The structured run also used more tool calls. |
| compat.5, anonymized model grading on analysis, circuits and criminal law | Direct writing won all three prose comparisons. The complete workflow won two package comparisons and tied one. | Inputs were prepared differently for reading and tool use. The first round was discarded because the extraction script omitted some block types. |
| Two-stage authoring follow-up | On the two selected retests, circuits and criminal law, the model judge preferred the revised workflow for both text and deliverables. | Selected retest after changes. No independent human panel or general superiority claim. |

For decision logic, see [algorithm notes](../agent-core/docs/algorithms.md), [benchmark code](../agent-core/eval/bench_algorithms.py) and [historical measurements](../agent-core/eval/bench_algorithms_results.json). The benchmark requires separately authorized textbooks. Neither simulations nor model scores measure real grades.

12 个小样本包含多模态演示，不能等同于完整学期。早期物理盲评中直接对话两次胜出。后续三学科比较也显示直接写作的纯文本更受偏好，完整工作流在两门胜出、一门持平。引入分阶段写作后，对两门选定课程的复测有改善。样本由模型评判，尚无真实学生对照研究。欢迎提交匿名最小复现，尤其是让你误解概念的讲解。

<a id="field-notes"></a>

## Two different checks · 两类历史实测

**DSH NEXT 2.0.21-next** 在已登录的桌面工作区调用技能，自检、资料导入、生成计划三份输出均与本地命令逐字节相同。[四个宿主的哈希记录](evidence/hosts-compat5.sha256.txt)可对照。这验证了工具调用一致性，无法据此排名教学能力。

**Antigravity** 的 RC2 工程交接记录另有数学分析排版样张。讲义、试卷、答案、速记分别为 1、2、1、1 页，四份各通过 11 项 PDF 检查。人工检查涉及上确界符号、极限分式、答案隔离和分步赋分。样张只有两个主题和两道题，审计还提示缺少例题与练习。最近一次宿主对照遇到额度限制，未计入上面的四宿主结果。

The DSH comparison tested byte-level agreement on three commands. A separate Antigravity RC2 handoff recorded four analysis PDFs (five pages total), each passing 11 layout checks. Its audit flagged missing examples and practice. These were different tasks, not a head-to-head teaching trial. The public summary excludes private logs and course files.

首页五道题取自历史课程评测 C、E、H、S、P 五份单题试卷。题目经改写，提示为编辑补充。每份仅代表一个知识点。 / The five homepage prompts were adapted from single-question papers C, E, H, S and P. They illustrate individual topics only.

## 1.1.0 published installer

The public [release](https://github.com/Shuai-Lin2006/RecallForge/releases/tag/v1.1.0) uses commit `ff03ebe`. Two local builds matched byte for byte. Installer SHA-256 is `9d33c2e080f5533b9349c5664d6e612572984abfcde027fb4e0b9f82fd232903`. [GitHub Actions](https://github.com/Shuai-Lin2006/RecallForge/actions/runs/49677540863) passed the Ubuntu smoke checks and Windows installation and four-file export.

On macOS with dependencies in uv's cache, executing the downloaded script against the public release in a clean test home took 21.5 seconds. The installed tool exported the four files for the existing daoshu course pack, with 1.07 seconds reported inside the CLI. The subsequent main-branch installer caches the verified public ZIP. A repeat run with a valid cached ZIP and healthy skill took 4.36 seconds including fetching the remote checksum list. A damaged cached ZIP was replaced after verification. These are individual measurements excluding the initial script fetch, agent response time and authoring. Uncached downloads depend on network speed and platform.
