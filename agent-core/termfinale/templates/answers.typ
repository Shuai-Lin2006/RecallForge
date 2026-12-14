#import "reading.typ": *
#show: edition.with("参考答案及评分标准")

#align(center)[
  #text(font: serif-font, size: 10.5pt, fill: ink-secondary)[
    #doc.meta.school_label
    #if doc.meta.semester != none [　#doc.meta.semester]
  ]
  #v(4pt)
  #text(font: serif-font, size: 16pt, weight: "bold", fill: ink)[
    《#doc.meta.course》参考答案及评分标准
  ]
  #v(4pt)
  #text(font: serif-font, size: 9.2pt, fill: ink-secondary)[
    （#doc.meta.title　·　#doc.meta.exam_format　·　满分 #doc.meta.total_points 分）
  ]
  #v(6pt)
  #line(length: 100%, stroke: 0.6pt + rule-medium)
]

#credit()
#set text(size: 10.5pt)
#set par(leading: 0.72em)

#let obj-qs = doc.exam_sections.map(s => s.questions).flatten().filter(q =>
  q.question_type in ("choice", "multi_choice", "true_false", "fill")
)
#if obj-qs.len() >= 2 {
  let cols = calc.min(5, obj-qs.len())
  keep([
    #block(
      width: 100%,
      above: 6pt,
      below: 10pt,
      inset: (x: 9pt, y: 7pt),
      fill: tint-ivory,
      stroke: 0.45pt + rule-hairline,
      radius: 2pt,
    )[
      #text(font: sans-font, size: 9.2pt, weight: "bold", fill: book-navy)[客观题标准答案速查]
      #v(4pt)
      #grid(
        columns: (1fr,) * cols,
        row-gutter: 4.5pt,
        column-gutter: 8pt,
        ..obj-qs.map(q => [
          #text(font: serif-font, size: 9.4pt, weight: "bold", fill: ink)[#q.number.]　#text(font: serif-font, size: 9.4pt, weight: "bold", fill: key-crimson)[#rich(q.answer.value)]
        ])
      )
    ]
  ])
}

#for sec in doc.exam_sections {
  block(above: 14pt, below: 7pt, sticky: true)[
    #text(font: serif-font, size: 11.5pt, weight: "bold", fill: ink)[
      #cn-num(sec.index)、#sec.title（共 #sec.total_points 分）
    ]
  ]
  for q in sec.questions {
    let is-obj = q.question_type in ("choice", "multi_choice", "true_false", "fill")
    let is-code = q.question_type == "code" or str(q.answer.value).contains("\n")
    keep([
      #block(width: 100%, above: 9pt, below: 9pt)[
        #block(above: 0pt, below: 4pt, sticky: true)[
          #text(font: serif-font, weight: "bold", fill: ink)[#q.number.]#h(3pt)#text(font: serif-font, fill: ink)[（#q.points 分）]#if is-obj [　*答案：*#answer(q, display-math: true)]
        ]
        #show-inline-figures(q.figures, max-h: 34mm, max-w: 70%)
        #if is-code {
          answer(q)
        }
        #solution(q, marks: true)
        #if not is-obj and not is-code {
          block(above: 4pt, below: 0pt, inset: (left: 2.6em))[
            *参考答案：*#answer(q, display-math: true)
          ]
        }
      ]
    ], limit: 155mm)
  }
}
