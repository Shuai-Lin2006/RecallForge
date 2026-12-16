// Offline Native Typst Vector Diagram Renderer (TermFinale Editorial System)
// Renders verified millimeter-space primitives produced by diagrams.py using pure Typst
// primitives and the document's SIL OFL open-license font stack — zero network fetches.

#import "design-tokens.typ": *

#let diag-color(name) = (
  ink: ink,
  navy: book-navy,
  crimson: key-crimson,
  muted: ink-muted,
  hairline: rule-hairline,
  white: rgb("ffffff"),
  ivory: tint-ivory,
  navy_tint: book-navy.transparentize(84%),
).at(name, default: ink)

#let diag-stroke(p) = {
  let w = p.at("stroke", default: 0.8)
  if w <= 0 {
    none
  } else {
    let paint = diag-color(p.at("color", default: "ink"))
    if p.at("dashed", default: false) {
      (paint: paint, thickness: w * 1pt, dash: "dashed")
    } else {
      w * 1pt + paint
    }
  }
}

#let render-diagram(scene, number: none, caption: none) = {
  let w = scene.width_mm * 1mm
  let h = scene.height_mm * 1mm
  let cap = if caption != none { caption } else { scene.caption }
  block(width: 100%, breakable: false, above: 7pt, below: 8pt)[
    #set par(first-line-indent: 0pt, justify: false)
    #align(center)[
      #box(width: w, height: h)[
        #for p in scene.primitives {
          let op = p.op
          if op == "line" {
            place(
              top + left,
              line(
                start: (p.x1 * 1mm, p.y1 * 1mm),
                end: (p.x2 * 1mm, p.y2 * 1mm),
                stroke: diag-stroke(p),
              ),
            )
          } else if op == "polyline" {
            if p.pts.len() >= 2 {
              let first = p.pts.first()
              let rest = p.pts.slice(1)
              place(
                top + left,
                curve(
                  stroke: diag-stroke(p),
                  curve.move((first.at(0) * 1mm, first.at(1) * 1mm)),
                  ..rest.map(pt => curve.line((pt.at(0) * 1mm, pt.at(1) * 1mm))),
                ),
              )
            }
          } else if op == "polygon" {
            if p.pts.len() >= 3 {
              let fill-c = if p.at("fill", default: none) != none {
                diag-color(p.fill)
              } else {
                none
              }
              place(
                top + left,
                polygon(
                  fill: fill-c,
                  stroke: diag-stroke(p),
                  ..p.pts.map(pt => (pt.at(0) * 1mm, pt.at(1) * 1mm)),
                ),
              )
            }
          } else if op == "circle" {
            let r = p.r * 1mm
            let fill-c = if p.at("fill", default: none) != none {
              diag-color(p.fill)
            } else {
              none
            }
            place(
              top + left,
              dx: p.x * 1mm - r,
              dy: p.y * 1mm - r,
              circle(radius: r, fill: fill-c, stroke: diag-stroke(p)),
            )
          } else if op == "rect" {
            let fill-c = if p.at("fill", default: none) != none {
              diag-color(p.fill)
            } else {
              none
            }
            let rad = p.at("radius", default: 0) * 1mm
            place(
              top + left,
              dx: p.x * 1mm,
              dy: p.y * 1mm,
              rect(
                width: p.w * 1mm,
                height: p.h * 1mm,
                radius: rad,
                fill: fill-c,
                stroke: diag-stroke(p),
              ),
            )
          } else if op == "textbox" {
            let sz = p.at("size", default: 7.6) * 1pt
            let col = diag-color(p.at("color", default: "ink"))
            let wt = if p.at("bold", default: false) { "bold" } else { "regular" }
            let fnt = if p.at("sans", default: false) { sans-font } else { serif-font }
            let al = if p.at("align", default: "center") == "left" {
              left + top
            } else if p.at("align", default: "center") == "center_top" {
              center + top
            } else {
              center + horizon
            }
            place(
              top + left,
              dx: p.x * 1mm,
              dy: p.y * 1mm,
              box(width: p.w * 1mm, height: p.h * 1mm)[
                #set par(first-line-indent: 0pt, justify: false, leading: 0.45em, spacing: 0.35em)
                #align(al, text(font: fnt, size: sz, weight: wt, fill: col, p.text.split("\n").map(line => [#line]).join(linebreak())))
              ],
            )
          } else if op == "label" {
            let sz = p.at("size", default: 8.0) * 1pt
            let col = diag-color(p.at("color", default: "ink"))
            let anc = p.at("anchor", default: "center")
            let body = text(font: serif-font, size: sz, fill: col, p.text)
            if anc == "left" {
              place(top + left, dx: p.x * 1mm, dy: p.y * 1mm - sz * 0.55, body)
            } else if anc == "right" {
              place(
                top + left,
                dx: p.x * 1mm - 18mm,
                dy: p.y * 1mm - sz * 0.55,
                box(width: 18mm, align(right, body)),
              )
            } else {
              place(
                top + left,
                dx: p.x * 1mm - 14mm,
                dy: p.y * 1mm - sz * 0.55,
                box(width: 28mm, align(center, body)),
              )
            }
          }
        }
      ]
      #if cap != none and cap != "" [
        #v(3pt)
        #text(font: serif-font, size: 8.5pt, fill: ink-muted)[
          #if number != none [*图 #number*　]#cap
        ]
      ]
    ]
  ]
}
