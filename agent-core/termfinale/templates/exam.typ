#import "common.typ": *

#set document(title: doc.meta.title + " · 模拟试卷", author: "RecallForge")

#let has-seal = doc.meta.exam_seal

// Optional left-side binding/sealing strip positioned safely inside physical laser-print bounds (>= 9mm)
#let seal-strip = context {
  let p = counter(page).get().first()
  if has-seal and p == 1 {
    place(
      left + top,
      dx: 9mm,
      dy: 22mm,
      box(width: 19mm, height: 252mm)[
        #grid(
          columns: (13mm, 6mm),
          align: (center + horizon, center + horizon),
          rotate(-90deg, reflow: true)[
            #set text(font: serif-font, size: 8.8pt, fill: ink)
            学院：#box(width: 24mm, stroke: (bottom: 0.45pt + ink))
            #h(8pt)
            专业班级：#box(width: 28mm, stroke: (bottom: 0.45pt + ink))
            #h(8pt)
            姓名：#box(width: 22mm, stroke: (bottom: 0.45pt + ink))
            #h(8pt)
            学号：#box(width: 30mm, stroke: (bottom: 0.45pt + ink))
          ],
          stack(
            dir: ttb,
            spacing: 4pt,
            align(center, line(angle: 90deg, length: 68mm, stroke: (paint: ink, thickness: 0.5pt, dash: "dashed"))),
            align(center, text(font: sans-font, size: 7.5pt, fill: ink-muted)[密\ 封\ 线\ 内\ 不\ 要\ 答\ 题]),
            align(center, line(angle: 90deg, length: 68mm, stroke: (paint: ink, thickness: 0.5pt, dash: "dashed"))),
          ),
        )
      ],
    )
  } else if has-seal and p > 1 {
    place(
      left + top,
      dx: 24mm,
      dy: 22mm,
      stack(
        dir: ttb,
        spacing: 4pt,
        align(center, line(angle: 90deg, length: 90mm, stroke: (paint: ink-muted, thickness: 0.45pt, dash: "dashed"))),
        align(center, text(font: sans-font, size: 7.5pt, fill: ink-faint)[装\ 订\ 线]),
        align(center, line(angle: 90deg, length: 90mm, stroke: (paint: ink-muted, thickness: 0.45pt, dash: "dashed"))),
      ),
    )
  }
}

#set page(
  paper: "a4",
  margin: if has-seal {
    (top: 20mm, bottom: 20mm, left: 32mm, right: 18mm)
  } else {
    (top: 20mm, bottom: 20mm, left: 21mm, right: 21mm)
  },
  background: seal-strip,
  header-ascent: 28%,
  footer-descent: 28%,
  header: context {
    let p = counter(page).get().first()
    if p > 1 {
      set text(font: serif-font, size: 8.6pt, fill: ink-muted)
      grid(
        columns: (1fr, auto),
        align: (left + bottom, right + bottom),
        [《#doc.meta.course》期末模拟试卷],
        [（#doc.meta.exam_format · 满分 #doc.meta.total_points 分）],
      )
      v(2.5pt)
      line(length: 100%, stroke: 0.4pt + rule-hairline)
    }
  },
  footer: context {
    let p = counter(page).get().first()
    let total-p = counter(page).final().first()
    set text(font: serif-font, size: 8.8pt, fill: ink-secondary)
    align(center)[《#doc.meta.course》试卷　第 #p 页（共 #total-p 页）]
  },
)

#set text(
  font: serif-font,
  lang: "zh",
  region: "cn",
  size: size-exam-body,
  fill: ink,
  cjk-latin-spacing: auto,
  top-edge: "bounds",
  bottom-edge: "bounds",
)
#show math.equation: set text(font: math-font)
#set par(justify: true, leading: 0.66em, spacing: 0.72em, first-line-indent: 0pt)

// --- Authentic Chinese University Registrar Exam Header (教务处标准试卷头) ---
#align(center)[
  #text(font: serif-font, size: 11pt, weight: "bold", fill: ink)[
    #doc.meta.school_label
    #if doc.meta.semester != none [　#doc.meta.semester]
  ]
  #v(5pt)
  #text(font: serif-font, size: 16.5pt, weight: "bold", fill: ink)[《#doc.meta.course》期末考试模拟试卷]
  #if doc.meta.title != doc.meta.course {
    v(3.5pt)
    text(font: serif-font, size: 10.5pt, fill: ink-secondary)[（#doc.meta.title）]
  }
  #v(6pt)
  #text(font: serif-font, size: 9.6pt, fill: ink)[
    考试形式：*#doc.meta.exam_format*
    #h(18pt) 考试时长：*#doc.meta.duration 分钟*
    #h(18pt) 卷面总分：*#doc.meta.total_points 分*
  ]
]

#v(10pt)

// Flush-width candidate information strip aligned strictly with scoring grid below
#if not has-seal {
  block(width: 100%, above: 2pt, below: 10pt)[
    #set text(font: serif-font, size: 9.6pt)
    #grid(
      columns: (auto, 1fr, auto, 1.3fr, auto, 1.1fr, auto, 0.7fr),
      column-gutter: (2pt, 10pt, 2pt, 10pt, 2pt, 10pt, 2pt, 0pt),
      align: bottom,
      [姓名：], line(length: 100%, stroke: 0.5pt + ink),
      [学号：], line(length: 100%, stroke: 0.5pt + ink),
      [专业班级：], line(length: 100%, stroke: 0.5pt + ink),
      [座号：], line(length: 100%, stroke: 0.5pt + ink),
    )
  ]
}

// Authentic University Grader Scoring Grid (统分登分栏)
#let sec-cols = doc.exam_sections.len()
#if sec-cols <= 10 {
  block(width: 100%, above: 2pt, below: 6pt)[
    #set text(font: serif-font, size: 9pt)
    #table(
      columns: (15mm, ..((1fr,) * sec-cols), 18mm, 20mm),
      inset: (x: 4pt, y: 4.5pt),
      stroke: 0.5pt + ink,
      align: center + horizon,
      [*题　号*],
      ..doc.exam_sections.map(s => [*#cn-num(s.index)*]),
      [*总　分*],
      [*核分人*],
      [*得　分*],
      ..doc.exam_sections.map(_ => []),
      [],
      [],
    )
  ]
}

#if doc.meta.instructions.len() > 0 {
  block(width: 100%, above: 2pt, below: 6pt)[
    #set text(font: serif-font, size: 9.2pt, fill: ink-secondary)
    *考生须知：*#doc.meta.instructions.map(i => rich(i)).join("　")
  ]
}

// --- Dynamic Answer Space Renderer ---
#let answer-area(q) = {
  let h-mm = calc.min(104, calc.max(10, q.answer_space_mm))
  if q.answer_style == "choice_inline" {
    v(3pt)
  } else if q.answer_style == "inline_short" {
    block(above: 6pt, below: 6pt, inset: (left: 1.4em))[
      #text(font: serif-font, size: 9.8pt)[答：#box(width: 58mm, stroke: (bottom: 0.5pt + ink), height: 1em)]
    ]
  } else if q.answer_style == "lined_essay" {
    let lines = calc.max(2, calc.min(10, q.answer_lines))
    let step-mm = calc.max(7.8, calc.min(10.0, h-mm / lines))
    block(above: 5pt, below: 5pt, inset: (left: 1.4em))[
      #text(font: serif-font, size: 9.6pt, weight: "bold", fill: ink)[答：]
      #for _ in range(lines) {
        v(step-mm * 1mm)
        line(length: 100%, stroke: (paint: rule-guide, thickness: 0.4pt, dash: "dotted"))
      }
    ]
  } else {
    let lead = if q.question_type == "proof" { "证明：" } else if q.question_type == "code" { "解答 / 代码：" } else { "解：" }
    block(above: 5pt, below: 4pt, inset: (left: 1.4em))[
      #text(font: serif-font, size: 10pt, weight: "bold", fill: ink)[#lead]
      #v(h-mm * 1mm)
    ]
  }
}

// Authentic mini section-scorer box (得分 | 阅卷人) paired with section heading
#let section-header(sec) = block(width: 100%, above: 12pt, below: 8pt, sticky: true)[
  #grid(
    columns: (auto, 1fr),
    column-gutter: 8pt,
    align: (left + horizon, left + horizon),
    table(
      columns: (11mm, 13mm),
      inset: (x: 2pt, y: 2.8pt),
      stroke: 0.45pt + ink,
      align: center + horizon,
      text(size: 7.8pt)[得　分], text(size: 7.8pt)[阅卷人],
      v(3.2mm), v(3.2mm),
    ),
    text(font: serif-font, weight: "bold", size: 11.2pt)[
      #cn-num(sec.index)、#sec.title（本大题共 #sec.question_count 小题，共 #sec.total_points 分）
    ],
  )
]

// --- Exam Major Sections & Questions ---
#for sec in doc.exam_sections {
  section-header(sec)
  for q in sec.questions {
    layout(size => {
      let is-choice = q.answer_style == "choice_inline"
      let q-body = block(width: 100%, above: 7pt, below: 8pt)[
        #{
          set par(hanging-indent: 1.6em)
          [#box(width: 1.6em)[#text(font: serif-font, weight: "bold", fill: ink)[#q.number.]]#text(font: serif-font, size: 9.8pt, fill: ink)[（#q.points 分）]#show-stem(q, math-size: 11.2pt, above: 5pt, below: 5pt, display-math: true)#if is-choice [#h(1fr)#text(font: serif-font)[（　　）]]]
        }
        #if q.figures.len() > 0 { pad(left: 1.6em, show-inline-figures(q.figures, max-h: 44mm, max-w: 78%)) }
        #if q.options.len() > 0 { pad(left: 1.6em, show-options(q.options, font-size: 10pt)) }
        #answer-area(q)
      ]
      let h = measure(q-body, width: size.width).height
      block(width: 100%, breakable: h > 175mm, q-body)
    })
  }
}
