// TermFinale Editorial Design Tokens (Publication-Grade Print System)
// Calibrated specifically for mixed CJK (Source Han Serif/Sans SC) + Latin (Libertinus Serif)
// + Mathematics (New Computer Modern Math) on A4 laser/offset print.
//
// Core principle: CJK full-em square glyphs occupy ~90% of the em box (vs ~50% Latin x-height),
// so comfortable reading requires 1.72x–1.85x line pitch (Typst leading 0.74em–0.86em).

// Cross-platform open-license font stack (publish.py substitutes only within SIL OFL 1.1 whitelist)
#let serif-font = ("Libertinus Serif", "Source Han Serif SC")
#let sans-font = ("Source Han Sans SC",)
#let math-font = "New Computer Modern Math"
#let mono-font = "DejaVu Sans Mono"

// Restrained print-safe ink palette (100% legible in pure B&W laser printing)
#let ink = rgb("141414")
#let ink-secondary = rgb("3c3c3c")
#let ink-muted = rgb("5e5e5e")
#let ink-faint = rgb("7a7a7a")

#let rule-heavy = rgb("1e1e1e")
#let rule-medium = rgb("6e6e6e")
#let rule-hairline = rgb("c8c8c8")
#let rule-guide = rgb("b8b8b8")

// Document-specific restrained editorial accents (used sparingly, never as loud blocks)
#let book-navy = rgb("1b365d")
#let key-crimson = rgb("7a1c1c")
#let cram-slate = rgb("2b3d4f")

#let tint-ivory = rgb("f7f7f4")
#let tint-cool = rgb("f5f6f8")

// Editorial type scale & CJK-calibrated leading
#let size-book-body = 10.5pt     // Chinese 五号 (standard university textbook)
#let lead-book-body = 0.84em     // ~19.3pt line pitch for effortless CJK reading

#let size-exam-body = 10.5pt     // Standard exam paper body
#let lead-exam-body = 0.78em

#let size-key-body = 10pt        // Grading key body
#let lead-key-body = 0.78em

#let size-cram-body = 9.5pt      // High-density study booklet (never crushed)
#let lead-cram-body = 0.74em     // Generous enough for superscripts & fractions
