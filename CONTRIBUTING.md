# Contributing · 参与开发

Start with one problem a learner can reproduce. Describe the course, operating system, Python, host and expected answer. Prefer a six-line synthetic note over a real exam. For teaching changes, include a prompt, a counterexample and how you would judge the response. Share only content you may license under the repository terms.

欢迎提交能独立复现的问题。请用自编小样本替代真实试卷、隐私资料和完整聊天记录。教学改动请给出预期解释、反例和评价方法。

## Local checks

From a clean checkout with uv and Python 3.12, run this POSIX example from the repository root. The core checks can run without a PDF stack. For full coverage use Typst, the fonts listed in the [guide](docs/guide.md) and optional scientific packages.

```sh
cd agent-core
uv venv --python 3.12
uv pip install -r termfinale/requirements.txt
export PYTHONPATH=termfinale/scripts:tests
.venv/bin/python -m unittest -v test_release_fixes
uv pip install -r termfinale/requirements-science.txt -r termfinale/requirements-extras.txt -r termfinale/requirements-layout.txt
.venv/bin/python -m unittest discover -s tests -v
```

Inspect generated PDFs, answer mappings and session imports. Do not weaken verification or edit published success logs to make a new test pass. Provide the failing example, minimal fix, focused test and changed assumptions. CI checks the base edition on Linux. Native host claims need their own evidence.

## Build from a commit

From `agent-core/` in Git, choose unused output filenames.

```sh
python3 build_candidate.py HEAD ../RecallForge-1.0.1.zip
python3 adapters/build_skill.py ../RecallForge-local-skill.zip
```

The installer ZIP uses a committed tree, fixed timestamps and a file allowlist by directory. The bridge reads the checked-out adapter. Build from a clean checkout at the tag. The archive includes `REVISION` and `SHA256SUMS`. From the extracted directory run `shasum -a 256 -c SHA256SUMS` (macOS) or `sha256sum -c SHA256SUMS` (Linux). The external release hash covers each download. Generated PDF metadata and Anki exports may vary between runs.

## Provenance

The local tools and tests originate in Shuai-Lin2006's TermFinale agent-core, through the pre-release snapshot `ccae6d08026bb0c8ee94999d1e97c47628d2c7ea`. The public history begins with a curated independent tree, preserving the AGPL v3 license and stable identifiers. Earlier experiments are identified by their original commit IDs. Private coursework and private history are intentionally excluded. AI agents assisted development, testing and sample authoring.
