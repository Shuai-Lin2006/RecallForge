#import "common.typ": *

#let edition(label, body) = {
  set document(title: doc.meta.title + " · " + label, author: "RecallForge")
  set page(
    paper: "a4",
    margin: (x: 24mm, top: 23mm, bottom: 22mm),
    header: context {
      let p = counter(page).get().first()
      if p > 1 {
        set text(font: serif-font, size: 8.6pt, fill: ink-muted)
        grid(
          columns: (1fr, auto),
          align: (left + bottom, right + bottom),
          [#doc.meta.course],
          [#doc.meta.title · #label],
        )
        v(2.5pt)
        line(length: 100%, stroke: 0.4pt + rule-hairline)
      }
    },
    footer: context {
      let p = counter(page).get().first()
      set text(font: serif-font, size: 9pt, fill: ink-secondary)
      align(center)[#p]
    },
  )
  set text(
    font: serif-font,
    lang: "zh",
    region: "cn",
    size: size-book-body,
    fill: ink,
    cjk-latin-spacing: auto,
    top-edge: "bounds",
    bottom-edge: "bounds",
  )
  show math.equation: set text(font: math-font)
  set par(justify: true, leading: 0.66em, spacing: 0.78em, first-line-indent: 0pt)
  show heading.where(level: 1): it => block(above: 20pt, below: 11pt, sticky: true)[
    #text(font: sans-font, size: 15pt, weight: "bold", fill: book-navy, it.body)
  ]
  show heading.where(level: 2): it => block(above: 15pt, below: 8pt, sticky: true)[
    #text(font: sans-font, size: 12pt, weight: "bold", fill: ink, it.body)
  ]
  body
}

#let title-line(name, eyebrow: none) = block(width: 100%, above: 0pt, below: 13pt, sticky: true)[
  #if eyebrow != none {
    text(font: serif-font, size: 9.2pt, fill: ink-muted)[#eyebrow]
    v(3pt)
  }
  #text(font: serif-font, size: 18pt, weight: "bold", fill: ink)[#name]
  #v(6pt)
  #line(length: 100%, stroke: 0.6pt + rule-medium)
]

#let small(body) = text(size: 8.9pt, fill: ink-secondary, body)

#let credit(locations: ()) = block(above: 3pt, below: 6pt)[
  #set text(font: serif-font, size: 8.4pt, fill: ink-muted)
  #doc.meta.attribution#if locations.len() > 0 [　参考来源：#locations.join("、")]
]

#let keep(body, limit: 176mm) = layout(size => {
  let height = measure(body, width: size.width).height
  block(width: 100%, breakable: height > limit, body)
})

#let problem(q, display-math: false) = {
  show-stem(q, above: 6pt, below: 7pt, display-math: display-math)
  show-inline-figures(q.figures)
  if "options" in q { show-options(q.options) }
}

#let answer(q, display-math: false) = {
  let val = str(q.answer.value)
  if q.question_type == "code" or val.contains("\n") {
    block(
      width: 100%,
      above: 4pt,
      below: 4pt,
      inset: (x: 8pt, y: 6pt),
      fill: tint-cool,
      stroke: 0.45pt + rule-hairline,
      radius: 2pt,
    )[
      #show raw: set text(font: (mono-font, "Source Han Sans SC"), size: 8.6pt)
      #raw(val, block: true)
    ]
  } else {
    text(weight: "bold", fill: ink, rich(fmt-answer(val), display-math: display-math))
  }
}

// Authentic Chinese textbook & official exam grading-key solution renderer.
// When `marks: true` (answers.typ), aligns everything cleanly in a hanging column under `解：`/`证明：`
// with generous vertical spacing for stacked fractions and right-aligned cumulative dotted-leader scores (`累计 5 分`).
#let solution(q, marks: false, show-qed: false) = {
  let a = q.answer
  let is-proof = q.question_type == "proof"
  let prefix = if is-proof { "证明" } else if a.verification_status == "manual" and not marks { "参考解" } else { "解" }
  let lead-w = if is-proof { 3.2em } else { 2.2em }
  let total-steps = a.rubric.len()
  let cum-pts = 0

  set par(leading: if marks { 0.74em } else { 0.68em }, justify: false)

  for (i, s) in a.rubric.enumerate() {
    let is-last = (i == total-steps - 1)
    if s.points != none {
      cum-pts = cum-pts + s.points
    }
    let step-body = [
      #rich(s.text, display-math: true)
      #if show-qed and is-proof and is-last and not marks [#h(1fr)$square.stroked$]
    ]

    if marks {
      block(above: 5pt, below: 5pt)[
        #if s.points != none {
          grid(
            columns: (1fr, 31mm),
            column-gutter: 8pt,
            align: (left + top, right + bottom),
            if i == 0 {
              set par(hanging-indent: lead-w)
              [#box(width: lead-w)[#text(font: serif-font, weight: "bold", fill: ink)[#prefix：]]#step-body]
            } else {
              pad(left: lead-w, step-body)
            },
            text(font: serif-font, size: 9.5pt, fill: ink-secondary)[累计 #cum-pts 分],
          )
        } else if i == 0 {
          set par(hanging-indent: lead-w)
          [#box(width: lead-w)[#text(font: serif-font, weight: "bold", fill: ink)[#prefix：]]#step-body]
        } else {
          pad(left: lead-w, step-body)
        }
      ]
    } else {
      let lead-color = if is-proof { rgb("7c3f00") } else { book-navy }
      block(above: 6pt, below: 6pt)[
        #if i == 0 [#text(font: sans-font, weight: "bold", fill: lead-color)[#prefix]　]#step-body
      ]
    }

    if i == calc.max(0, total-steps - 2) and q.has_proof {
      block(above: 6pt, below: 6pt, breakable: false)[
        #fit-math(expressions.at(q.problem_id + "-proof"), size: 11.4pt)
      ]
    }
  }

  if marks and a.rubric_note != none {
    block(above: 5pt, below: 3pt, inset: (left: lead-w))[
      #text(font: serif-font, size: 9pt, fill: ink-secondary)[*评分说明：*#rich(a.rubric_note)]
    ]
  }
}
