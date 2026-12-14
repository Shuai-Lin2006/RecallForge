// Shared Typst Publication Primitives (TermFinale Editorial System)
// Strictly layout & typography utilities only — zero shared visual chrome or SaaS components.

#import "design-tokens.typ": *
#import "diagrams.typ": render-diagram
#import "math.typ": expressions

#let doc = json("publication.json")
#let rich-map = json("rich_map.json")

#let cn-num(n) = {
  let digits = ("零", "一", "二", "三", "四", "五", "六", "七", "八", "九")
  if n <= 0 { str(n) }
  else if n < 10 { digits.at(n) }
  else if n == 10 { "十" }
  else if n < 20 { "十" + digits.at(calc.rem(n, 10)) }
  else if n < 100 {
    let tens = calc.quo(n, 10)
    let ones = calc.rem(n, 10)
    digits.at(tens) + "十" + if ones > 0 { digits.at(ones) } else { "" }
  } else { str(n) }
}

#let level-label(lv) = ("基础", "标准", "进阶").at(calc.min(2, calc.max(0, lv - 1)))

#let qtype-label(qt) = (
  choice: "单选题",
  multi_choice: "多选题",
  true_false: "判断题",
  fill: "填空题",
  short: "简答题",
  calculation: "计算题",
  proof: "证明题",
  code: "编程/代码题",
  case: "案例分析题",
  essay: "论述题",
).at(qt, default: "解答题")

#let verifier-label(v) = (
  sympy_calculus: "SymPy 符号微积分复算",
  sympy_algebra: "SymPy 代数等价复算",
  sympy_linalg: "SymPy 线性代数复算",
  numeric_unit: "Pint 数值与量纲复算",
  stats_prob: "概率统计确定性复算",
  scipy_stats: "SciPy 统计推断与数值复算",
  logic_smt: "Z3 命题逻辑 SMT 证明",
  code_test: "隔离沙箱代码单测复算",
  chemistry_stoich: "化学计量与摩尔质量复算",
  organic_chem: "RDKit 分子结构复算",
  finance_accounting: "经管金融与会计分录复算",
  objective_key: "客观题标准键",
  boolean_bitwise: "位运算/逻辑确定性求值",
  manual_rubric: "主观题参考评分",
).at(v, default: "主观题参考评分")

#let status-short-label(st) = (
  verified: "独立复算",
  key_checked: "客观键（待核实）",
  manual: "人工评阅",
).at(st, default: "待核实")

#let opt-letter(i) = ("A", "B", "C", "D", "E", "F").at(calc.min(5, i))

// Auto-fit display math strictly within available column width so ultra-long formulas
// never overflow print margins or fracture mid-fraction.
#let fit-math(eq-content, eq-num: none, size: 11.2pt, centered: true) = {
  block(width: 100%, above: 0pt, below: 0pt)[
    #layout(avail => {
      let styled = {
        set text(font: math-font, size: size, fill: ink)
        eq-content
      }
      let num-box = if eq-num != none {
        text(font: serif-font, size: 9.5pt, fill: ink-muted)[(#eq-num)]
      } else {
        none
      }
      let reserve = if num-box != none { measure(num-box).width + 16pt } else { 0pt }
      let max-w = calc.max(40pt, avail.width - reserve)
      let m = measure(styled)
      let rendered = if m.width > max-w {
        let ratio = (max-w / m.width) * 97%
        scale(x: ratio, y: ratio, reflow: true, styled)
      } else {
        styled
      }
      if num-box != none {
        grid(
          columns: (1fr, auto),
          align: (center + horizon, right + horizon),
          column-gutter: 8pt,
          rendered,
          num-box,
        )
      } else if centered {
        align(center, rendered)
      } else {
        align(left, rendered)
      }
    })
  ]
}

// Render prose or formula-rich strings using pre-validated inline/display Typst math runs.
#let rich(s, display-math: false) = {
  let raw-str = str(s)
  let key = (if display-math { "D:" } else { "I:" }) + raw-str
  if key in rich-map {
    for seg in rich-map.at(key) {
      let kind = seg.at(0)
      let val = seg.at(1)
      if kind == "m" {
        expressions.at(val)
      } else if kind == "d" {
        block(width: 100%, above: 6pt, below: 6pt, breakable: false)[
          #fit-math(expressions.at(val), size: 11.4pt)
        ]
      } else {
        val
      }
    }
  } else {
    raw-str
  }
}

// Render MCQ options cleanly: 4-column for ultra-short, 2-column for medium, 1-column for long options.
#let show-options(opts, font-size: 10pt) = {
  if opts.len() > 0 {
    let max-len = calc.max(..opts.map(o => o.len()))
    let use-four-col = max-len <= 9 and opts.len() == 4
    let use-two-col = not use-four-col and max-len <= 26 and opts.len() >= 4
    block(width: 100%, above: 5pt, below: 4pt, breakable: not (use-four-col or use-two-col))[
      #set text(size: font-size)
      #set par(first-line-indent: 0pt, justify: false, leading: 0.78em)
      #if use-four-col {
        grid(
          columns: (1fr, 1fr, 1fr, 1fr),
          column-gutter: 10pt,
          row-gutter: 6pt,
          ..opts.enumerate().map(((idx, txt)) => [#opt-letter(idx). #rich(txt)]),
        )
      } else if use-two-col {
        grid(
          columns: (1fr, 1fr),
          column-gutter: 14pt,
          row-gutter: 6.5pt,
          ..opts.enumerate().map(((idx, txt)) => [#opt-letter(idx). #rich(txt)]),
        )
      } else {
        for (idx, txt) in opts.enumerate() {
          block(above: 5pt, below: 5pt)[#opt-letter(idx). #rich(txt)]
        }
      }
    ]
  }
}

// Render native Typst vector diagrams or extracted visual asset figures cleanly inside questions/examples.
#let show-inline-figures(figs, max-h: 38mm, max-w: 76%) = {
  for fig in figs {
    if fig.at("scene", default: none) != none {
      render-diagram(fig.scene, number: fig.number, caption: fig.caption)
    } else if fig.file != "" {
      block(width: 100%, breakable: false, above: 6pt, below: 7pt)[
        #set par(first-line-indent: 0pt, justify: false)
        #align(center)[
          #image(fig.file, width: max-w, height: max-h, fit: "contain", alt: fig.alt)
          #v(3pt)
          #text(font: serif-font, size: 8.8pt, fill: ink-secondary)[
            *图 #fig.number*　#rich(fig.caption)
          ]
        ]
      ]
    }
  }
}

// Format numeric answers with proper typographic minus sign (−) instead of hyphen (-)
#let fmt-answer(val) = {
  let s0 = str(val)
  // Authored algebra answers use Python-style ** for verification; render the
  // human-facing edition with real superscripts instead of leaking "x**2".
  let s = s0.replace("**2", "²").replace("**3", "³").replace("**", "^")
  if s.starts-with("-") { "−" + s.slice(1) } else { s }
}

// Trim trailing fullwidth period so templates never emit accidental double periods "。。"
#let strip-end-dot(s) = {
  let t = str(s).trim()
  if t.ends-with("。") { t.slice(0, t.len() - "。".len()) } else { t }
}

// Render question prompt with automatic multi-part (1)/(2) sub-question layout and math support.
#let show-prompt-text(prompt-str, display-math: false) = {
  let sub-key = "SUB:" + str(prompt-str)
  if sub-key in rich-map {
    let parts = rich-map.at(sub-key)
    for (pi, part) in parts.enumerate() {
      if pi == 0 and not (part.starts-with("(1)") or part.starts-with("（1）")) {
        rich(part, display-math: display-math)
      } else {
        block(above: 6.5pt, below: 2.5pt, inset: (left: 1em))[
          #rich(part, display-math: display-math)
        ]
      }
    }
  } else {
    rich(prompt-str, display-math: display-math)
  }
}

#let show-stem(item, math-size: 11.2pt, centered: true, above: 6pt, below: 7pt, display-math: false) = {
  show-prompt-text(item.prompt, display-math: display-math)
  if item.op != "open" and item.has_stem {
    block(width: 100%, above: above, below: below, breakable: false)[
      #fit-math(expressions.at(item.problem_id + "-stem"), size: math-size, centered: centered)
    ]
  }
}

// Authentic Chinese academic three-line table (GB/T 三线表) with repeating header across page breaks.
#let three-line-table(
  headers,
  rows,
  col-widths: auto,
  cell-inset: (x: 6pt, y: 5.5pt),
  font-size: 9.3pt,
  leading: 0.72em,
) = {
  let cols = if col-widths == auto {
    (1fr,) * headers.len()
  } else {
    col-widths
  }
  block(width: 100%, above: 0pt, below: 0pt)[
    #set text(size: font-size)
    #set par(first-line-indent: 0pt, justify: false, leading: leading)
    #table(
      columns: cols,
      inset: cell-inset,
      stroke: none,
      align: left + top,
      table.hline(stroke: 1.05pt + rule-heavy),
      table.header(
        repeat: true,
        ..headers.map(h => text(font: sans-font, weight: "bold", fill: ink, rich(h))),
        table.hline(stroke: 0.5pt + rule-heavy),
      ),
      ..rows.flatten().map(cell => rich(cell)),
      table.hline(stroke: 1.05pt + rule-heavy),
    )
  ]
}
