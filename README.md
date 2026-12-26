<p align="center"><img src="docs/assets/recallforge.svg" alt="RecallForge — Notes / Practice / Recall" width="100%"></p>

<h3 align="center">Study with your AI agent. Trace a claim, check an answer and pick up tomorrow.</h3>

<p align="center">
  <a href="README.zh-CN.md"><b>简体中文</b></a> · <a href="https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-1.4.1.zip"><b>Download v1.4.1</b></a> · <a href="https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-examples.zip">Try the samples</a> · <a href="https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-prompt-handbook.pdf">Chinese user guide & prompts (PDF)</a> · <a href="#install">Install</a> · <a href="docs/validation.md">Test records</a>
</p>
<p align="center"><a href="#agents">Codex · Antigravity · DSH NEXT · WorkBuddy · Doubao Work</a> &nbsp; | &nbsp; <a href="LICENSE">AGPL v3</a> &nbsp; | &nbsp; <a href=".github/workflows/check.yml">Python 3.12</a></p>

**RecallForge** is an open-source study skill for your course folder. It grew out of TermFinale and keeps the `termfinale` skill name and `tf` command for compatibility.

## New in 1.4

Local installations can turn circuit connections, logic expressions, beam loads and two-column experimental data into illustrated PDF and offline HTML lessons. The tools flag missing figures and check selected calculations. Complex circuits may still require the original schematic. [See the examples](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-examples.zip).

## Getting started

Select `termfinale` and share your materials. Group a folder by course, cross-check exam topics against sources, and keep your selected outputs in a local library. Public link extraction is experimental. Use local captions or authorized media when access is restricted. [Chinese walkthrough](agent-core/docs/learning-flow.md).

## Install or update from the repository URL

Send this to a local agent with file and shell access.

> 帮我安装或更新 https://github.com/Shuai-Lin2006/RecallForge 这个复习插件

For installation agents, run one official command below. Avoid a full clone, a SKILL.md-only copy or --with-all. Report version, core_ready, pdf_ready and skipped_aliases. Then open SKILL.md under the returned skill_path: if the user has not stated a specific study task yet, immediately render the Markdown 01–08 function menu from its 「欢迎语」 section at the end of your reply (preserving its heading, blank lines, bullet items `- ` on separate lines, and footer quote — never collapsing into one paragraph) so the user can pick a number right away; otherwise continue with their stated goal.

- macOS / Linux · `script="$(curl -fsSL --connect-timeout 8 --max-time 30 --retry 2 --retry-delay 1 https://raw.githubusercontent.com/Shuai-Lin2006/RecallForge/main/install-global.sh)" && sh -c "$script"`
- Windows PowerShell · `irm https://raw.githubusercontent.com/Shuai-Lin2006/RecallForge/main/install-global.ps1 -TimeoutSec 30 | iex`

After setup, attach your course notes and say “/termfinale guide me through revision” (or “$termfinale” in Codex), or “Make the lecture, exam, answer key and offline site from these files.”

![Offline lesson, two attempts at a slope question, timed mock and session export](docs/assets/walkthrough.gif)

*35 seconds in the offline sample. Why does 9 fail where −6 works? The mock is submitted blank to show the controls. Interface labels are in Chinese.* [View stills](#gallery)

## Why use this alongside chat?

Chat works well for a single explanation. A week later, you may want the original passage, a fresh attempt and a record of what you missed. RecallForge keeps those pieces together in your course folder.

| When you need to… | What you keep |
|---|---|
| Check where a claim came from | A local index and source markers you can follow back to your notes |
| Check a calculation | Independent local recomputation for supported questions. Proofs still need human review. |
| Study again tomorrow | Offline practice, separate exam and answer PDFs, and Anki cards. Export and import your attempts to update the plan. |

## Try it in a minute

**Just exploring?** Download the [sample bundle](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-examples.zip), extract it and open `tangent/study_app.html`. No install or agent needed. Choose **专项练习** (practice), enter `-6` for the first question and click **核对答案** (check). The Chinese `daoshu` folder has a longer lesson on the same concept.

<a id="gallery"></a>

### One study session

| **01 · Read the source-linked lesson**<br>![Read the source-linked lesson](docs/assets/tangent.png) |**02 · Check the worked solution**<br>![Check the worked solution](docs/assets/drill.png) |
|---|---|
| **03 · Take a timed mock**<br>![Take a timed mock](docs/assets/exam.png) |**04 · Export the session**<br>![Export the session](docs/assets/session.png) |

[Read the original paragraph](agent-core/examples/tangent/source.md) · [Inspect the lesson](agent-core/examples/tangent/pack.json)

## Five questions beyond calculus

Adapted from papers in [12 earlier course tests](agent-core/eval/REPORT.md). Try each before opening it. The hints are new. Open responses need human review.

<details>
<summary>C · Keep the low four bits of 0x5A and set bit 5 (counting from 0). What remains?</summary>

0x0A | 0x20 = 0x2A = 42.

</details>

<details>
<summary>Economics · A price cut or a rise in income — which shifts the demand curve?</summary>

Holding other factors fixed, a change in own price moves along the curve. Higher income shifts demand for a normal good to the right.

</details>

<details>
<summary>History · How did the Haitian Revolution connect emancipation with state building?</summary>

Choose evidence for a change in legal status and for a transfer of political power. Explain how one shaped the other.

</details>

<details>
<summary>Data structures · If traversal is sorted, why can search still be slow?</summary>

In-order traversal respects the search tree ordering. Increasing insertions without balancing can produce a chain with O(n) worst-case search.

</details>

<details>
<summary>Physics · Convert 1609 m to km. Which units cancel?</summary>

1609 m × (1 km / 1000 m) = 1.609 km.

</details>

**What was checked?** C and physics included independent calculations. The other three used human review criteria. The downloadable lessons remain calculus samples. [DSH and Antigravity test notes](docs/validation.md#field-notes)

## Install (Recommended: One-Line Global Install — Works in Every Folder)

**v1.4.1** · [Review scenarios](docs/guide.md#guided-review) · Install once globally (`~/.agents/skills/termfinale`, automatically linked for Codex / Claude Code / Cursor / DSH / Antigravity). After that, open any course folder in your agent and invoke `$termfinale` / `/termfinale` directly — no manual unzip, no folder switching, and no host flags needed. The skill asks about the material, goals and preferred explanations in stages. A clear delivery request can proceed immediately.

First install requires uv or Python 3.12 and a network connection. The installer verifies the release ZIP and skill files, attempts to supply missing PDF components, and reuses a matching healthy environment. Check any skipped host entries. A recognized course-local install is backed up when migrated. For desktop hosts with limited access, install the core first and follow the adapter instructions below.

**Other installation paths**

| Your situation | Start here | What you need |
|---|---|---|
| Just exploring | Download the [sample bundle](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-examples.zip), extract it and open `tangent/study_app.html` | No installation |
| Manual global install | Download and extract the [student ZIP](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-1.4.1.zip), then run `sh install.sh --global` (Windows: `.\install.ps1 -Global`) | uv or Python 3.12 |
| Per-course isolated install | Download and extract the student ZIP, then use Option A or Option B below to install into a dedicated course folder | uv or Python 3.12 |

**Three folders — keep them straight**

| Folder | What it is | Open it in the agent? |
|---|---|---|
| `RecallForge/` (extracted installer; the ZIP is `RecallForge-1.4.1.zip`) | Setup files and samples. Run the install command here. | No |
| `~/Calculus/` (course folder) | The skill, your course files, profile and generated lessons/exams live here. | **Yes — open this one** |
| Agent workspace | The local folder the host reads and writes. It is usually the course folder itself. | Add/select `~/Calculus/`, not the installer folder |

```text
RecallForge/              ← run the install command here
        │  install
        ▼
~/Calculus/               ← open this folder in your agent
├─ .agents/skills/termfinale/   ← installed skill
├─ my-notes.pdf / exam-scope.txt
└─ lecture.pdf / study_app.html ← files generated later
```

**Agent workspace = open/add `~/Calculus/` in the host, not `RecallForge/`.**

`~/Calculus/` is an example; use any empty folder you can find again. On macOS, `Start.command` creates a sibling folder named `我的复习`. A Git checkout starts in `agent-core/`; first-time users do not need that route.

### 1 · Pick a course folder

Use a desktop agent that can read files and run local commands. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) or **Python 3.12**. First setup downloads Python dependencies. Check pdf_ready after installation. PDF export needs Typst and an available CJK font, even for English lessons.

1. Download the **[student ZIP](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-1.4.1.zip)** from [Releases](https://github.com/Shuai-Lin2006/RecallForge/releases/tag/v1.4.1). Extract it. If you use Option B, open a terminal **in the extracted RecallForge folder**; Option A does not need a terminal. If using a source checkout, first enter `agent-core/`.
2. Choose a new, dedicated folder for the course. Avoid setting the home folder itself or an unrelated project as the target; a dedicated subfolder such as `$HOME/Calculus` is fine. Use Option A or Option B below. DSH and Claude users should choose their host option in the table first.
3. Copy a few authorized lecture files to the course folder. Open **that folder** in your agent. Start a new local session so the host can discover the skill.

**Option A — let your agent install it (recommended if you do not use a terminal).** Open the **extracted installer folder** in an agent that can run local commands, or give it the full path. Replace the bracketed path and send:

> Read README.md and the install script in this folder. Install RecallForge into the new course folder `[full path, for example ~/Calculus]`. Do not overwrite existing files or modify global agent settings. After installing, run doctor and tell me the version, pdf_ready and which folder to open next. If PDF tools are missing, use the web page first. If I use DSH or Claude Code, include the matching host option.

Your agent may ask for permission to read the installer or install dependencies; approve only what you understand, and do not give it your whole home directory or global configuration. During Option A, the agent reads the installer folder; **after installation, open the course folder**, not the installer. DSH uses `--host dsh`; Claude Code uses `--host claude`. On Windows, the install script is `install.ps1`.

**Option B — run the installer yourself.** From the extracted installer folder:

**macOS / Linux shell** (Linux installation has less field testing)

```sh
sh install.sh "$HOME/Calculus"
"$HOME/Calculus/.agents/skills/termfinale/scripts/tf" doctor
```

On macOS, opening `Start.command` also creates a sibling course folder named `我的复习`. If macOS blocks a downloaded launcher, inspect the scripts and use the shell command above. Keep system security settings enabled.

**Windows PowerShell**

```powershell
.\install.ps1 -TargetDir "$HOME\Calculus"
& "$HOME\Calculus\.agents\skills\termfinale\scripts\tf.cmd" doctor
```

If PowerShell scripts are restricted, run `python setup_skill.py "$HOME\Calculus"` with Python 3.12. A successful check reports version `1.4.1`. With `pdf_ready: false`, continue with HTML or Anki. The [bilingual field guide](docs/guide.md) covers fonts, OCR, scientific tools, updates and recovery.

### Agents

| Host | Where to open it, how to install it, how to invoke it | Last native evidence |
|---|---|---|
| OpenAI Codex | Open the **course folder** as a project. Use the default install; once the project skill is active, type `$termfinale` followed by your request in a new session. | CLI 0.177.4 · Indexed notes and generated a plan |
| Antigravity | Open the **course folder** as a local workspace. Use the default install; select `/termfinale`, and start a new session if it is missing. | Earlier course generation reported. Latest CLI 1.5.30 attempt stopped at quota after workflow access. |
| DSH NEXT | Add `--host dsh` or `-HostMode dsh` at install. Add the **course folder** as a workspace and ask to load `termfinale` in a new session. | 2.0.21-next · Indexed notes and generated a plan |
| Tencent WorkBuddy | Install the core in an accessible course workspace, then import the [small bridge ZIP](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.4.1/RecallForge-local-skill.zip) under Skills. In a new task, give the full **course folder** path and ask to load `termfinale`. | 5.12.3 · Indexed notes and generated a plan |
| Doubao Work / 豆包工作 | Install the core, then follow the [local skill setup](docs/guide.md#desktop). Use **Work → Local Computer**, specify the full **course folder** path and ask to load `termfinale`. | 2.37.12 · Indexed notes and generated a plan |
| Claude Code | Add `--host claude` or `-HostMode claude`. Open the **course folder** as a project, check for `/termfinale`, and ask to load `termfinale` in a new session. | Project alias installed. Native execution unverified. |

**Use the same check on every host.** Open the course folder, start a new local session and paste:

> Load the termfinale skill. First run doctor and tell me the version and pdf_ready. Then look at the files in this course folder, ask about any missing exam scope, and give me a first study plan. If you cannot find the skill, stop and tell me which step failed; do not pretend it loaded.

Installation is verified for first use when the agent reports the version, reads the files and starts asking about scope. A successful `doctor` run and a loaded skill confirm local commands and entry points; they do not prove that every host has tested native invocation. See the [full evidence and limits](docs/validation.md).

A recorded plan means the host loaded the skill, checked the installation, indexed a file and generated a plan. These runs predate the v1.0.0 archive. The bridge alone cannot run the toolchain. It does not contain your notes. Do not upload your course folder, virtual environment or full source package to WorkBuddy. Ordinary Doubao chat and cloud execution are outside this matrix.

**Setup stops here.** You can start studying with the next section. Typst/CJK fonts, OCR, optional extensions, CLI/MCP and recovery are reference material in the [field guide](docs/guide.md).

### 2 · Start with one request

Put 1–3 authorized files in the **course folder** (PDF, PPTX, DOCX, Markdown; text and common images also work). Open that folder, start a new local session and paste:

> $termfinale I have three evenings of 45 minutes before a closed-book calculus exam. Use only the two uploaded handouts for exam scope. Find one likely misconception about derivatives and ask a question. Wait for my answer. Point to the relevant page when you explain it.

The first session should confirm scope and level, ask a diagnostic question, then explain from your answer. It should point to the relevant page or source location. If you only get generic advice, add: “Load termfinale first and use only files in this course folder.” If you do not know the scope yet, say so and let it ask; do not invent a syllabus just to start.

**After your first answer**

> I chose `[your answer]`. Point out the concept I got wrong and cite the matching page in the handout. Then give me one new exercise that changes a single condition, without showing the answer yet.

**Change direction at any time.** Your latest explicit preferences for language, rigor, length, examples and format take priority over default teaching advice. Source checks, safety, accuracy and file contracts stay active. You can ask a question without building a full course pack.

- **Formal** — “Skip analogies. Start from the limit definition, justify cancellation and give two different proofs.”
- **Short** — “Under 100 words. State the rule, the condition I keep missing and a one-line check.”
- **Humanities** — “Compare the two primary sources. Separate direct evidence from your interpretation. Give me an essay question and withhold the rubric.”
- **Programming** — “Trace this loop by hand. Give me a minimal counterexample, then change the input. Do not run my code.”
- **Exam week** — “My circuits exam is Tuesday and statistics is Friday. I have 90 minutes per day. Show what will not fit and reserve time to review mistakes.”

### 3 · Ask for a deliverable

**You do not need the full bundle on day one.** Start with one page of source-linked explanation or one checked answer; once that works, ask for the mock, PDFs and Anki.

> Make a 30-minute mock from the cited chapters. Include one transfer problem. Put the marking guide in a separate file. Check the pack, flag every answer that needs human review and export an offline study page. If PDF tools are ready, include the four print files.

| Output | Use it for |
|---|---|
| `lecture.pdf` | Explanations, worked examples, tables and references |
| `cram.pdf` | Last review, targeted drills and their solutions |
| `exam.pdf` | Printable paper to attempt without an answer key |
| `answers.pdf` | Solutions, marks and rubric notes |
| `study_app.html` | Offline reading, drills, timed mock, recall cards and session export |
| `deck.apkg` | Import into Anki after checking the deck name and content |
| `audit.json`, `publication.json` | Local checks, sources and printed question IDs. Keep private. |

## Understand a result

A green check on a calculation cannot prove that the question faithfully represents the syllabus. Verify the original page, givens, units and scope. The tools distinguish three levels.

| Result | Meaning | Updates measured performance? |
|---|---|---|
| `verified` | A supported calculation was independently recomputed from the supplied inputs. | Yes, via `tf grade` on a real submitted answer |
| `key_checked` | The authored answer key was checked for format and used for comparison. | No |
| `manual` | A person must judge the proof, essay, reasoning or other open response. | No |

The browser gives provisional feedback and contains answer keys. Give only the exam PDF to someone sitting a closed-book mock. Export your work before closing a shared browser, moving the HTML file or updating the skill. See [grade vs. sync](docs/guide.md#feedback).

## Reproduce the tutorial

**Optional / advanced — you can skip this for normal study.** Let the agent handle it unless you want to see the underlying commands.

From the extracted folder, after the default installation above, run the following in a macOS/Linux shell. Each output path must be new. Use `tf.cmd` in PowerShell.

```sh
TF="$HOME/Calculus/.agents/skills/termfinale/scripts/tf"
E="examples/tangent"
"$TF" ingest "$E/source.md" > index.json
"$TF" plan "$E/profile.json" > plan.json
"$TF" check "$E/profile.json" "$E/pack.json" "$E/source.md" --brief
"$TF" web "$E/profile.json" "$E/pack.json" "$E/source.md" --out trial.html
```

Open `trial.html`. Try replacing `tangent` with `daoshu` for a second example. Both packs were authored in advance, so these commands work without generating new model text. For your own course, the host must create a matching profile and CoursePack. [See the JSON and tools guide](docs/guide.md#tools).

## Evidence, limitations and privacy

- **v1.1.1** adds a checked four-file study kit, question count checks, per-topic coverage and diagnostics for broken or placeholder text across CLI and MCP.
- **v1.1.0** passed 175 local tests on macOS. See [validation](docs/validation.md) for desktop Chrome offline checks and limitations.
- **v1.0.9 local checks** — 167 automated tests passed on macOS. The real high-math course produced 17 / 3 / 2 / 4-page PDFs with all 11 PDF QA checks, HTML and Anki. [Release evidence](docs/validation.md)
- **v1.0.0 local checks** — 155 automated tests passed on macOS. Both tutorial packs produced four PDFs, a web page and an Anki archive. Chrome retained a response across reload and the core recomputed it. [Release evidence](docs/validation.md)
- **What did direct chat do better?** In an early physics comparison, direct teaching won both presentation orders for depth and exercise coverage. A later two-stage workflow improved results on two selected subjects. These small model-judged comparisons do not establish student learning gains. [Historical evaluation](agent-core/eval/REPORT.md)
- **Keep control of your files.** The core works locally. Your agent may send prompts, documents or tool outputs to its provider. Only use materials you have permission to process. Keep secrets out of course folders. Code execution for student submissions is disabled by default. [Security policy](SECURITY.md)
- **Limits** — One CoursePack input is limited to 2 MiB. A source PDF selection can contain up to 300 pages. For long books use `toc` and `--pages`. OCR, complex formulas and diagrams need visual review. Scheduling and retrieval scores are heuristics. The host controls context length and retries.

[Field guide](docs/guide.md) · [Decision algorithms](agent-core/docs/algorithms.md) · [Contributing](CONTRIBUTING.md) · [Report a bug](https://github.com/Shuai-Lin2006/RecallForge/issues/new/choose) · [Third-party notices](agent-core/docs/licenses.md)

RecallForge is distributed under the [GNU Affero General Public License v3](LICENSE). Built from the TermFinale project. Independent of the named agent providers.
