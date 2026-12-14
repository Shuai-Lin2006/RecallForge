<p align="center"><img src="docs/assets/recallforge.svg" alt="RecallForge — Notes / Practice / Recall" width="100%"></p>

<h3 align="center">Study with your AI agent. Trace a claim, check an answer and pick up tomorrow.</h3>

<p align="center">
  <a href="README.zh-CN.md"><b>简体中文</b></a> · <a href="https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.0.2/RecallForge-1.0.2.zip"><b>Download v1.0.2</b></a> · <a href="https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.0.2/RecallForge-examples.zip">Try the samples</a> · <a href="#install">Install</a> · <a href="docs/validation.md">Test records</a>
</p>
<p align="center"><a href="#agents">Codex · Antigravity · DSH NEXT · WorkBuddy · Doubao Work</a> &nbsp; | &nbsp; <a href="LICENSE">AGPL v3</a> &nbsp; | &nbsp; <a href=".github/workflows/check.yml">Python 3.12</a></p>

**RecallForge** is an open-source study skill for your course folder. It grew out of TermFinale and keeps the `termfinale` skill name and `tf` command for compatibility.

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

**Just exploring?** Download the [sample bundle](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.0.2/RecallForge-examples.zip), extract it and open `tangent/study_app.html`. No install or agent needed. Choose **专项练习** (practice), enter `-6` for the first question and click **核对答案** (check). The Chinese `daoshu` folder has a longer lesson on the same concept.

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

## Install

**v1.0.2** · [Review scenarios](docs/guide.md#guided-review) · Try “Start” after loading the skill. It should ask about missing goals before generating files. To upgrade, run the new installer in the same course with the same options plus `--upgrade` (PowerShell `-Upgrade`), then open a fresh session.

No separate RecallForge account or API key is required. Your agent’s permissions, fees and usage limits still apply.

### 1 · Pick a course folder

Use a desktop agent that can read files and run local commands. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) or **Python 3.12**. First setup downloads Python dependencies. Start with HTML. PDF export additionally needs [Typst](https://github.com/typst/typst/releases) and a matching CJK font pair, even for English lessons.

1. Download the **[student ZIP](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.0.2/RecallForge-1.0.2.zip)** from [Releases](https://github.com/Shuai-Lin2006/RecallForge/releases/tag/v1.0.2). Extract it. Open a terminal **in the extracted RecallForge folder**. If using a source checkout, first enter `agent-core/`.
2. Choose a new, dedicated folder for the course. Avoid installing in your home directory or an unrelated project. Run one of the commands below. DSH and Claude users should choose their host option in the table first.
3. Copy a few authorized lecture files to the course folder. Open **that folder** in your agent. Start a new local session so the host can discover the skill.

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

If PowerShell scripts are restricted, run `python setup_skill.py "$HOME\Calculus"` with Python 3.12. A successful check reports version `1.0.2`. With `pdf_ready: false`, continue with HTML or Anki. The [bilingual field guide](docs/guide.md) covers fonts, OCR, scientific tools, updates and recovery.

### Agents

| Host | Set up and invoke | Last native evidence |
|---|---|---|
| OpenAI Codex | Default install. Open the course and type `$termfinale` followed by your request. | CLI 0.177.4 · Indexed notes and generated a plan |
| Antigravity | Default install. Select `/termfinale` in the local workspace. | Earlier course generation reported. Latest CLI 1.5.30 attempt stopped at quota after workflow access. |
| DSH NEXT | Add `--host dsh` or `-HostMode dsh` at install. Add the course as a workspace and ask to load `termfinale`. | 2.0.21-next · Indexed notes and generated a plan |
| Tencent WorkBuddy | Default install in an accessible workspace. Import the [small bridge ZIP](https://github.com/Shuai-Lin2006/RecallForge/releases/download/v1.0.2/RecallForge-local-skill.zip) under Skills. Give the task the full local course path. | 5.12.3 · Indexed notes and generated a plan |
| Doubao Work / 豆包工作 | Default install plus [local skill setup](docs/guide.md#desktop). Use **Work → Local Computer** and specify the course folder. | 2.37.12 · Indexed notes and generated a plan |
| Claude Code | Add `--host claude` or `-HostMode claude`. Check for `/termfinale`. | Project alias installed. Native execution unverified. |

A recorded plan means the host loaded the skill, checked the installation, indexed a file and generated a plan. These runs predate the v1.0.0 archive. [Exact evidence and limits](docs/validation.md). The bridge alone cannot run the toolchain. It does not contain your notes. Ordinary Doubao chat and cloud execution are outside this matrix.

### 2 · Start with one request

> $termfinale I have three evenings of 45 minutes before a closed-book calculus exam. Use only the two uploaded handouts for exam scope. Find one likely misconception about derivatives and ask a question. Wait for my answer. Point to the relevant page when you explain it.

**Change direction at any time.** Your latest explicit preferences for language, rigor, length, examples and format take priority over default teaching advice. Source checks, safety, accuracy and file contracts stay active. You can ask a question without building a full course pack.

- **Formal** — “Skip analogies. Start from the limit definition, justify cancellation and give two different proofs.”
- **Short** — “Under 100 words. State the rule, the condition I keep missing and a one-line check.”
- **Humanities** — “Compare the two primary sources. Separate direct evidence from your interpretation. Give me an essay question and withhold the rubric.”
- **Programming** — “Trace this loop by hand. Give me a minimal counterexample, then change the input. Do not run my code.”
- **Exam week** — “My circuits exam is Tuesday and statistics is Friday. I have 90 minutes per day. Show what will not fit and reserve time to review mistakes.”

### 3 · Ask for a deliverable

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

- **v1.0.0 local checks** — 155 automated tests passed on macOS. Both tutorial packs produced four PDFs, a web page and an Anki archive. Chrome retained a response across reload and the core recomputed it. [Release evidence](docs/validation.md)
- **What did direct chat do better?** In an early physics comparison, direct teaching won both presentation orders for depth and exercise coverage. A later two-stage workflow improved results on two selected subjects. These small model-judged comparisons do not establish student learning gains. [Historical evaluation](agent-core/eval/REPORT.md)
- **Keep control of your files.** The core works locally. Your agent may send prompts, documents or tool outputs to its provider. Only use materials you have permission to process. Keep secrets out of course folders. Code execution for student submissions is disabled by default. [Security policy](SECURITY.md)
- **Limits** — One CoursePack input is limited to 2 MiB. A source PDF selection can contain up to 300 pages. For long books use `toc` and `--pages`. OCR, complex formulas and diagrams need visual review. Scheduling and retrieval scores are heuristics. The host controls context length and retries.

[Field guide](docs/guide.md) · [Decision algorithms](agent-core/docs/algorithms.md) · [Contributing](CONTRIBUTING.md) · [Report a bug](https://github.com/Shuai-Lin2006/RecallForge/issues/new/choose) · [Third-party notices](agent-core/docs/licenses.md)

RecallForge is distributed under the [GNU Affero General Public License v3](LICENSE). Built from the TermFinale project. Independent of the named agent providers.
