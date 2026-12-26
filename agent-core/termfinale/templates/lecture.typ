#import "reading.typ": *
#show: edition.with("课程讲义")
#set text(size: 11.3pt)
#set par(leading: 0.66em, spacing: 0.65em)

#title-line(doc.meta.title, eyebrow: doc.meta.course + " · 课程讲义")
#if doc.meta.subtitle != none {
  block(above: -5pt, below: 10pt)[#text(font: serif-font, size: 10pt, fill: ink-secondary, rich(doc.meta.subtitle))]
}

#let locations = doc.citations.map(c => c.file + " " + c.location).dedup()
#credit(locations: if locations.len() == 1 { locations } else { () })
#let count = doc.chapters.map(c => c.sections.len()).sum()
#if count >= 3 {
  block(width: 100%, above: 4pt, below: 14pt)[
    #text(font: sans-font, size: 10.5pt, weight: "bold", fill: book-navy)[目　录]
    #v(5pt)
    #set text(size: 9.6pt)
    #set par(leading: 0.62em, spacing: 0.55em)
    #outline(title: none, depth: 2, indent: 1.4em)
    #v(6pt)
    #line(length: 100%, stroke: 0.4pt + rule-hairline)
  ]
}

// Explicit par() rejects display equations nested in prose. Let Typst
// start paragraphs around blocks while preserving ordinary paragraph spacing.
#let flow-text(body) = {
  parbreak()
  body
  parbreak()
}

#let variant-label(v) = (
  theorem: "定理",
  rule: "命题",
  corollary: "推论",
  principle: "原理",
  remark: "注",
  pitfall: "易错辨析",
  summary: "要点归纳",
).at(v, default: "定理")

#let render(b) = {
  if b.kind == "paragraph" {
    flow-text(rich(b.text))
  } else if b.kind == "definition" {
    keep([
      #block(
        width: 100%,
        above: 9pt,
        below: 9pt,
        inset: (x: 11pt, y: 8.5pt),
        fill: rgb("f6faf8"),
        stroke: 0.55pt + rgb("b7cec4"),
        radius: 2.5pt,
      )[
        #text(font: sans-font, weight: "bold", fill: rgb("14532d"))[定义 #b.number（#rich(b.title)）]　#rich(b.body)
      ]
    ])
  } else if b.kind == "theorem" {
    let lbl = variant-label(b.variant)
    if b.variant == "remark" {
      block(width: 100%, above: 7pt, below: 7pt)[
        #text(font: sans-font, weight: "bold", fill: rgb("7c3f00"))[注 #b.number]#if b.title != "" [（#rich(b.title)）]　#rich(b.body)
      ]
    } else {
      let is-pitfall = b.variant == "pitfall"
      let accent = if is-pitfall { key-crimson } else { book-navy }
      let bg = if is-pitfall { rgb("fdf7f7") } else { rgb("f7f9fc") }
      let border = if is-pitfall { rgb("dfbaba") } else { rgb("bccbe0") }
      keep([
        #block(
          width: 100%,
          above: 9pt,
          below: 9pt,
          inset: (x: 11pt, y: 8.5pt),
          fill: bg,
          stroke: 0.55pt + border,
          radius: 2.5pt,
        )[
          #text(font: sans-font, weight: "bold", fill: accent)[#lbl #b.number（#rich(b.title)）]　#rich(b.body)
        ]
      ])
    }
  } else if b.kind == "formula" {
    keep([
      #block(width: 100%, above: 9pt, below: 9pt)[
        #if b.caption != none {
          block(above: 0pt, below: 5pt)[#text(font: sans-font, size: 9.6pt, weight: "bold", fill: ink-secondary)[#rich(b.caption)]]
        }
        #if b.expr_id != none and b.expr_id in expressions {
          fit-math(expressions.at(b.expr_id), eq-num: b.number, size: 11.8pt)
        } else if b.file != "" {
          block(width: 100%, breakable: false, above: 3pt, below: 3pt)[
            #align(center)[
              #image(b.file, width: 70%)
              #h(5pt)
              #text(font: serif-font, size: 9.5pt, fill: ink-muted)[(#b.number)]
            ]
          ]
        } else {
          grid(
            columns: (1fr, auto),
            align: (center + horizon, right + horizon),
            column-gutter: 8pt,
            text(size: 11.2pt, weight: "bold", rich(b.display_text, display-math: true)),
            text(font: serif-font, size: 9.5pt, fill: ink-muted)[(#b.number)],
          )
        }
        #if b.explanation != none {
          block(above: 5pt, below: 0pt)[#text(size: 9.8pt, fill: ink-secondary, rich(b.explanation))]
        }
      ]
    ])
  } else if b.kind == "table" {
    block(above: 10pt, below: 4pt, sticky: true)[#align(center, text(font: sans-font, size: 9.4pt, weight: "bold", fill: ink)[表 #b.number　#rich(b.caption)])]
    three-line-table(b.headers, b.rows)
    v(6pt)
  } else if b.kind == "figure" {
    if b.at("scene", default: none) != none {
      render-diagram(b.scene, number: b.number, caption: b.caption)
      if b.note != none {
        block(above: -2pt, below: 7pt)[#align(center, small(rich(b.note)))]
      }
    } else if b.file != "" {
      block(width: 100%, breakable: false, above: 9pt, below: 9pt)[
        #align(center)[
          #let picture = image(b.file, alt: b.alt)
          #context {
            let ratio = calc.min(1.0, 134mm / measure(picture).width, 96mm / measure(picture).height)
            image(b.file, width: ratio * measure(picture).width, alt: b.alt)
          }
          #v(3.5pt)
          #small([*图 #b.number*　#rich(b.caption)])
        ]
        #if b.note != none { flow-text(small(rich(b.note))) }
      ]
    }
  } else if b.kind == "example" {
    let ans-str = str(b.answer.value).trim()
    keep([
      #block(width: 100%, above: 12pt, below: 11pt)[
        #block(sticky: true, above: 0pt, below: 5pt)[
          #text(font: sans-font, weight: "bold", fill: rgb("0f5156"))[例 #b.number]#if b.title != none [　#text(font: sans-font, weight: "bold", fill: ink, rich(b.title))]
        ]
        #problem(b, display-math: true)
        #solution(b, marks: true)
        #if ans-str != "" {
          block(above: 4pt, below: 0pt)[
            #text(font: sans-font, weight: "bold", fill: ink)[#if b.question_type == "proof" [结论：] else [答：]]#answer(b, display-math: true)
          ]
        }
      ]
    ], limit: 124mm)
  } else if b.kind == "code" {
    block(above: 10pt, below: 4pt, sticky: true)[#text(font: sans-font, size: 9.6pt, weight: "bold", fill: ink)[算法 / 代码 #b.number　#rich(b.title)]]
    block(width: 100%, inset: (x: 9pt, y: 7pt), fill: tint-cool, stroke: 0.45pt + rule-hairline, radius: 2pt)[
      #show raw: set text(font: (mono-font, "Source Han Sans SC"), size: 8.7pt)
      #raw(b.source, block: true)
    ]
    if b.explanation != none { flow-text(small(rich(b.explanation))) }
  } else if b.kind == "experiment" {
    block(above: 10pt, below: 4pt, sticky: true)[#text(font: sans-font, weight: "bold", fill: book-navy)[实验 #b.number　#rich(b.title)]　#rich(b.objective)]
    if b.setup != none { flow-text(rich(b.setup)) }
    enum(..b.procedure.map(p => rich(p)))
    if b.observation != none { flow-text(rich(b.observation)) }
    flow-text([*结论：*#rich(b.conclusion)])
  } else if b.kind == "case_study" {
    keep([
      #block(
        width: 100%,
        above: 10pt,
        below: 10pt,
        inset: (x: 11pt, y: 8.5pt),
        fill: tint-ivory,
        stroke: 0.55pt + rule-hairline,
        radius: 2.5pt,
      )[
        #block(above: 0pt, below: 5pt, sticky: true)[
          #text(font: sans-font, size: 10.2pt, weight: "bold", fill: book-navy)[案例 #b.number　#rich(b.title)]
        ]
        #block(above: 2pt, below: 5pt)[#text(size: 10pt)[*背景材料：*#rich(b.context)]]
        #block(above: 2pt, below: 5pt)[#text(size: 10pt)[*分析论证：*#rich(b.analysis)]]
        #block(above: 2pt, below: 0pt)[#text(size: 10pt, fill: ink)[*核心结论：*#rich(b.takeaway)]]
      ]
    ], limit: 140mm)
  } else if b.kind == "pattern" {
    keep([
      #block(
        width: 100%,
        above: 10pt,
        below: 10pt,
        inset: (x: 11pt, y: 8pt),
        fill: tint-cool,
        stroke: (left: 2pt + cram-slate, rest: none),
      )[
        #text(font: sans-font, size: 10.2pt, weight: "bold", fill: cram-slate)[方法归纳 #b.number（#rich(b.title)）]
        #v(4pt)
        #text(size: 10pt)[*适用特征：*#rich(b.cue)]
        #v(3pt)
        #enum(..b.steps.map(s => text(size: 10pt, rich(s, display-math: true))))
        #if b.guard != none {
          v(2.5pt)
          text(size: 9.5pt, fill: ink-secondary)[*前提与边界：*#rich(b.guard)]
        }
      ]
    ])
  } else if b.kind == "error_clinic" {
    keep([
      #block(width: 100%, above: 10pt, below: 10pt)[
        #block(above: 0pt, below: 4.5pt, sticky: true)[
          #text(font: sans-font, size: 10pt, weight: "bold", fill: key-crimson)[易错辨析 #b.number　#rich(b.title)]
        ]
        #table(
          columns: (1fr, 1fr),
          inset: (x: 8pt, y: 6.5pt),
          stroke: 0.45pt + rule-hairline,
          align: left + top,
          table.header(
            text(font: sans-font, size: 9.2pt, weight: "bold", fill: key-crimson)[常见错解],
            text(font: sans-font, size: 9.2pt, weight: "bold", fill: book-navy)[规范正解],
          ),
          text(size: 9.8pt, rich(b.wrong, display-math: true)),
          text(size: 9.8pt, rich(b.right, display-math: true)),
        )
        #block(above: 4pt, below: 0pt)[#text(size: 9.5pt, fill: ink-secondary)[*错因剖析：*#rich(b.why)]]
      ]
    ])
  }
}

#for ch in doc.chapters {
  if doc.chapters.len() > 1 or ch.title != doc.meta.title {
    heading(level: 1)[第#cn-num(ch.number)章　#rich(ch.title)]
  }
  for s in ch.sections {
    heading(level: 2)[#s.number　#rich(s.title)]
    if s.authored_summary != none and not s.blocks.any(b => b.at("text", default: none) == s.authored_summary) {
      flow-text(rich(s.authored_summary))
    }
    // Keep a short closing explanation and its cautions together. Long
    // sections still break normally; never shrink the type to fill a page.
    let last-section = ch.number == doc.chapters.last().number and s.number == ch.sections.last().number
    let recap = {
      for k in s.key_points {
        block(above: 5pt, below: 5pt)[#text(font: sans-font, weight: "bold", fill: book-navy)[注]　#rich(k)]
      }
      for pitfall in s.pitfalls {
        block(above: 5pt, below: 5pt)[#text(font: sans-font, weight: "bold", fill: key-crimson)[注意]　#rich(pitfall)]
      }
      for note in s.notes { flow-text(small(rich(note))) }
      let locs = s.citations.map(c => c.file + " " + c.location).dedup()
      if locations.len() > 1 and locs.len() > 0 {
        block(above: 5pt, below: 2pt)[#text(font: serif-font, size: 8.2pt, fill: ink-faint)[参考来源：#locs.join("、")]]
      }
      if last-section {
        for ref in doc.meta.references { flow-text(small(rich(ref))) }
      }
    }
    let has-notes = s.key_points.len() + s.pitfalls.len() + s.notes.len() > 0 or (last-section and doc.meta.references.len() > 0)
    // Keep a short illustrated concept with its diagram. Longer lessons flow normally.
    if s.blocks.len() <= 4 and s.blocks.any(b => b.kind == "figure") and s.blocks.all(b => b.kind in ("definition", "paragraph", "figure", "theorem") or (b.kind == "table" and b.rows.len() <= 8)) {
      keep({
        for b in s.blocks { render(b) }
        recap
      }, limit: if s.blocks.any(b => b.kind == "table") { 186mm } else { 158mm })
    } else if has-notes and s.blocks.len() > 1 {
      for b in s.blocks.slice(0, -1) { render(b) }
      keep([#render(s.blocks.last())#recap], limit: 80mm)
    } else {
      for b in s.blocks { render(b) }
      recap
    }
  }
}
