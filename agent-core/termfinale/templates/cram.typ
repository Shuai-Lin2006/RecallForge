#import "reading.typ": *
#show: edition.with("考前速记与专项训练")
#title-line(doc.meta.title, eyebrow: doc.meta.course + " · 考前速记与专项训练")
#set text(size: size-cram-body)
#set par(leading: 0.64em, spacing: 0.65em)

#credit()
#heading(level: 2)[核心结论与易错辨析]
#for ch in doc.chapters {
  for s in ch.sections {
    keep([
      #block(
        width: 100%,
        above: 5pt,
        below: 5pt,
        inset: (left: 8.5pt, right: 4pt, y: 4.5pt),
        stroke: (left: 1.6pt + cram-slate, rest: none),
      )[
        #text(font: sans-font, weight: "bold", fill: cram-slate)[#rich(s.topic)]　#if s.rule_summary != s.topic [#rich(s.rule_summary)]
        #if s.trap != "" and s.trap != s.rule_summary {
          v(3pt)
          text(font: serif-font, size: 9pt, fill: key-crimson)[*易错：*#rich(s.trap)]
        }
        #for pb in s.blocks.filter(b => b.kind == "pattern") {
          v(3pt)
          text(font: serif-font, size: 9pt, fill: book-navy)[*破题特征（#rich(pb.title)）：*#rich(pb.cue)]
        }
      ]
    ])
  }
}

#let focus-rows = doc.plan_topics.filter(t =>
  t.mastery == "薄弱" or t.root_cause_prereqs.len() > 0
).map(t => (
  t.topic,
  t.mastery,
  if t.root_cause_prereqs.len() > 0 { "先补：" + t.root_cause_prereqs.join("、") } else { "直攻本节" },
  if t.recommended_level != none { "L" + str(t.recommended_level) + " · " + t.method } else { t.method },
))
#if focus-rows.len() > 0 {
  heading(level: 2)[考前复习建议]
  three-line-table(("薄弱/受阻考点", "复习状态", "待查先修", "建议切入动作"), focus-rows, col-widths: (28%, 18%, 24%, 30%))
}

#let fsrs-cards = doc.schedule.map(d => d.tasks.filter(t => "card" in t).map(t => (str(d.day), t.topic, t.card, str(t.due).slice(0, 16)))).flatten().chunks(4)
#if fsrs-cards.len() > 0 {
  heading(level: 2)[考前间隔回忆卡片清单]
  three-line-table(("安排日", "考点", "卡片标识", "到期时间"), fsrs-cards, col-widths: (16mm, 1fr, 1fr, 34mm))
}

#if doc.meta.exam_format == "开卷" {
  heading(level: 2)[开卷速查原文定位表]
  three-line-table(("考点", "材料位置"), doc.chapters.map(c => c.sections.map(s =>
    (s.topic, s.citations.map(c => c.file + " " + c.location).dedup().join("、"))
  )).flatten().chunks(2))
}

#if doc.drills.len() > 0 {
  heading(level: 2)[专项变式训练]
  for q in doc.drills {
    keep([
      #block(above: 9pt, below: 9pt)[
        #grid(
          columns: (auto, 1fr),
          column-gutter: 5pt,
          align: (left + top, left + top),
          text(font: serif-font, weight: "bold", fill: ink)[#q.number.],
          [#problem(q, display-math: true)],
        )
      ]
    ], limit: 135mm)
  }
  pagebreak(weak: true)
  title-line("专项训练参考解析", eyebrow: doc.meta.course + " · 自测核对")
  for q in doc.drills {
    keep([
      #block(above: 10pt, below: 4pt, sticky: true)[
        #text(font: serif-font, weight: "bold", fill: book-navy)[#q.number.]　#text(font: sans-font, size: 8.8pt, fill: ink-muted)[（#rich(q.topic)）]
        #if q.question_type in ("choice", "multi_choice", "true_false", "fill") [　#answer(q, display-math: true)]
      ]
      #solution(q, marks: true)
      #if q.question_type not in ("choice", "multi_choice", "true_false", "fill") {
        block(above: 3pt, below: 2pt)[#text(font: sans-font, weight: "bold", fill: ink)[答：]#answer(q, display-math: true)]
      }
    ])
  }
}
