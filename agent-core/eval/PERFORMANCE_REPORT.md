# RecallForge v1.0.8 performance and formula-rendering audit

Date: 2026-12-15
Baseline: `46da0f1` (v1.0.8 plus the formula-conversion fix)
Work branch: `perf/recallforge-1.0.8`
Backup branch: `backup/recallforge-v1.0.8`
No changes were made to `main` or any public release.

## 1. Bottleneck report

Measured on the real `高数测试.pptx` / `gaoshu/pack.json` course used in the reported failure,
with Python 3.12.16 on macOS.

| Stage | Baseline observation |
|---|---|
| `tf check` | 13.0 s (`ms: 13010`), including ingestion and audit |
| `tf export` | 16.3 s (`ms: 16324`) |
| PPTX slide rendering | ~10.7 s under cProfile: LibreOffice conversion + 26 page renders |
| Image normalization | ~8.7 s in the same profile: 197 images, `optimize=True` PNG encoding |
| PDF QA | ~8.5 s for four PDFs |
| Typst compilation | ~5.2 s for four PDFs |
| check + export workflow | 29.3 s per pass, because parsing/rendering is repeated |
| model/Agent context | Full `tf check` output 180 KB; `--brief` output 6.9 KB; `tf export --brief` 9.6 KB |

The real source of the reported "slow generation" was not one slow formula pass: failed formula
conversion made `tf export` abort after about 15 s, and the Agent repeated the whole export 5-6
times. The deterministic local work is dominated by PPTX native-shape rendering, image
normalization and PDF QA, not by LaTeX conversion (which is comparatively small).

## 2. Implemented changes

### Local SHA-256 cache for parsed sources

`termfinale/assets.py`
- Added a local cache root (`platformdirs` user cache, override with `TERMFINALE_CACHE_DIR`).
- Added per-slide SHA-256/scale/schema cache for PowerPoint native-shape rendering. A second
  check/export reuses the rendered slides without invoking LibreOffice.
- Added per-page cache for PDF page rasterization (scanned pages); explicit assets directories
  remain uncached to preserve their file lifecycle.

`termfinale/documents.py`
- Added a full ingest-result cache keyed by source SHA-256, filenames, page range, OCR/layout/
  native-shape flags, regions JSON, package version, ingest schema version and optional tool
  availability. It stores the ledger plus extracted asset blobs locally.
- Cache entries validate asset SHA-256 before reuse. Changed sources or options miss the cache.
- `--assets-dir` calls bypass this cache; missing layout/Java dependencies bypass it so the
  existing actionable dependency error is not hidden.

### Faster lossless image normalization

`termfinale/assets.py`
- PNG export uses a fixed moderate lossless compression level instead of `optimize=True` trial
  compressions. Pixel content and dimensions are unchanged; encoded asset sizes may increase
  slightly. Asset hashes change as a result, so cache schema was bumped.

### Agent workflow and token reduction

- `termfinale/SKILL.md`, `termfinale/references/workflow.md`, `adapters/termfinale/SKILL.md`:
  - When delivering, call `tf export` directly (it already runs the same checks); do not run
    `tf check` and then `tf export` back-to-back.
  - Prefer `--brief`; do not paste full ledgers/audit/publication JSON into context.
  - Keep chapter-by-chapter authoring/merge for long courses.
- `SECURITY.md` documents that local parse/render caches may contain extracted text and course
  assets, and how to relocate them.

## 3. Performance results

The actual course package was exported twice: once with a fresh cache directory, once warm.
Output remained four PDFs (17-pages lecture, 3-page exam, 2-page answers, 4-page cram), HTML and
Anki.

| Run | Baseline | After |
|---|---:|---:|
| `tf check --brief`, cold | 13.0 s | 6.4 s |
| `tf check --brief`, warm | 13.0 s | 0.27 s |
| `tf export --all-outputs --brief`, cold | 16.3 s | 9.8–10.4 s |
| `tf export --all-outputs --brief`, warm | 16.3 s | 3.1 s |

Cache size for this deck: about 36 MB (26 slide render PNGs, 171 course images, ledgers and
compiled PDFs). `TERMFINALE_CACHE_DIR` can move it; it is local-only and contains course data.
The Typst per-document cache currently reuses exam/answers/cram PDFs; the lecture document still
recompiles because two Chinese-text formulas use the deterministic text fallback, whose warning
must be emitted on every export. This is deliberate: a fallback PDF is not silently cached.

### Context/token proxy

The measured JSON output is a proxy, not a host token count:

- Full `tf check`: ~180 KB
- `tf check --brief`: ~6.9 KB (about 26x smaller)
- `tf export --brief`: ~9.6 KB

The workflow change removes a second full check output and the repeated parse/render cycle.
Actual host token accounting was not instrumented and is not claimed.

## 4. Formula and quality regression

- Existing MathJax/LaTeX-safe conversion plus the preceding prime/long-formula/operatorname
  fixes are retained and tested.
- Added safe matrix/aligned/cases environments (`pmatrix`, `bmatrix`, `vmatrix`, `aligned`,
  `cases`, etc.) for Typst PDF and browser HTML; nested environments remain an explicit fallback.
- `MathFormulaBlock` now supports explicit original-image fallback via `asset_id` or
  `source_unit`. `source_unit` is resolved by the ledger object's own asset relationship, never
  by adjacent position; missing units, units without assets and unknown assets are rejected.
  If conversion fails and the asset is valid, the PDF renders the original image instead of
  dropping the formula.
- `tf check` now reports a preflight warning for every formula block that cannot be converted
  (or that will use the image fallback); `publish` raises a precise error before Typst if an
  unconvertible formula has neither an image fallback nor a valid asset. Export still performs the full inherited PDF QA.
- The actual course still produces 17/3/2/4 pages; all four PDFs pass the existing 11 checks.
- PDF text has no residual `\`, `$`, `(cid:` or replacement glyphs.
- Formula text fallback still occurs only for the two Chinese-text formulas in this fixture
  (`\text{右边导数}`, `\text{对边}`/`\text{邻边}`); they render as readable text, not raw LaTeX.
- No content, drills, exam items, source references, quality checks or output formats were
  removed.

## 5. Tests

`PYTHONPATH=termfinale/scripts:tests ... python -m unittest discover -s tests -v`

Result: 167 tests, all passed (about 48 seconds). New tests cover:
- PPTX slide cache hit skips LibreOffice on the second call.
- Changing the deck misses the cache.
- Ingest cache returns the same ledger and asset bytes without invoking the parser.
- Changing a source invalidates the ingest cache.
- A second export skips Typst compilation for cached PDFs while still running PDF QA.
- Matrix and aligned environment conversion.
- Formula preflight warnings before export.

Additional integration validation on the real course:
- `tf export --all-outputs --brief` succeeds.
- Four PDFs, HTML and Anki are produced.
- All PDF QA checks pass.

## 6. Remaining limitations

1. Full chapter-level *teaching content* incrementality is not implemented; the cache covers
   deterministic parsing, indexing, assets, rendered pages and validated PDFs, not model-generated
   lessons. Chapter packs and merge-packs remain the safe content mechanism.
2. Typst caching is per-document but only for stable documents. The lecture document with a
   formula-fallback warning is intentionally recompiled so warnings are never suppressed.
3. Nested matrix environments and some complex formula macros remain unsupported; they use the
   existing safe fallback. Matrix/aligned formulas are rendered in PDF and HTML and represented as
   plain bracketed rows for Anki/plain-display; nested environments still need a safe renderer.
4. The formula image fallback requires an explicit `asset_id` or `source_unit`; automatic
   MathType-object/image association from geometry is not implemented. Preflight is a warning,
   while publish blocks export when an unconvertible formula has no valid fallback.
5. Cache schema versions are constants and must be bumped when parser/normalizer/Typst/QA
   semantics change.
6. Exact model token consumption cannot be measured from this CLI; JSON-size reduction is
   reported only as a proxy.
7. No public main push or release was performed. `main` remains at `46da0f1`.
