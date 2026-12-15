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
