# 1.4.2 · 课程续学、资料分科与公式显示

- 同科换任务时保留章节进度，重新选择交付方式。手动新建任务仍可清空进度。
- 兼容学段与科目之间的空格、换行和短横线。补充模电、数电、水力学、材料力学和考研政治识别。多门课程存疑时待确认。
- 分类摘要为至多 10 份待确认资料保留各 32 字以内的提示。重点检索过滤常见短省略号目录行。
- 支持两位单数字参数的 LaTeX 简写分数。PDF 自检区分排版器缺失、中文字体缺失及检测异常。
- 增加分科、进度、目录、字体与公式回归检查。

# 1.4.1 · Faster and more resilient multi-agent install & update

- Auto-select the faster reachable PyPI source (`pypi.org` vs Tsinghua mirror) with a 1.5s parallel TCP probe, and fail over on both errors and `TimeoutExpired` so mainland China installs never stall on a slow primary index.
- Add 3-attempt download retry with backoff to `install-global.sh`, `install-global.ps1`, and the README one-line curl command, plus UTF-8 console encoding on Windows PowerShell 5.1 so Agent JSON output never garbles on Chinese Windows.
- Try `cdn.jsdelivr.net` before `raw.githubusercontent.com` for SHA-256 verified open fonts with a hard 35s transfer deadline, pass `stdin=DEVNULL` to all installer subprocesses so headless GUI Agents never hang, and discover standard macOS/Windows Python 3.11–3.14 locations in non-login shells.
- Verify the v1.4 engineering diagram modules (`electronics.md`, `analog.py`, `engineering.py`, `logic_diagram.py`) in both installer integrity checks and `tf doctor`.

# 1.4.0 · Illustrated engineering lessons

- Draw circuit schematics, logic gates, truth tables, Karnaugh maps and flip-flop waveforms in PDF and offline HTML lessons.
- Calculate reactions and internal forces for supported beam loads, plot RC transients and fit two-column laboratory data.
- Flag missing illustrations, check equivalent logic expressions and keep short worked examples with their figures. No additional runtime dependencies.

# 1.3.2 · Polished Markdown menu and multi-turn handoffs

- Fixed Markdown single-newline collapse where the 01–08 menu could render as one squashed paragraph in CommonMark chat UIs (DSH NEXT, Doubao Work, WorkBuddy, Codex, Antigravity).
- Upgraded the 01–08 launcher menu to a clean Markdown card with heading, icons, bold code-pill IDs, one item per bullet line, and quick combo tips.
- Unified Markdown formatting across every subsequent handoff in `SKILL.md`, `flow.md`, `workflow.md`, `adapters/termfinale/SKILL.md`, and `journey.py` (workspace check, material-source question, filtered 01–08 options, exam-time/level/scope/style/deliver follow-ups, resume prompts, and pre-generation `① / ②` confirmation).

# 1.3.1 · Menu-first onboarding and instant menu recall

- Display the 01–08 function menu immediately after global/local installation or update (when no task is given yet) and on first `/termfinale` / `$termfinale` invocation, without scanning or parsing files upfront.
- Ask for the material source (workspace / upload now / no materials yet) after the learner selects a study or review mode, rather than before showing available modes.
- Prevent single-file uploads without a stated task from skipping the menu, full-parsing every slide, or jumping straight to asking exam deadlines; always present 2–4 matching options with their original 01–08 IDs.
- Support recalling the full 01–08 menu at any point in a conversation by saying “菜单 / 调出菜单 / 打开菜单 / 全部功能 / 开始新任务” to cleanly start the next task.

# 1.3.0 · Course library and source-based study

- Start from a folder, upload or a simple menu. Save course progress and versioned outputs in an optional local library.
- Cross-check exam scope against source locations and timed transcripts. Review worked examples, missing coverage and practice checks.
- Import SRT, VTT, BCC, course2md and local media. Link extraction is experimental. Restricted pages may need a transcript or local file.
- Use opt-in update notices, verify the archive before upgrading and keep existing backup behavior. New attachment-only instructions support hosts without local tools.

# 1.2.1 · Visual fidelity and export speed

- Match evidence to individual images on crowded pages, respect picture-local Office crops and rotation, normalize phone photos and prevent lecture captions from appearing in exam figures.
- Check PDF raster margins, add private page sheets via export --preview, and improve graph spacing, label wrapping and plot validation.
- Compile independent PDF volumes with at most two workers, share the input hashes and retain per-volume checks on cache hits. The v1.2.0 handbook remains applicable and is unchanged.

# 1.2.0 · 2026-12-16

- Add topic-level visual requirements, reviewed source images, short process diagrams, visual coverage and subject-specific guidance. Both sample courses include a tangent plot.
- Preserve PDF crops in offline HTML. Add an offline figure viewer and correct signed bars, tangent clipping and crowded flows.
- Reuse extraction when writing source images, and cache parsed numeric expressions across samples. Existing course packs default to automatic visuals. Use visual_mode manual for explicit figures only.

# 1.1.2 · 2026-12-16

- Ask one question at a time and offer a choice of review goals before summarizing files.

# 1.1.1 · 2026-12-16

- Deliver the lecture, exam, answers and offline page in one validated export with `--study-kit` or MCP `study_kit=true`. Check the delivery list for file paths and sizes.
- Verify requested exam and drill counts before publishing. Report examples and questions by topic.
- Detect replacement glyphs, common decoding damage, placeholders and generic-only paragraphs. Repeated and unusually short sections prompt review. Semantic accuracy still requires the author to verify the sources and solutions.
- Retain confirmed preferences and pending deliverables through the guided intake.

# 1.1.0 · 2026-12-16

- Installation checks the skill manifest and core pins, attempts offline dependency reuse, bounds network retries and repairs missing files on upgrade. If needed, it tries a private Typst wheel and a verified Noto font.
- Guided intake now follows the learner's answers and retains the requested outputs. CoursePack 2.0 accepts lessons without an exam. Select PDF volumes with `--pdf`. Empty exam exports fail explicitly.
- Fixed paragraph display math, coefficients next to variable products, absolute-value fractions and overly broad math fallback. System CJK fonts use consistent detection in audit and rendering.
- Offline reading works without JavaScript. Narrow layouts, empty modules, Chinese notes, Windows JSON encoding, stale local entries and cache validation have regression coverage or manual checks.

# 1.0.9 · 2026-12-16

- **Formula reliability**: matrix/aligned/cases environments; deterministic original-image fallback via explicit `asset_id` or `source_unit`; pre-export preflight and precise failure; image fallback now works in PDF, HTML and Anki. Unsupported nested/complex expressions remain explicit fallbacks, not silent guesses.
- **Performance without quality loss**: local SHA-256 ingest/render caches, per-document Typst PDF cache with PDF QA retained, direct `tf export --brief`, and faster lossless PNG normalization. The real course remains 17 / 3 / 2 / 4 pages with all 11 PDF QA checks.
- **Verification and documentation**: formula/matrix/fallback/cache regression tests; chapter checkpoint protocol; explicit limits for automatic MathType OLE matching and nested matrices.

# 1.0.8 · 2026-12-15

- **Fixed: Agent only chatted and never produced files.** Once a learner picks a lecture, practice or mock exam (or says "make it into materials"), the skill now treats it as an explicit delivery request: write `pack.json`, run `tf check` + `tf export`/`tf web`, and report the `lecture.pdf` / `exam.pdf` / `answers.pdf` / `study_app.html` paths instead of ending after a chat explanation. Chat-only still works when the learner asks for it.
- Prompt handbook PDF re-typeset as plain text (no dense cards).

# 1.0.7 · 2026-12-15

- **10× faster installs in GUI Agents (DSH / Codex / Antigravity / WorkBuddy) & automatic China PyPI mirror acceleration**:
  - `install.sh`, `install.ps1`, `install-global.sh`, and `setup_skill.py` now automatically prepend common user bin directories (`~/.local/bin`, `~/.cargo/bin`, `/opt/homebrew/bin`) so desktop Agents launching non-login shells always detect `uv` instead of falling back to slow sequential `pip`.
  - Prefer existing local Python ≥ 3.11 before falling back to `uv run --python 3.12`, eliminating needless 40 MB standalone CPython downloads from GitHub on machines that already have Python installed.
  - Added automatic TCP-latency PyPI mirror selection (`pypi.org` vs `pypi.tuna.tsinghua.edu.cn`) + automatic fallback retry on install failure, with zero manual environment variables required.
  - Added `curl` connect timeout & retries in `install-global.sh` for resilient downloads.

# 1.0.6 · 2026-12-15

- **Automatic migration of legacy project-local installs during global upgrade**: When running `install-global.sh` / `install-global.ps1` or `setup_skill.py --global --upgrade` inside an existing course folder that previously had an older local `.agents/skills/termfinale` (or `.claude`/`.cursor`/`.dsh`/`.codex` alias), the installer now automatically migrates and backs up the old local skill into `.termfinale/migrated-to-global-*` (preserving any downloaded fonts and never touching course files or `profile.json`), guaranteeing every new and existing user runs the latest global version immediately with a single sentence.

# 1.0.5 · 2026-12-15

- **One-line zero-friction global install (`--global` + `install-global.sh` / `install-global.ps1`)**:
  - Added `--global` (`-Global` on Windows) to `setup_skill.py` / `install.sh` / `install.ps1`, installing once to `~/.agents/skills/termfinale` and automatically linking Codex (`~/.codex/skills`), Claude Code (`~/.claude/skills`), Cursor (`~/.cursor/skills`), DSH NEXT (`~/.dsh/skills`), and Antigravity (`~/.gemini/config/skills` & `~/.gemini/antigravity/skills`). No more per-course re-installs, folder switching, or manual `--host` flags.
  - Added SHA-256 verified repo-root online installers (`install-global.sh` for macOS/Linux, `install-global.ps1` for Windows PowerShell) so learners can install in a single line or a single sentence to their Agent.
  - Updated desktop bridge (`adapters/termfinale/SKILL.md`) to automatically fall back to global `~/.agents/skills/termfinale` when not installed in the current course folder.
- **Always-customize guided intake before generating study materials**: Strengthened `SKILL.md` / `workflow.md` / desktop bridge instructions so whenever a learner starts revising or drops course files without specifying exam time, level/weaknesses, or preferred style/format, the agent asks one crisp 4-point intake round first before generating files.

# 1.0.4 · 2026-12-15

- **Overhauled offline web workbench (`study_app.html`) — zero garbled formulas & complete layout**:
  - Replaced crude plain-text math with browser-native, zero-CDN, XSS-safe rich HTML math (`render_rich_html`): real stacked fractions, `<sup>`/`<sub>` scripts, radicals, overlines, `\begin{cases}`, `\text{中文}`, and Markdown `**bold**`/`code`, with zero raw LaTeX escapes.
  - Fixed flashcard backs (`drill`/`exam` cards), question `trap` hints, and verified `answer` displays previously bypassing math formatting.
  - Fixed default tab opening on「① 课程讲义」(instead of jumping to an empty locked exam cover or crashing on empty questions), added chapter TOC quick-jump chips, distinct editorial cards (`concept`/`formula`/`pattern`/`error_clinic`/`example`), responsive scroll wrappers, generous diagram/SVG heights (`540px` + padded `viewBox`), and removed sticky exam-bar overlap.
- **Clearer onboarding UI inside `study_app.html`**: Added numbered 5-step navigation tabs with live counts, a collapsible 4-step study roadmap card with one-click jump buttons, an explicit exam cover card, and "Next Step →" progression buttons at the bottom of every tab.

# 1.0.3 · 2026-12-15

- **Clearer guided onboarding**: Updated Codex `openai.yaml` default prompt and unified `SKILL.md` / `workflow.md` / desktop bridge guidance so invoking the skill proactively asks a crisp 4-point intake, invites the learner's own desired-effect prompt, and steps cleanly from diagnosis to lecture notes, practice, and mock exams.
- **Fixed formula garbling in PDF & Web/Anki**: `to_typst_math` now parses `\[...\]`, `\(...\)`, `\;`, `\left.`/`\right.`, and norm delimiters cleanly; `clean_math_for_plain_display` lowers LaTeX spacing escapes (`\,`, `\;`, `\:`, `\!`, `\ `, `\quad`, `\qquad`), `\mathbb{...}`, `\mathrm{...}`, `\text{...}`, and common math symbols so offline HTML and Anki never show raw LaTeX escapes.
- **Cross-platform CJK font compatibility**: `publish.py` prefers SIL OFL 1.1 font pairs (and single open-license CJK fonts), and automatically falls back to built-in OS CJK fonts (macOS `PingFang SC`/`Songti SC`, Windows `Microsoft YaHei`/`SimSun`, Linux `WenQuanYi`) for immediate local PDF export with full glyph-completeness checks (`glyphs.py`).
- **Smoother installation & dependency diagnostics**: Added jsDelivr CDN mirror fallback for `--with-fonts` (same SHA-256 verification), `--prefer-binary` for pip fallback, `--with-all` font inclusion, `py -3` launcher detection in `install.ps1`, and clearer `core_ready` / `active_fonts` / `font_source` / `install_hints` in `tf doctor`.

# 1.0.2 · 2026-12-14

Guidance for unsure learners, urgent exams, multiple courses, missing progress, conflicting sources, interrupted exports and follow-up practice. Clear requests still go straight to the task. No changes to stored course data or scoring. [Examples](docs/guide.md#guided-review)

# 1.0.1 · 2026-12-14

Ask for missing study goals before acting on a vague start. Continue clear tasks directly. Request a format before file delivery when unspecified. This is host guidance, not a CLI lock.

# 1.0.0 · 2026-12-14

First independent public release of **RecallForge**, built on TermFinale.

- Learner preferences take priority for language, rigor, depth, length and deliverables. Accuracy, source checks and safety stay active.
- Source-linked CoursePack 2.0 lessons, prerequisite-aware planning, explicit recall ratings, timed practice, four PDF outputs, HTML and Anki.
- Superscripts and subscripts remain distinct during citation checks. Failed imports preserve diagnostics and signal failure through both CLI and MCP.
- Two self-contained tutorials, bilingual guides, a separate desktop bridge, and a reproducible source installer.

[Validation scope](docs/validation.md) · [Installation guide](docs/guide.md)
