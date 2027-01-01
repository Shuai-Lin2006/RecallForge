"""Safe, bounded translator from plain-text & LaTeX math notation to Typst math mode.

Strictly whitelists mathematical symbols, LaTeX math commands, identifiers, operators,
and standard function names so model-authored formulas (both standalone FormulaBlocks
and inline `$...$` math spans in prose/rubrics) render in
New Computer Modern Math with true stacked fractions, limits, integrals, radicals,
sets, and Greek glyphs — while preventing any Typst code injection and gracefully
falling back to plain text for prose.
"""

from __future__ import annotations

import html as _html
import re
from typing import Literal

# Reject any CJK characters, double quotes, hash directives, backticks, semicolons, or control chars.
# Note: single quote `'` is permitted as the standard mathematical prime operator (e.g. f'(x)).
_FORBIDDEN_POST_RE = re.compile(r"[\u3400-\u9fff#\"`\\;\x00-\x1f]")
_ALLOWED_POST_RE = re.compile(
    r"^[A-Za-z0-9_^{}()\[\]+\-*/=.,:<>|!' \t"
    r"−×·÷±∓≤≥≠≈≡∝∞∫∮∑∏√∂∇∈∉⊂⊆∪∩∀∃→←↔⇒⇔¬∧∨⊕°′…"
    r"ℝℕℤℚℂ∅∘⊥∥∠⋯"
    r"αβγδεζηθικλμνξπρστυφχψωΑΒΓΔΕΖΗΘΙΚΛΜΝΞΠΡΣΤΥΦΧΨΩ]+$"
)

_UNICODE_MAP = {
    "−": "-",
    "×": " times ",
    "·": " dot ",
    "÷": " div ",
    "±": " plus.minus ",
    "∓": " minus.plus ",
    "≤": " <= ",
    "≥": " >= ",
    "≠": " != ",
    "≈": " approx ",
    "≡": " equiv ",
    "∝": " prop ",
    "∞": " infinity ",
    "∮": " integral.cont ",
    "∫": " integral ",
    "∑": " sum ",
    "∏": " product ",
    "√": " sqrt ",
    "∂": " partial ",
    "∇": " nabla ",
    "∈": " in ",
    "∉": " in.not ",
    "⊂": " subset ",
    "⊆": " subset.eq ",
    "∪": " union ",
    "∩": " inter ",
    "∀": " forall ",
    "∃": " exists ",
    "⇒": " ==> ",
    "⇔": " <==> ",
    "→": " -> ",
    "←": " <- ",
    "↔": " <-> ",
    "¬": " not ",
    "∧": " and ",
    "∨": " or ",
    "⊕": " xor ",
    "′": "'",
    "ℝ": " bb(R) ",
    "ℕ": " bb(N) ",
    "ℤ": " bb(Z) ",
    "ℚ": " bb(Q) ",
    "ℂ": " bb(C) ",
    "∅": " nothing ",
    "∘": " circle.small ",
    "⊥": " perp ",
    "∥": " parallel ",
    "∠": " angle ",
    "⋯": " dots.c ",
    "…": " dots ",
    "α": " alpha ",
    "β": " beta ",
    "γ": " gamma ",
    "δ": " delta ",
    "ε": " epsilon ",
    "ζ": " zeta ",
    "η": " eta ",
    "θ": " theta ",
    "ι": " iota ",
    "κ": " kappa ",
    "λ": " lambda ",
    "μ": " mu ",
    "ν": " nu ",
    "ξ": " xi ",
    "π": " pi ",
    "ρ": " rho ",
    "σ": " sigma ",
    "τ": " tau ",
    "υ": " upsilon ",
    "φ": " phi ",
    "χ": " chi ",
    "ψ": " psi ",
    "ω": " omega ",
    "Γ": " Gamma ",
    "Δ": " Delta ",
    "Θ": " Theta ",
    "Λ": " Lambda ",
    "Ξ": " Xi ",
    "Π": " Pi ",
    "Σ": " Sigma ",
    "Φ": " Phi ",
    "Ψ": " Psi ",
    "Ω": " Omega ",
}

# Simple zero-argument LaTeX symbol commands -> safe Typst math tokens
_LATEX_SIMPLE_CMDS: dict[str, str] = {
    "alpha": "alpha",
    "beta": "beta",
    "gamma": "gamma",
    "delta": "delta",
    "epsilon": "epsilon",
    "varepsilon": "epsilon",
    "zeta": "zeta",
    "eta": "eta",
    "theta": "theta",
    "vartheta": "theta",
    "iota": "iota",
    "kappa": "kappa",
    "lambda": "lambda",
    "mu": "mu",
    "nu": "nu",
    "xi": "xi",
    "pi": "pi",
    "rho": "rho",
    "sigma": "sigma",
    "tau": "tau",
    "upsilon": "upsilon",
    "phi": "phi",
    "varphi": "phi",
    "chi": "chi",
    "psi": "psi",
    "omega": "omega",
    "Gamma": "Gamma",
    "Delta": "Delta",
    "Theta": "Theta",
    "Lambda": "Lambda",
    "Xi": "Xi",
    "Pi": "Pi",
    "Sigma": "Sigma",
    "Phi": "Phi",
    "Psi": "Psi",
    "Omega": "Omega",
    "sin": "sin",
    "cos": "cos",
    "tan": "tan",
    "cot": "cot",
    "sec": "sec",
    "csc": "csc",
    "arcsin": "arcsin",
    "arccos": "arccos",
    "arctan": "arctan",
    "sinh": "sinh",
    "cosh": "cosh",
    "tanh": "tanh",
    "ln": "ln",
    "log": "log",
    "lg": "lg",
    "exp": "exp",
    "lim": "lim",
    "max": "max",
    "min": "min",
    "sup": "sup",
    "inf": "inf",
    "det": "det",
    "dim": "dim",
    "ker": "ker",
    "rank": "rank",
    "tr": "tr",
    "gcd": "gcd",
    "lcm": "lcm",
    "deg": "deg",
    "arg": "arg",
    "Pr": "Pr",
    "Var": "Var",
    "Cov": "Cov",
    "sum": "sum",
    "prod": "product",
    "int": "integral",
    "oint": "integral.cont",
    "infty": "infinity",
    "partial": "partial",
    "nabla": "nabla",
    "to": "->",
    "rightarrow": "->",
    "leftarrow": "<-",
    "leftrightarrow": "<->",
    "mapsto": "|->",
    "Rightarrow": "==>",
    "implies": "==>",
    "Leftrightarrow": "<==>",
    "iff": "<==>",
    "leq": "<=",
    "le": "<=",
    "leqslant": "<=",
    "geq": ">=",
    "ge": ">=",
    "geqslant": ">=",
    "neq": "!=",
    "ne": "!=",
    "approx": "approx",
    "equiv": "equiv",
    "sim": "tilde.op",
    "propto": "prop",
    "pm": "plus.minus",
    "mp": "minus.plus",
    "times": "times",
    "cdot": "dot",
    "div": "div",
    "in": "in",
    "notin": "in.not",
    "subset": "subset",
    "subseteq": "subset.eq",
    "supset": "supset",
    "supseteq": "supset.eq",
    "cup": "union",
    "cap": "inter",
    "emptyset": "nothing",
    "varnothing": "nothing",
    "forall": "forall",
    "exists": "exists",
    "neg": "not",
    "lnot": "not",
    "land": "and",
    "lor": "or",
    "oplus": "xor",
    "perp": "perp",
    "parallel": "parallel",
    "angle": "angle",
    "circ": "circle.small",
    "cdots": "dots.c",
    "ldots": "dots",
    "dots": "dots",
    "quad": "quad",
    "qquad": "wide",
    "mid": "|",
    "setminus": "without",
    "backslash": "without",
    "colon": ":",
    "Leftarrow": "<==",
    "impliedby": "<==",
    "longrightarrow": "->",
    "longleftarrow": "<-",
    "Longrightarrow": "==>",
    "Longleftarrow": "<==",
    "Longleftrightarrow": "<==>",
    "longmapsto": "|->",
    "cong": "tilde.equiv",
    "simeq": "tilde.eq",
    "ll": "<<",
    "gg": ">>",
    "prec": "prec",
    "succ": "succ",
    "preceq": "prec.eq",
    "succeq": "succ.eq",
    "therefore": "therefore",
    "because": "because",
    "degree": "degree",
    "prime": "'",
    "ell": "ell",
    "bigcap": "inter.big",
    "bigcup": "union.big",
    "bigl": "",
    "bigr": "",
    "Bigl": "",
    "Bigr": "",
    "big": "",
    "Big": "",
    "middle": "",
    "vert": "|",
    "lvert": "|",
    "rvert": "|",
    "Vert": "||",
    "lVert": "||",
    "rVert": "||",
    "displaystyle": "",
    "textstyle": "",
    "limits": "",
}

_LATEX_UNARY_CMDS: dict[str, str] = {
    "sqrt": "sqrt",
    "mathbb": "bb",
    "mathbf": "bold",
    "mathcal": "cal",
    "overline": "overline",
    "bar": "overline",
    "underline": "underline",
    "hat": "hat",
    "widehat": "hat",
    "tilde": "tilde",
    "widetilde": "tilde",
    "vec": "arrow",
}

_LATEX_BINARY_CMDS: dict[str, str] = {
    "frac": "frac",
    "dfrac": "frac",
    "tfrac": "frac",
    "binom": "binom",
}

# Known Typst math tokens (multi-letter identifiers must be known math operators/functions/Greek)
_KNOWN_WORDS = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "cot",
        "sec",
        "csc",
        "arcsin",
        "arccos",
        "arctan",
        "sinh",
        "cosh",
        "tanh",
        "ln",
        "log",
        "lg",
        "exp",
        "lim",
        "max",
        "min",
        "sup",
        "inf",
        "det",
        "dim",
        "ker",
        "rank",
        "tr",
        "mod",
        "gcd",
        "lcm",
        "deg",
        "arg",
        "Re",
        "Im",
        "Pr",
        "Var",
        "Cov",
        "Corr",
        "sqrt",
        "root",
        "frac",
        "binom",
        "bb",
        "bold",
        "cal",
        "overline",
        "underline",
        "hat",
        "tilde",
        "arrow",
        "op",
        "lr",
        "brace",
        "dots",
        "nothing",
        "without",
        "prec",
        "succ",
        "therefore",
        "because",
        "degree",
        "ell",
        "perp",
        "parallel",
        "angle",
        "small",
        "quad",
        "wide",
        "display",
        "dif",
        "dx",
        "dy",
        "dt",
        "du",
        "dv",
        "dz",
        "integral",
        "sum",
        "product",
        "partial",
        "nabla",
        "infinity",
        "approx",
        "equiv",
        "prop",
        "times",
        "dot",
        "div",
        "plus",
        "minus",
        "circle",
        "cont",
        "in",
        "not",
        "subset",
        "supset",
        "eq",
        "union",
        "inter",
        "big",
        "forall",
        "exists",
        "and",
        "or",
        "xor",
        "alpha",
        "beta",
        "gamma",
        "delta",
        "epsilon",
        "zeta",
        "eta",
        "theta",
        "iota",
        "kappa",
        "lambda",
        "mu",
        "nu",
        "xi",
        "pi",
        "rho",
        "sigma",
        "tau",
        "upsilon",
        "phi",
        "chi",
        "psi",
        "omega",
        "Gamma",
        "Delta",
        "Theta",
        "Lambda",
        "Xi",
        "Pi",
        "Sigma",
        "Phi",
        "Psi",
        "Omega",
    }
)


def _braces_balanced(s: str) -> bool:
    pairs = {")": "(", "]": "[", "}": "{"}
    # Each stack frame stores [opening_char, saw_comma_at_this_level]
    stack: list[list[object]] = []
    in_double_quote = False
    escaped = False
    for ch in s:
        if in_double_quote:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_double_quote = False
            continue
        if ch == '"':
            in_double_quote = True
        elif ch in "([{":
            stack.append([ch, False])
        elif ch == "," and stack:
            stack[-1][1] = True
        elif ch in pairs:
            if not stack:
                return False
            opener, has_comma = stack[-1]
            if opener == pairs[ch]:
                stack.pop()
            elif has_comma and opener in ("(", "[") and ch in (")", "]"):
                # Standard half-open mathematical interval e.g. [a, b) or (0, 1]
                stack.pop()
            else:
                return False
    return not stack and not in_double_quote


def _escape_top_level_commas(expr: str) -> str:
    """Quote depth-0 commas inside Typst display(...) so they are not parsed as extra arguments."""
    out: list[str] = []
    depth = 0
    in_str = False
    for ch in expr:
        if ch == '"':
            in_str = not in_str
            out.append(ch)
        elif not in_str:
            if ch in "([{":
                depth += 1
                out.append(ch)
            elif ch in ")]}":
                depth = max(0, depth - 1)
                out.append(ch)
            elif ch == "," and depth == 0:
                out.append('","')
            else:
                out.append(ch)
        else:
            out.append(ch)
    return "".join(out)


def _extract_brace_arg(s: str, pos: int) -> tuple[str, int] | None:
    """Extract balanced `{...}` content starting at or after whitespace at `pos`."""
    n = len(s)
    while pos < n and s[pos] in " \t":
        pos += 1
    if pos >= n or s[pos] != "{":
        return None
    depth = 0
    start = pos + 1
    for i in range(pos, n):
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth == 0:
                return s[start:i], i + 1
    return None


def _expand_short_fractions(text: str) -> str:
    """Expand two single-digit TeX arguments before each renderer parses them."""
    return re.sub(
        r"(?<!\\)\\([dt]?frac) *([0-9]) *([0-9])",
        r"\\\1{\2}{\3}",
        text,
    )


def _normalize_latex(s: str) -> str | None:
    """Safely lower whitelisted LaTeX math commands into clean Typst math syntax."""
    out = s
    # Strip harmless sizing & spacing escapes first
    out = re.sub(r"\\(?:left|right)\s*(?=[\(\)\[\]\|\.]|\\\{|\\\})", "", out)
    out = re.sub(r"\\(?:left|right)\.", "", out)
    out = out.replace(r"\{", " brace.l ").replace(r"\}", " brace.r ")
    out = out.replace(r"\|", " || ")
    out = (
        out.replace(r"\,", " ")
        .replace(r"\;", " ")
        .replace(r"\:", " ")
        .replace(r"\ ", " ")
        .replace(r"\!", "")
    )

    # Iteratively expand nested \frac{a}{b}, \sqrt[n]{x}, \mathbb{R}, \mathrm{d}, etc.
    for _ in range(256):
        if "\\" not in out:
            break
        changed = False
        # \sqrt[n]{x}
        m_root = re.search(r"\\sqrt\s*\[([^\[\]]+)\]", out)
        if m_root:
            arg = _extract_brace_arg(out, m_root.end())
            if arg is None:
                return None
            inner, end_pos = arg
            out = (
                out[: m_root.start()]
                + f" root({m_root.group(1)}, {inner}) "
                + out[end_pos:]
            )
            changed = True
            continue

        m_cmd = re.search(r"\\([A-Za-z]+)", out)
        if not m_cmd:
            break
        cmd = m_cmd.group(1)
        if cmd in _LATEX_BINARY_CMDS:
            arg1 = _extract_brace_arg(out, m_cmd.end())
            if arg1 is None:
                return None
            a1, p1 = arg1
            arg2 = _extract_brace_arg(out, p1)
            if arg2 is None:
                return None
            a2, p2 = arg2
            tcmd = _LATEX_BINARY_CMDS[cmd]
            out = out[: m_cmd.start()] + f" {tcmd}({a1}, {a2}) " + out[p2:]
            changed = True
        elif cmd in _LATEX_UNARY_CMDS:
            arg1 = _extract_brace_arg(out, m_cmd.end())
            if arg1 is None:
                # Allow single-token argument e.g. \sqrt 2 or \bar x
                m_tok = re.match(r"\s*([A-Za-z0-9])", out[m_cmd.end() :])
                if not m_tok:
                    return None
                a1 = m_tok.group(1)
                p1 = m_cmd.end() + m_tok.end()
            else:
                a1, p1 = arg1
            tcmd = _LATEX_UNARY_CMDS[cmd]
            out = out[: m_cmd.start()] + f" {tcmd}({a1}) " + out[p1:]
            changed = True
        elif cmd == "operatorname":
            op_end = m_cmd.end()
            while op_end < len(out) and out[op_end] in " \t":
                op_end += 1
            if out[op_end : op_end + 1] == "*":
                op_end += 1
            op_arg = _extract_brace_arg(out, op_end)
            if op_arg is None or not re.fullmatch(
                r"[A-Za-z]{1,12}", op_arg[0].strip()
            ):
                return None
            out = (
                out[: m_cmd.start()]
                + f" zzop{op_arg[0].strip().lower()}zz "
                + out[op_arg[1] :]
            )
            changed = True
        elif cmd in ("mathrm", "text"):
            arg1 = _extract_brace_arg(out, m_cmd.end())
            if arg1 is None:
                return None
            a1, p1 = arg1
            clean_a1 = a1.strip()
            if not re.fullmatch(r"[A-Za-z0-9+\-* ]+", clean_a1) or len(clean_a1) > 16:
                return None
            rep = "dif" if clean_a1 == "d" else clean_a1.replace(" ", "")
            out = out[: m_cmd.start()] + f" {rep} " + out[p1:]
            changed = True
        elif cmd in _LATEX_SIMPLE_CMDS:
            rep = _LATEX_SIMPLE_CMDS[cmd]
            out = (
                out[: m_cmd.start()] + (f" {rep} " if rep else " ") + out[m_cmd.end() :]
            )
            changed = True
        else:
            return None
        if not changed:
            break

    if "\\" in out:
        return None
    return out


def _convert_nested_sub_sup_and_sets(s: str) -> str | None:
    """Convert `_{...}` / `^{...}` (including nested) to `_(...)` / `^(...)`, and `{...}` sets to `lr(brace.l ... brace.r)`."""
    out = s
    for _ in range(64):
        new_out = re.sub(r"([_^])\{([^{}]+)\}", r"\1(\2)", out)
        if new_out == out:
            break
        out = new_out
    # Remaining balanced `{...}` are mathematical set braces like `{x_n}` or `{1/(a_n - 1)}`
    for _ in range(32):
        if "{" not in out and "}" not in out:
            break
        new_out = re.sub(r"\{([^{}]+)\}", r"lr(brace.l \1 brace.r)", out)
        if new_out == out:
            return None
        out = new_out
    if "{" in out or "}" in out:
        return None
    return out


_TALL_MATH_RE = re.compile(r"(?:\b(?:frac|binom|sum|product|integral|lim)\b|/)")
_MATRIX_ENV_RE = re.compile(r"\\begin\{([A-Za-z*]+)\}(.*?)\\end\{\1\}", re.DOTALL)
_MATRIX_DELIMS = {
    "pmatrix": '"("',
    "bmatrix": '"["',
    "Bmatrix": '"{"',
    "vmatrix": '"|"',
    "Vmatrix": '"||"',
    "smallmatrix": "#none",
    "matrix": "#none",
    "array": "#none",
    "cases": '"{"',
    "aligned": "#none",
    "align": "#none",
    "align*": "#none",
    "alignedat": "#none",
    "gathered": "#none",
    "split": "#none",
    "eqnarray": "#none",
}


def _expand_matrix_environments(text: str) -> tuple[str, dict[str, str]] | None:
    """Lower common LaTeX matrix/aligned environments to Typst ``mat`` calls.

    Nested environments are intentionally left unsupported instead of guessing:
    the caller can then use the normal safe fallback. Each cell is converted by
    this same bounded converter, so no raw LaTeX reaches Typst.
    """
    markers: dict[str, str] = {}
    seq = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal seq
        env = match.group(1)
        if env not in _MATRIX_DELIMS:
            return match.group(0)
        body = match.group(2)
        if "\\begin{" in body:
            return match.group(0)
        if env == "array":
            body = re.sub(r"^\s*\{[^{}]*\}", "", body, count=1)
        rows = [r.strip() for r in re.split(r"\\\\", body) if r.strip()]
        if not rows:
            return match.group(0)
        converted_rows: list[str] = []
        for row in rows:
            cells = [c.strip() for c in row.split("&")]
            if env in ("aligned", "align", "align*", "alignedat", "gathered", "split", "eqnarray"):
                converted_cells = []
                for cell in cells:
                    t = to_typst_math(cell, allow_atom=True)
                    if t is None:
                        return match.group(0)
                    converted_cells.append(t)
                converted_rows.append(" ".join(converted_cells))
                continue
            converted_cells = []
            for cell in cells:
                t = to_typst_math(cell, allow_atom=True)
                if t is None:
                    return match.group(0)
                converted_cells.append(t)
            converted_rows.append(", ".join(converted_cells))
        delim = _MATRIX_DELIMS[env]
        expr = f"mat(delim: {delim}, " + "; ".join(converted_rows) + ")"
        token = f"zzmat{seq}zz"
        seq += 1
        markers[token] = expr
        return " " + token + " "

    expanded = _MATRIX_ENV_RE.sub(replace, text)
    if "\\begin{" in expanded or "\\end{" in expanded:
        return None
    return expanded, markers


def to_typst_math(
    raw: str,
    *,
    allow_atom: bool = False,
    display_style: bool = False,
) -> str | None:
    """Convert a math formula into safe Typst math markup, or None if prose/unsafe."""
    text = raw.strip()
    if not text or len(text) > 360 or any(mark in text for mark in ("//", "/*", "*/")):
        return None
    # Strip outer math delimiters ($$...$$, $...$, \[...\], \(...\)) if caller passed delimited string directly
    if len(text) >= 4 and (
        (text.startswith("$$") and text.endswith("$$"))
        or (text.startswith(r"\[") and text.endswith(r"\]"))
        or (text.startswith(r"\(") and text.endswith(r"\)"))
    ):
        text = text[2:-2].strip()
    elif len(text) >= 2 and text.startswith("$") and text.endswith("$"):
        text = text[1:-1].strip()
    if not text:
        return None

    # Reject CJK, `#`, `"`, backticks, or control chars immediately; allow `\;` to lower in _normalize_latex
    # (bare unescaped `;` is still rejected right after normalization by _FORBIDDEN_POST_RE).
    if re.search(r"[\u3400-\u9fff#\"`\x00-\x1f]", text):
        return None

    expanded = _expand_matrix_environments(_expand_short_fractions(text))
    if expanded is None:
        return None
    text, matrix_markers = expanded

    # Permit primes on a function or variable, never unmatched prose quotes.
    if re.search(r"(?<![A-Za-z0-9)}\]'′])['′]|(?<=[A-Za-z]{2})['′](?=[A-Za-z])", text):
        return None
    norm = _normalize_latex(text)
    if norm is None:
        return None
    if _FORBIDDEN_POST_RE.search(norm) or not _ALLOWED_POST_RE.fullmatch(norm):
        return None
    if not _braces_balanced(norm):
        return None

    if not allow_atom:
        # Undelimited math must contain at least one clear mathematical operator/relation/symbol
        if not re.search(
            r"[=<>+\-*/^_'∫∮∑∏√∂∇≤≥≠≈≡∝→←↔⇒⇔¬∧∨⊕∈∉⊂⊆∪∩∀∃±∓×·÷ℝℕℤℚℂ∅]"
            r"|\b(?:frac|sqrt|root|lim|sum|product|integral|sup|inf|sin|cos|tan|ln|log|exp|bb|bold|cal)\b",
            norm,
        ):
            return None

    out = norm.replace("...", " dots.c ")
    converted = _convert_nested_sub_sup_and_sets(out)
    if converted is None:
        return None
    out = converted

    buf: list[str] = []
    for ch in out:
        buf.append(_UNICODE_MAP.get(ch, ch))
    out = "".join(buf)

    # A coefficient must not hide a product from the identifier pass (2ah).
    out = re.sub(r"(?<![A-Za-z0-9])(\d+(?:\.\d+)?)(?=[A-Za-z]{2})", r"\1 ", out)
    # Group absolute values before Typst binds a slash to the closing bar.
    # Leave conditional probabilities and double bars alone.
    out = re.sub(r"(^|[=+\-*/(,])\s*\|([^|,]+)\|(?!\|)", r"\1 abs(\2)", out)
    # Convert differentials such as dx, dt, dh, dV, dA when standalone words.
    out = re.sub(r"\bd([A-Za-z])\b", r"dif \1", out)
    # Remove spaces directly before _ or ^ attached to operators (e.g. "lim _(n->infinity)" -> "lim_(n->infinity)")
    out = re.sub(r"\s+([_^])", r"\1", out)
    # Collapse redundant spaces
    out = re.sub(r"\s+", " ", out).strip()
    if not out or out.endswith(("^", "_", "/")) or re.search(r"[_^]{2}", out):
        return None

    _EN_STOP = frozenset(
        {
            "is",
            "it",
            "of",
            "on",
            "to",
            "as",
            "at",
            "be",
            "by",
            "do",
            "go",
            "he",
            "if",
            "me",
            "my",
            "no",
            "so",
            "up",
            "us",
            "we",
            "an",
            "the",
            "for",
            "are",
            "but",
            "you",
            "all",
            "can",
            "had",
            "her",
            "was",
            "one",
            "our",
            "out",
            "day",
            "get",
            "has",
            "him",
            "his",
            "how",
            "new",
            "now",
            "see",
            "two",
            "way",
            "who",
            "did",
            "its",
            "let",
            "put",
            "say",
            "she",
            "too",
            "use",
            "via",
            "per",
        }
    )

    def _check_ident(m: re.Match[str]) -> str:
        w = m.group(1)
        if re.fullmatch(r"zzmat\d+zz", w):
            return w
        if len(w) > 6 and w.startswith("zzop") and w.endswith("zz"):
            return f'op("{w[4:-2]}")'
        if len(w) == 1 or w == "abs" or w in _KNOWN_WORDS:
            return w
        if w.lower() in _EN_STOP:
            raise ValueError("prose")
        # Adjacent lowercase math variables like xy, ab, kx, uv, na_n -> "x y", "n a"
        if re.fullmatch(r"[a-z]{2,3}", w):
            return " ".join(w)
        # Allow short physics/CS/math symbols (e.g. Vout, R1, KE, PE, NPV, IRR)
        if not allow_atom and len(w) <= 6 and re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", w):
            return f'"{w}"'
        if (
            allow_atom
            and len(w) <= 5
            and re.fullmatch(r"[A-Za-z]+[0-9]+|[A-Z][A-Za-z0-9]{1,4}", w)
        ):
            return f'"{w}"'
        raise ValueError("prose")

    try:
        out = re.sub(
            r'(?<![A-Za-z0-9"])([A-Za-z][A-Za-z0-9]*)(?![A-Za-z0-9"])',
            _check_ident,
            out,
        )
    except ValueError:
        return None

    for marker, expr in matrix_markers.items():
        out = out.replace(marker, expr)
    if (
        any(mark in out for mark in ("//", "/*", "*/"))
        or re.search(r"#(?!none)", out)
        or not _braces_balanced(out)
    ):
        return None
    if display_style and _TALL_MATH_RE.search(out):
        return f"display({_escape_top_level_commas(out)})"
    return out


# Explicit math delimiters: $$...$$, \[...\], $...$, \(...\)
_EXPLICIT_MATH_RE = re.compile(
    r"\$\$(.+?)\$\$"
    r"|\\\[(.+?)\\\]"
    r"|\\\((.+?)\\\)"
    r"|\$([^$\n]{1,260}?)\$",
    re.DOTALL,
)


def _currency_span(match: re.Match[str]) -> bool:
    # Two price tags in one sentence are not math delimiters.
    return match.group(4) is not None and (
        match.group(4).strip() != match.group(4)
        or match.string[match.end() : match.end() + 1].isdigit()
    )


_SUP = str.maketrans("0123456789+-=()ni", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ")
_SUB = str.maketrans("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")


_MATRIX_PLAIN_DELIMS = {
    "pmatrix": ("(", ")"),
    "bmatrix": ("[", "]"),
    "Bmatrix": ("{", "}"),
    "vmatrix": ("|", "|"),
    "Vmatrix": ("||", "||"),
    "cases": ("{", ""),
}


def _matrix_plain_text(expr: str) -> str:
    """Convert matrix/aligned environments to stable plain text for Anki/plain fallback."""
    def replace(match: re.Match[str]) -> str:
        env = match.group(1)
        if env not in _MATRIX_DELIMS or "\\begin{" in match.group(2):
            return match.group(0)
        body = match.group(2)
        if env == "array":
            body = re.sub(r"^\s*\{[^{}]*\}", "", body, count=1)
        rows = [r.strip() for r in re.split(r"\\\\", body) if r.strip()]
        if not rows:
            return match.group(0)
        rendered = []
        for row in rows:
            cells = [c.strip() for c in row.split("&")]
            joiner = (
                " "
                if env in ("aligned", "align", "align*", "alignedat", "gathered", "split", "eqnarray")
                else ", "
            )
            rendered.append(joiner.join(latex_to_readable_text(c) for c in cells))
        left, right = _MATRIX_PLAIN_DELIMS.get(env, ("", ""))
        return left + "; ".join(rendered) + right

    return re.sub(
        r"\\begin\{(pmatrix|bmatrix|Bmatrix|vmatrix|Vmatrix|matrix|smallmatrix|array|cases|aligned|align|align\*|alignedat|gathered|split|eqnarray)\}(.*?)\\end\{\1\}",
        replace,
        expr,
        flags=re.DOTALL,
    )


def latex_to_readable_text(expr: str) -> str:
    """Last-resort lowering of any LaTeX span to clean Unicode text. Never leaves a backslash behind."""
    s = _matrix_plain_text(_expand_short_fractions(expr.strip()))
    s = re.sub(r"\\(?:begin|end)\s*\{[^{}]*\}(?:\{[^{}]*\})?", " ", s)
    s = s.replace("\\\\", "；").replace("&", " ")
    s = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|big|Big|displaystyle|textstyle|limits|nolimits)\b\s*\.?", "", s)
    for _ in range(128):
        old = s
        s = re.sub(r"\\(?:text|mbox|mathrm|mathbf|mathit|mathcal|mathscr|mathfrak|operatorname|boldsymbol|bm)\s*\{([^{}]*)\}", r"\1", s)
        s = re.sub(r"\\(?:d|t)?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"(\1)/(\2)", s)
        s = re.sub(r"\\binom\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"C(\1,\2)", s)
        s = re.sub(r"\\sqrt\s*\[([^\[\]]*)\]\s*\{([^{}]*)\}", r"\1次根号(\2)", s)
        s = re.sub(r"\\sqrt\s*\{([^{}]*)\}", r"√(\1)", s)
        s = re.sub(r"\\(?:overset|stackrel|underset)\s*\{[^{}]*\}\s*\{([^{}]*)\}", r"\1", s)
        s = re.sub(r"\\x(?:long)?(?:right|left)arrow\s*(?:\[[^\]]*\])?\s*\{([^{}]*)\}", r"→[\1]", s)
        s = re.sub(r"\\(?:bar|overline|hat|widehat|tilde|widetilde|vec|dot|ddot|underline|boxed)\s*\{([^{}]*)\}", r"\1", s)
        s = re.sub(r"\\pmod\s*\{([^{}]*)\}", r" (mod \1)", s)
        s = re.sub(r"\^\{([^{}]*)\}", lambda m: m[1].translate(_SUP) if re.fullmatch(r"[0-9+\-=()ni]+", m[1]) else f"^({m[1]})", s)
        s = re.sub(r"_\{([^{}]*)\}", lambda m: m[1].translate(_SUB) if re.fullmatch(r"[0-9+\-=()]+", m[1]) else f"_({m[1]})", s)
        if s == old:
            break
    s = s.replace("\\not\\in", "∉").replace("\\notin", "∉")
    s = re.sub(r"\\[,;:! ]", " ", s)
    s = re.sub(r"\\([{}%_&#|])", lambda m: "‖" if m[1] == "|" else m[1], s)
    s = re.sub(r"\\[A-Za-z]+", lambda m: _HTML_LATEX_SIMPLE.get(m[0], m[0][1:] if len(m[0]) > 2 else ""), s)
    s = s.replace("\\", "").replace("{", "").replace("}", "")
    s = re.sub(r"\^([0-9])", lambda m: m[1].translate(_SUP), s)
    s = re.sub(r"_([0-9])", lambda m: m[1].translate(_SUB), s)
    return re.sub(r"[ \t]{2,}", " ", s).strip()


def tokenize_rich_text(
    text: str, *, display_tall: bool = False, fallbacks: dict[str, str] | None = None
) -> list[tuple[Literal["t", "m", "d"], str]]:
    """Split prose/step text into plain text ('t'), inline math ('m'), and display math ('d') runs."""
    if not text:
        return []
    out: list[tuple[Literal["t", "m", "d"], str]] = []
    pos = 0
    for m in _EXPLICIT_MATH_RE.finditer(text):
        start, end = m.span()
        if start > pos:
            out.append(("t", text[pos:start]))
        is_block = m.group(1) is not None or m.group(2) is not None
        inner = m.group(1) or m.group(2) or m.group(3) or m.group(4) or ""
        tmath = to_typst_math(
            inner,
            allow_atom=True,
            display_style=(True if is_block else display_tall),
        )
        if tmath is not None and not _currency_span(m):
            if fallbacks is not None:
                fallbacks[tmath] = latex_to_readable_text(inner)
            out.append(("d" if is_block else "m", tmath))
        elif _currency_span(m):
            out.append(("t", m.group(0)))
        else:
            out.append(("t", latex_to_readable_text(inner)))
        pos = end
    if pos < len(text):
        out.append(("t", text[pos:]))

    # Coalesce adjacent plain-text segments
    merged: list[tuple[Literal["t", "m", "d"], str]] = []
    for kind, val in out:
        if not val:
            continue
        if kind == "t" and merged and merged[-1][0] == "t":
            merged[-1] = ("t", merged[-1][1] + val)
        else:
            merged.append((kind, val))
    return merged


_HTML_LATEX_SIMPLE = {
    r"\infty": "∞",
    r"\to": "→",
    r"\rightarrow": "→",
    r"\leftarrow": "←",
    r"\leftrightarrow": "↔",
    r"\mapsto": "↦",
    r"\Rightarrow": "⇒",
    r"\implies": "⇒",
    r"\Leftrightarrow": "⇔",
    r"\iff": "⇔",
    r"\leq": "≤",
    r"\le": "≤",
    r"\leqslant": "≤",
    r"\geq": "≥",
    r"\ge": "≥",
    r"\geqslant": "≥",
    r"\neq": "≠",
    r"\ne": "≠",
    r"\approx": "≈",
    r"\equiv": "≡",
    r"\pm": "±",
    r"\mp": "∓",
    r"\times": "×",
    r"\cdot": "·",
    r"\div": "÷",
    r"\in": "∈",
    r"\notin": "∉",
    r"\subset": "⊂",
    r"\subseteq": "⊆",
    r"\cup": "∪",
    r"\cap": "∩",
    r"\emptyset": "∅",
    r"\varnothing": "∅",
    r"\forall": "∀",
    r"\exists": "∃",
    r"\partial": "∂",
    r"\nabla": "∇",
    r"\sum": "∑",
    r"\prod": "∏",
    r"\int": "∫",
    r"\oint": "∮",
    r"\cdots": "⋯",
    r"\ldots": "…",
    r"\dots": "…",
    r"\alpha": "α",
    r"\beta": "β",
    r"\gamma": "γ",
    r"\delta": "δ",
    r"\epsilon": "ε",
    r"\varepsilon": "ε",
    r"\zeta": "ζ",
    r"\eta": "η",
    r"\theta": "θ",
    r"\lambda": "λ",
    r"\mu": "μ",
    r"\nu": "ν",
    r"\xi": "ξ",
    r"\pi": "π",
    r"\rho": "ρ",
    r"\sigma": "σ",
    r"\tau": "τ",
    r"\phi": "φ",
    r"\varphi": "φ",
    r"\chi": "χ",
    r"\psi": "ψ",
    r"\omega": "ω",
    r"\Delta": "Δ",
    r"\Gamma": "Γ",
    r"\Theta": "Θ",
    r"\Lambda": "Λ",
    r"\Xi": "Ξ",
    r"\Sigma": "Σ",
    r"\Pi": "Π",
    r"\Phi": "Φ",
    r"\Psi": "Ψ",
    r"\Omega": "Ω",
    r"\bigcap": "⋂",
    r"\bigcup": "⋃",
    r"\supset": "⊃",
    r"\supseteq": "⊇",
    r"\propto": "∝",
    r"\perp": "⊥",
    r"\parallel": "∥",
    r"\angle": "∠",
    r"\therefore": "∴",
    r"\because": "∵",
    r"\degree": "°",
    r"\ell": "ℓ",
    r"\circ": "∘",
    r"\neg": "¬",
    r"\land": "∧",
    r"\lor": "∨",
    r"\oplus": "⊕",
    r"\sim": "∼",
    r"\simeq": "≃",
    r"\cong": "≅",
    r"\ll": "≪",
    r"\gg": "≫",
    r"\prime": "′",
    r"\mid": "|",
    r"\vert": "|",
    r"\lvert": "|",
    r"\rvert": "|",
    r"\Vert": "‖",
    r"\lVert": "‖",
    r"\rVert": "‖",
    r"\longrightarrow": "→",
    r"\longleftarrow": "←",
    r"\Longrightarrow": "⇒",
    r"\Longleftarrow": "⇐",
    r"\Longleftrightarrow": "⇔",
    r"\longmapsto": "↦",
    r"\mathbb{R}": "ℝ",
    r"\mathbb{N}": "ℕ",
    r"\mathbb{Z}": "ℤ",
    r"\mathbb{Q}": "ℚ",
    r"\mathbb{C}": "ℂ",
    r"\mathbf{N}": "N",
    r"\mathbf{Z}": "Z",
    r"\mathbf{R}": "R",
    r"\left": "",
    r"\right": "",
    r"\bigl": "",
    r"\bigr": "",
    r"\Bigl": "",
    r"\Bigr": "",
    r"\big": "",
    r"\Big": "",
    r"\middle": "",
    r"\displaystyle": "",
    r"\textstyle": "",
    r"\limits": "",
    r"\{": "{",
    r"\}": "}",
    r"\|": "‖",
    r"\,": " ",
    r"\;": " ",
    r"\:": " ",
    r"\ ": " ",
    r"\!": "",
    r"\quad": "  ",
    r"\qquad": "    ",
}

_HTML_BB_MAP = {"R": "ℝ", "N": "ℕ", "Z": "ℤ", "Q": "ℚ", "C": "ℂ"}


def clean_math_for_plain_display(text: str, *, formula: bool = False) -> str:
    """Only formula fields can omit delimiters. Preserve unsupported notation."""

    def convert(span: str, original: str) -> str:
        if to_typst_math(span, allow_atom=True) is None:
            return original
        s = span.strip()
        if "\\begin{" in s:
            return _matrix_plain_text(s)
        # Strip outer delimiters when formula=True receives delimited expression
        if len(s) >= 4 and (
            (s.startswith("$$") and s.endswith("$$"))
            or (s.startswith(r"\[") and s.endswith(r"\]"))
            or (s.startswith(r"\(") and s.endswith(r"\)"))
        ):
            s = s[2:-2].strip()
        elif len(s) >= 2 and s.startswith("$") and s.endswith("$"):
            s = s[1:-1].strip()
        # Lower non-letter LaTeX spacing & brace escapes first (re.sub \\[A-Za-z]+ misses these!)
        s = re.sub(r"\\(?:left|right)\.", "", s)
        s = (
            s.replace(r"\{", "{")
            .replace(r"\}", "}")
            .replace(r"\|", "‖")
            .replace(r"\,", " ")
            .replace(r"\;", " ")
            .replace(r"\:", " ")
            .replace(r"\ ", " ")
            .replace(r"\!", "")
        )
        for _ in range(256):
            old = s
            s = re.sub(r"\\mathbb\s*\{([A-Za-z])\}", lambda m: _HTML_BB_MAP.get(m[1], m[1]), s)
            s = re.sub(r"\\(?:mathrm|text|operatorname|mathbf|mathcal)\s*\{([^{}]+)\}", r"\1", s)
            s = re.sub(r"\\binom\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r"C(\1, \2)", s)
            s = re.sub(r"([_^])\{([^{}]+)\}", r"\1(\2)", s)
            s = re.sub(
                r"\\(?:d|t)?frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r"((\1)/(\2))", s
            )
            s = re.sub(r"\\sqrt\s*\{([^{}]+)\}", r"√(\1)", s)
            if s == old:
                break
        s = re.sub(r"\\sqrt\s*\[([0-9]+)\]\s*\{([^{}]+)\}", r"root(\1, \2)", s)
        s = re.sub(r"\\(?:bar|overline)\s*\{([^{}]+)\}", r"overline(\1)", s)
        s = re.sub(r"\\(?:hat|widehat)\s*\{([^{}]+)\}", r"hat(\1)", s)
        s = re.sub(r"\\(?:tilde|widetilde)\s*\{([^{}]+)\}", r"tilde(\1)", s)
        s = re.sub(r"\\vec\s*\{([^{}]+)\}", r"vec(\1)", s)
        s = re.sub(r"\\underline\s*\{([^{}]+)\}", r"(\1)", s)
        s = re.sub(r"\\(lim|sin|cos|tan|cot|sec|csc|arcsin|arccos|arctan|sinh|cosh|tanh|ln|log|lg|exp|sup|inf|max|min|det|rank|tr|gcd|lcm|arg|deg|dim)\b", r"\1", s)
        s = re.sub(r"\\[A-Za-z]+", lambda m: _HTML_LATEX_SIMPLE.get(m[0], m[0]), s)
        s = re.sub(r" {3,}", "  ", s).strip()
        return original if "\\" in s else s

    def render(match: re.Match[str]) -> str:
        if _currency_span(match):
            return match[0]
        return convert(next(s for s in match.groups() if s), match[0])

    if formula:
        stripped = text.strip()
        if (
            (stripped.startswith("$$") and stripped.endswith("$$"))
            or (stripped.startswith(r"\[") and stripped.endswith(r"\]"))
            or (stripped.startswith(r"\(") and stripped.endswith(r"\)"))
            or (stripped.startswith("$") and stripped.endswith("$"))
            or not _EXPLICIT_MATH_RE.search(text)
        ):
            return convert(text, text)
    return _EXPLICIT_MATH_RE.sub(render, text)


def _math_latex_to_html(expr: str) -> str:
    """Convert any LaTeX math span into crisp, browser-native, XSS-safe HTML math markup."""
    s = _expand_short_fractions(expr.strip())
    if len(s) >= 4 and (
        (s.startswith("$$") and s.endswith("$$"))
        or (s.startswith(r"\[") and s.endswith(r"\]"))
        or (s.startswith(r"\(") and s.endswith(r"\)"))
    ):
        s = s[2:-2].strip()
    elif len(s) >= 2 and s.startswith("$") and s.endswith("$"):
        s = s[1:-1].strip()
    # Escape HTML special chars (<, >, &) FIRST so all subsequent tags we insert are 100% safe.
    s = _html.escape(s, quote=False)

    # Render common matrix/aligned environments into accessible HTML rows.
    def _matrix_sub(m: re.Match[str]) -> str:
        env = m.group(1)
        if env not in _MATRIX_DELIMS or "\\begin{" in m.group(2):
            return m.group(0)
        body = m.group(2)
        if env == "array":
            body = re.sub(r"^\s*\{[^{}]*\}", "", body, count=1)
        rows = [r.strip() for r in re.split(r"\\\\", body) if r.strip()]
        if not rows:
            return m.group(0)
        rendered_rows = []
        for row in rows:
            cells = [c.strip() for c in row.split("&amp;")]
            rendered_rows.append(
                "<span class='m-matrix-row'>"
                + "".join(
                    "<span class='m-matrix-cell'>"
                    + _math_latex_to_html(_html.unescape(cell))
                    + "</span>"
                    for cell in cells
                )
                + "</span>"
            )
        left = {"pmatrix": "(", "bmatrix": "[", "Bmatrix": "{", "vmatrix": "|", "Vmatrix": "||", "cases": "{"}.get(env, "")
        right = {"pmatrix": ")", "bmatrix": "]", "Bmatrix": "}", "vmatrix": "|", "Vmatrix": "||", "cases": "}"}.get(env, "")
        return (
            "<span class='m-matrix'>"
            + (f"<span class='m-matrix-delim'>{left}</span>" if left else "")
            + "<span class='m-case-rows'>"
            + "".join(rendered_rows)
            + "</span>"
            + (f"<span class='m-matrix-delim'>{right}</span>" if right else "")
            + "</span>"
        )

    s = re.sub(
        r"\\begin\{(pmatrix|bmatrix|Bmatrix|vmatrix|Vmatrix|matrix|smallmatrix|array|aligned|align|align\*|alignedat|gathered|split|eqnarray)\}(.*?)\\end\{\1\}",
        _matrix_sub,
        s,
        flags=re.DOTALL,
    )

    # Render \begin{cases} ... \end{cases} into clean vertical piecewise rows
    def _cases_sub(m: re.Match[str]) -> str:
        body = m.group(1)
        rows = [r.strip() for r in re.split(r"\\\\", body) if r.strip()]
        rendered_rows = []
        for row in rows:
            parts = [p.strip() for p in row.split("&amp;")]
            rendered_rows.append(
                "<span class='m-case-row'>"
                + " &nbsp; ".join(_math_latex_to_html(_html.unescape(p)) for p in parts)
                + "</span>"
            )
        return "<span class='m-cases'><span class='m-brace'>{</span><span class='m-case-rows'>" + "".join(rendered_rows) + "</span></span>"

    s = re.sub(r"\\begin\{cases\}(.*?)\\end\{cases\}", _cases_sub, s, flags=re.DOTALL)

    # Strip sizing & lower non-letter spacing/brace escapes
    s = re.sub(r"\\(?:left|right)\s*\.", "", s)
    s = re.sub(r"\\(?:left|right|big|Big|bigg|Bigg|bigl|bigr|Bigl|Bigr|biggl|biggr)\s*(?=[\(\)\[\]\|]|\\\{|\\\})", "", s)
    s = re.sub(r"\\(?:displaystyle|textstyle|scriptstyle|limits|nolimits)\b", "", s)
    s = (
        s.replace(r"\{", "{")
        .replace(r"\}", "}")
        .replace(r"\|", "‖")
        .replace(r"\%", "%")
        .replace(r"\_", "_")
        .replace(r"\,", "\u2009")
        .replace(r"\;", "\u2005")
        .replace(r"\:", "\u2005")
        .replace(r"\ ", " ")
        .replace(r"\!", "")
        .replace("\\\\", "<br/>")
    )

    # Iteratively lower structured macros (fractions, roots, fonts, scripts) from innermost outward
    for _ in range(256):
        old = s
        s = re.sub(r"\\mathbb\s*\{([A-Za-z])\}", lambda m: _HTML_BB_MAP.get(m[1], m[1]), s)
        s = re.sub(r"\\mathbf\s*\{([^{}]+)\}", r"<b>\1</b>", s)
        s = re.sub(r"\\(?:mathrm|text|operatorname|mathcal)\s*\{([^{}]+)\}", r"<span class='m-rm'>\1</span>", s)
        s = re.sub(
            r"\\(?:d|t)?frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}",
            r"<span class='m-frac'><span class='m-num'>\1</span><span class='m-den'>\2</span></span>",
            s,
        )
        s = re.sub(
            r"\\binom\s*\{([^{}]+)\}\s*\{([^{}]+)\}",
            r"<span class='m-binom'>(<span class='m-frac m-nobar'><span class='m-num'>\1</span><span class='m-den'>\2</span></span>)</span>",
            s,
        )
        s = re.sub(
            r"\\sqrt\s*\[([^\[\]]+)\]\s*\{([^{}]+)\}",
            r"<sup>\1</sup>√<span class='m-rad'>\2</span>",
            s,
        )
        s = re.sub(r"\\sqrt\s*\{([^{}]+)\}", r"√<span class='m-rad'>\1</span>", s)
        s = re.sub(r"\\(?:bar|overline)\s*\{([^{}]+)\}", r"<span class='m-bar'>\1</span>", s)
        s = re.sub(r"\\underline\s*\{([^{}]+)\}", r"<span class='m-ul'>\1</span>", s)
        s = re.sub(r"\\(?:hat|widehat)\s*\{([^{}]+)\}", lambda m: m.group(1) + "\u0302", s)
        s = re.sub(r"\\(?:tilde|widetilde)\s*\{([^{}]+)\}", lambda m: m.group(1) + "\u0303", s)
        s = re.sub(r"\\vec\s*\{([^{}]+)\}", lambda m: m.group(1) + "\u20d7", s)
        s = re.sub(r"\\dot\s*\{([^{}]+)\}", lambda m: m.group(1) + "\u0307", s)
        s = re.sub(r"\\ddot\s*\{([^{}]+)\}", lambda m: m.group(1) + "\u0308", s)
        s = re.sub(r"\^\{([^{}]+)\}", r"<sup>\1</sup>", s)
        s = re.sub(r"_\{([^{}]+)\}", r"<sub>\1</sub>", s)
        if s == old:
            break

    # Single-character and parenthesized superscripts/subscripts like x^2, a_n, lim_(h -> 0), x^(2n)
    def _simple_scripts(chunk: str) -> str:
        chunk = chunk.replace("-&gt;", "→").replace("&lt;=", "≤").replace("&gt;=", "≥").replace("!=", "≠")
        chunk = re.sub(r"\^\(([^()]+)\)", r"<sup>\1</sup>", chunk)
        chunk = re.sub(r"_\(([^()]+)\)", r"<sub>\1</sub>", chunk)
        chunk = re.sub(r"\^([A-Za-z0-9+\-*′'])", r"<sup>\1</sup>", chunk)
        chunk = re.sub(r"_([A-Za-z0-9+\-*])", r"<sub>\1</sub>", chunk)
        return chunk

    parts = re.split(r"(<[^>]+>)", s)
    for idx in range(0, len(parts), 2):
        seg = parts[idx]
        seg = re.sub(
            r"\\(lim|sin|cos|tan|cot|sec|csc|arcsin|arccos|arctan|sinh|cosh|tanh|ln|log|lg|exp|sup|inf|max|min|det|rank|tr|gcd|lcm|arg|deg|dim)\b",
            r"<span class='m-op'>\1</span>",
            seg,
        )
        seg = re.sub(r"\\[A-Za-z]+", lambda m: _HTML_LATEX_SIMPLE.get(m[0], m[0]), seg)
        seg = _simple_scripts(seg)
        parts[idx] = seg
    return "".join(parts)


def _format_prose_html(plain: str) -> str:
    """Safely escape prose and render Markdown **bold** and `code` spans."""
    esc = _html.escape(plain, quote=False)
    esc = re.sub(r"`([^`\n]{1,120})`", r"<code class='inline-code'>\1</code>", esc)
    esc = re.sub(r"\*\*([^\*\n]{1,160}?)\*\*", r"<strong>\1</strong>", esc)
    return esc


def render_rich_html(text: str, *, formula: bool = False) -> str:
    """Render prose + inline/display LaTeX math into clean, zero-garble, XSS-safe HTML."""
    if not text:
        return ""
    if formula:
        stripped = text.strip()
        if (
            (stripped.startswith("$$") and stripped.endswith("$$"))
            or (stripped.startswith(r"\[") and stripped.endswith(r"\]"))
            or (stripped.startswith(r"\(") and stripped.endswith(r"\)"))
            or (stripped.startswith("$") and stripped.endswith("$"))
            or not _EXPLICIT_MATH_RE.search(text)
        ):
            return f"<span class='math-display'>{_math_latex_to_html(text)}</span>"

    out: list[str] = []
    pos = 0
    for m in _EXPLICIT_MATH_RE.finditer(text):
        start, end = m.span()
        if start > pos:
            out.append(_format_prose_html(text[pos:start]))
        if _currency_span(m):
            out.append(_format_prose_html(m.group(0)))
        else:
            is_block = m.group(1) is not None or m.group(2) is not None
            inner = m.group(1) or m.group(2) or m.group(3) or m.group(4) or ""
            cls = "math-display" if is_block else "math-inline"
            out.append(f"<span class='{cls}'>{_math_latex_to_html(inner)}</span>")
        pos = end
    if pos < len(text):
        out.append(_format_prose_html(text[pos:]))
    return "".join(out)
