# Third-Party Dependencies, Fonts, External Adapters & Benchmark Licenses

All packages in `termfinale/requirements.txt` are pinned to exact versions. No model SDKs, cloud APIs, or proprietary font files are bundled.

## 1. Python Runtime Dependencies (original 19 pins)

| Package | Version | License | Purpose |
|---|---:|---|---|
| `pydantic` | 2.14.4 | MIT | Schema contracts & strict validation |
| `pydantic-core` | 2.50.5 | MIT | Rust validation core for Pydantic |
| `annotated-types` | 0.8.0 | MIT | Pydantic type constraints |
| `typing-extensions` | 4.16.0 | PSF-2.0 | Typing backports |
| `typing-inspection` | 0.4.5 | MIT | Runtime typing introspection |
| `sympy` | 1.14.0 | BSD-3-Clause | Deterministic calculus, algebra & linear algebra verifiers |
| `mpmath` | 1.3.0 | BSD-3-Clause | Arbitrary-precision math backend for SymPy |
| `pdfplumber` | 0.11.11 | MIT | PDF text, line & table extraction |
| `pdfminer-six` | 20260107 | MIT | PDF layout parser for pdfplumber |
| `pypdfium2` | 5.15.2 | Apache-2.0 / BSD-3-Clause | PDF page rendering, region crops & PDF QA visual rasterization |
| `pillow` | 13.0.0 | MIT-CMU | Image normalization (PNG) & thumbnail contact sheets |
| `python-pptx` | 1.0.2 | MIT | PowerPoint slide text, table & picture parsing |
| `python-docx` | 1.2.0 | MIT | Word paragraph, table & embedded image parsing |
| `lxml` | 6.2.1 | BSD-3-Clause | XML/OOXML parser for Office files |
| `xlsxwriter` | 3.3.5 | BSD-2-Clause | Transitive dependency of python-pptx |
| `cryptography` | 51.0.1 | Apache-2.0 / BSD-3-Clause | Transitive dependency of pdfminer-six |
| `cffi` | 2.1.1 | MIT-0 | Transitive dependency of cryptography |
| `pycparser` | 3.12 | BSD-3-Clause | Transitive dependency of cffi |
| `charset-normalizer` | 3.5.3 | MIT | Character encoding detection |

## 2. Typesetting Engine & Open-License Fonts

| Component | License | Role |
|---|---|---|
| **typst-py** (0.15.2) | Apache-2.0 | Installed as a private wheel when the CLI is missing |
| **Typst** (tested 0.15.1) | Apache-2.0 | Deterministic PDF compilation engine |
| **Source Han Serif SC / Source Han Sans SC** (or **Noto Serif / Sans CJK SC**) | SIL OFL 1.1 | Required cross-platform open-license CJK body & heading fonts |
| **Libertinus Serif / New Computer Modern Math / DejaVu Sans Mono** | SIL OFL 1.1 / GUST / Bitstream Vera | Embedded in Typst for Latin text, math formulas & monospace code |

## 3. Optional System Adapters

| External Tool | License | Role & Fallback |
|---|---|---|
| **LibreOffice (`soffice`)** | MPL-2.0 | Optional headless rendering of PPTX native vector/grouped diagrams; gracefully degrades with warning when absent |
| **Tesseract OCR (`tesseract`)** | Apache-2.0 | Optional local OCR for scanned PDFs (`--ocr`); output is explicitly marked `ocr_unverified` |

## 4. RecallForge distribution

RecallForge code follows the repository GNU AGPL v3 LICENSE. The installer downloads dependencies separately. No runtime, font files, uv, Codex, model or course PDF is embedded in the software ZIP. The table lists primary package declarations, not a redistribution clearance for bundled wheels. PDFium and its third-party components have additional notices distributed by pypdfium2. uv is optional (MIT OR Apache-2.0).

The included tutorials use synthetic classroom notes. Third-party lecture PDFs and evaluation corpora are excluded. The original TermFinale project and this distribution retain the same AGPL v3 license. The stable Skill identifier, package namespace and Anki model identifier remain `termfinale` or TermFinale for compatibility.

## 5. Development additions after RC2

Graph validation uses [Python graphlib](https://docs.python.org/3/library/graphlib.html) and retrieval uses the standard sqlite3 binding under the [Python distribution terms](https://docs.python.org/3/license.html). [SQLite](https://www.sqlite.org/copyright.html) is public domain. [FTS5](https://www.sqlite.org/fts5.html) is used when compiled into the local runtime. No extension is downloaded or loaded. The fallback is substring search. Selected PDF regions reuse pypdfium2 and Pillow. A source crop retains its source's rights constraints.

Additional pinned Python runtime dependencies in `termfinale/requirements.txt` (total 32 packages):

| Package | Version | License | Purpose |
|---|---:|---|---|
| fonttools | 4.69.1 | MIT | Read embedded CFF and TrueType subsets during PDF inspection |
| `fsrs` | 6.3.4 | MIT | Explicit student recall scheduling (`memory.py`, `tf review`) |
| `Pint` | 0.25.2 | BSD-3-Clause | Multiplicative unit parsing and input-to-output dimensional propagation (`quantities.py`) |
| `flexcache` | 0.3 | BSD-3-Clause | Transitive dependency of Pint |
| `flexparser` | 0.4 | BSD-3-Clause | Transitive dependency of Pint |
| `platformdirs` | 4.14.10 | MIT | Transitive dependency of Pint |
| `schemdraw` | 0.23 | MIT | Constrained circuit SVG generation embedded into Typst PDFs (`circuits.py`, 5 topologies) |
| `networkx` | 3.6.1 | BSD-3-Clause | Min-cost flow blueprint assignment (`assessment.py`) |
| `genanki` | 0.13.1 | MIT | Anki `.apkg` deck export (`anki_export.py`, `tf anki`) |
| `chevron` / `frozendict` / `pyyaml` / `cached-property` | 0.14.0 / 2.5.1 / 6.0.4 / 2.0.1 | MIT / LGPL-3.0 / MIT / BSD | Transitive dependencies of `genanki` |

Optional scientific verification & hybrid retrieval (`termfinale/requirements-science.txt`, installed with `--with-science` or `--with-all`, requires Python 3.12+):

| Package | Version | License | Purpose |
|---|---:|---|---|
| `z3-solver` | 5.5.0.0 | MIT | Propositional logic & SMT proof verifier (`logic_smt`) |
| `scipy` | 1.18.1 | BSD-3-Clause | Hypothesis testing, OLS regression, Normal CDF/PPF & definite numerical integration (`scipy_stats`) |
| `numpy` | 2.5.5 | BSD-3-Clause | Array backend for SciPy and BM25S |
| `bm25s` | 0.3.17 | MIT | Sparse BM25 ranking fused with SQLite FTS5 via Reciprocal Rank Fusion (`retrieval.py`) |

Optional domain & multimodal extras (`termfinale/requirements-extras.txt`, installed with `--with-extras` or `--with-all`, requires Python 3.12+):

| Package | Version | License | Purpose |
|---|---:|---|---|
| `rdkit` | 2026.9.3 | BSD-3-Clause | Organic chemistry SMILES/isomer/chiral/SMARTS verifier & 2D vector SVG renderer (`chem_rdkit.py`, `organic_chem`) |
| `model2vec` | 0.13.0 | MIT | Ultra-fast CPU static dense embeddings for optional ranked retrieval with a supplied local model (`retrieval.py`) |
| `rapid-latex-ocr` | 0.0.6 | Apache-2.0 | CPU ONNX mathematical formula OCR for scanned PDFs/slides (`math_ocr.py`, `tf math-ocr`) |

Optional layout enrichment (`termfinale/requirements-layout.txt`, installed only with `--with-layout` or `--with-all`):

| Component | Version / Requirement | License | Purpose & Fallback |
|---|---|---|---|
| `opendataloader-pdf` | 2.6.0 | Apache-2.0 | Optional local PDF layout/table/heading enrichment (`--layout`); native `pdfplumber` remains authoritative |
| **Java Runtime (`java`)** | Java 11+ | Runtime-dependent (e.g. OpenJDK GPL-2.0 w/ CPE) | Required by `opendataloader-pdf` when `--layout` is passed; omitted unless `--layout` is requested |

OpenDataLoader includes a Java archive. Keep the wheel’s LICENSE, NOTICE, THIRD_PARTY licenses and notices with any future redistribution, including the upstream veraPDF MPL option and PDFBox notices. Java, downloaded weights and fonts have separate terms. No weights or runtime wheels are in this candidate.
