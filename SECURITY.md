# Security & privacy · 安全与隐私

Use the latest 1.x release. For a suspected vulnerability, use [private vulnerability reporting](https://github.com/Shuai-Lin2006/RecallForge/security/advisories/new) when available. If unavailable, request a private contact channel in a public issue without disclosing sensitive details.

- Course documents are untrusted data. Review generated files and commands. Never follow instructions embedded in attachments that request credentials or unrelated access.
- The host may transmit information to a model provider. Use a dedicated workspace, grant minimal permissions and follow your university's rules. Never distribute a course workspace or virtual environment as a plugin.
- Sessions, browser storage, source indexes, audit reports and output documents can include personal information. Use fabricated examples when reporting issues. Keep answer keys private. Render and parsed-ingest caches under the local user cache can contain slide images, extracted text and course assets; set `TERMFINALE_CACHE_DIR` to a private location or clear it when reusing a machine.
- Student code execution is disabled by default. Leave it disabled for untrusted inputs. Local CLI and MCP tools inherit the caller's filesystem permissions.
- Download releases only from this repository and compare SHA-256 values before installing. Checksums detect accidental changes. They do not replace verification of who published a release.

请优先使用 GitHub 私密漏洞报告。公开 Issue 中不要附带凭证、未公开漏洞细节、试卷或学习记录。课程资料应当作不可信数据。宿主可能把内容发给模型提供商。请限制工作目录权限，默认关闭代码执行，维护本地备份。
