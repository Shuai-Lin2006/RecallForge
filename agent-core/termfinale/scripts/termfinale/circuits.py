"""Constrained circuit models + General Declarative Netlist MNA Solver & Schemdraw Renderer.

Supports 6 classic single-formula templates AND an arbitrary declarative DC netlist
solved deterministically via exact SymPy Modified Nodal Analysis (MNA).
Also materializes verified RDKit 2D molecular SVG diagrams alongside circuit schematics.
"""

from __future__ import annotations

import json
from hashlib import sha256
from typing import Any

_MODELS = {
    "series_current": {
        "caption": "双电阻串联电路",
        "formula": "V / (R1 + R2)",
        "unit": "A",
        "var_units": {"V": "V", "R1": "Ω", "R2": "Ω"},
    },
    "parallel_current": {
        "caption": "双电阻并联电路",
        "formula": "V / R1 + V / R2",
        "unit": "A",
        "var_units": {"V": "V", "R1": "Ω", "R2": "Ω"},
    },
    "voltage_divider": {
        "caption": "双电阻串联分压电路",
        "formula": "V * R2 / (R1 + R2)",
        "unit": "V",
        "var_units": {"V": "V", "R1": "Ω", "R2": "Ω"},
    },
    "series_parallel_current": {
        "caption": "串并联混合电阻电路",
        "formula": "V / (R1 + (R2 * R3) / (R2 + R3))",
        "unit": "A",
        "var_units": {"V": "V", "R1": "Ω", "R2": "Ω", "R3": "Ω"},
    },
    "rc_time_constant": {
        "caption": "一阶 RC 串联电路",
        "formula": "R * C",
        "unit": "ms",
        "var_units": {"R": "Ω", "C": "uF"},
    },
    "wheatstone_balance": {
        "caption": "惠斯通电桥平衡电路",
        "formula": "R2 * R3 / R1",
        "unit": "Ω",
        "var_units": {"R1": "Ω", "R2": "Ω", "R3": "Ω"},
    },
    "netlist": {
        "caption": "通用声明式直流电路网络",
        "formula": "MNA",
        "unit": "V",
        "var_units": {},
    },
}

CIRCUIT_TOPOLOGIES = tuple(_MODELS.keys())

# Port equivalents are lecture illustrations, not additional numeric answer verifiers.
_DRAWINGS = {
    **_MODELS,
    "thevenin": {"caption": "戴维南等效电路", "var_units": {"V": "V", "R": "Ω"}},
    "norton": {"caption": "诺顿等效电路", "var_units": {"I": "A", "R": "Ω"}},
}


def _is_gnd(node: str) -> bool:
    return str(node).strip().lower() in ("0", "gnd", "ground")


def solve_netlist_mna(netlist: dict[str, Any]) -> dict[str, Any]:
    """Solve any linear DC netlist (V, I, R) exactly via SymPy Modified Nodal Analysis."""
    from sympy import Matrix, Rational

    comps = netlist.get("components") or []
    query = netlist.get("query") or {}
    if not 2 <= len(comps) <= 24:
        raise ValueError("网表元件数量须在 2–24 之间")

    non_gnd: list[str] = []
    v_sources: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    parsed: list[dict[str, Any]] = []
    for c in comps:
        kind = str(c.get("kind") or "").upper()
        name = str(c.get("name") or "").strip()
        n1 = str(c.get("n1") or "").strip()
        n2 = str(c.get("n2") or "").strip()
        val = Rational(str(c.get("value")))
        if kind not in ("V", "I", "R") or not name or name in seen_names:
            raise ValueError(f"网表元件定义非法或重名：{c}")
        if kind == "R" and val <= 0:
            raise ValueError(f"电阻 {name} 阻值须为正数")
        seen_names.add(name)
        item = {"kind": kind, "name": name, "n1": n1, "n2": n2, "value": val}
        parsed.append(item)
        for nd in (n1, n2):
            if not _is_gnd(nd) and nd not in non_gnd:
                non_gnd.append(nd)
        if kind == "V":
            v_sources.append(item)

    if not non_gnd:
        raise ValueError("网表至少须包含 1 个非接地节点与参考地（0/GND）")

    n_nodes = len(non_gnd)
    n_vs = len(v_sources)
    node_idx = {nd: i for i, nd in enumerate(non_gnd)}
    dim = n_nodes + n_vs
    a_mat = Matrix.zeros(dim, dim)
    z_vec = Matrix.zeros(dim, 1)

    for c in parsed:
        i1 = None if _is_gnd(c["n1"]) else node_idx[c["n1"]]
        i2 = None if _is_gnd(c["n2"]) else node_idx[c["n2"]]
        if c["kind"] == "R":
            g = Rational(1, 1) / c["value"]
            if i1 is not None:
                a_mat[i1, i1] += g
            if i2 is not None:
                a_mat[i2, i2] += g
            if i1 is not None and i2 is not None:
                a_mat[i1, i2] -= g
                a_mat[i2, i1] -= g
        elif c["kind"] == "I":
            # Current flows from n1 -> n2 (leaves n1, enters n2)
            if i1 is not None:
                z_vec[i1, 0] -= c["value"]
            if i2 is not None:
                z_vec[i2, 0] += c["value"]

    for k, vs in enumerate(v_sources):
        row = n_nodes + k
        i1 = None if _is_gnd(vs["n1"]) else node_idx[vs["n1"]]
        i2 = None if _is_gnd(vs["n2"]) else node_idx[vs["n2"]]
        if i1 is not None:
            a_mat[i1, row] += 1
            a_mat[row, i1] += 1
        if i2 is not None:
            a_mat[i2, row] -= 1
            a_mat[row, i2] -= 1
        z_vec[row, 0] = vs["value"]

    if a_mat.det() == 0:
        raise ValueError("网表电路奇异（可能存在悬空节点、电压源短路或无参考地）")
    sol = a_mat.LUsolve(z_vec)
    node_v = {nd: sol[node_idx[nd], 0] for nd in non_gnd}
    vs_i = {vs["name"]: sol[n_nodes + k, 0] for k, vs in enumerate(v_sources)}

    def v_of(nd: str):
        return Rational(0, 1) if _is_gnd(nd) else node_v[nd]

    q_kind = str(query.get("kind") or "node_voltage").lower()
    target = str(query.get("target") or non_gnd[0]).strip()
    comp_map = {c["name"]: c for c in parsed}

    if q_kind == "node_voltage":
        if target not in node_v:
            raise ValueError(f"查询节点不存在：{target}")
        val_exact = node_v[target]
        unit = "V"
        expr_str = str(val_exact)
    elif q_kind == "branch_current":
        c = comp_map.get(target)
        if c is None:
            raise ValueError(f"查询支路元件不存在：{target}")
        if c["kind"] == "R":
            val_exact = (v_of(c["n1"]) - v_of(c["n2"])) / c["value"]
        elif c["kind"] == "I":
            val_exact = c["value"]
        else:
            val_exact = -vs_i[c["name"]]
        unit = "A"
        expr_str = str(val_exact)
    elif q_kind == "power":
        c = comp_map.get(target)
        if c is None or c["kind"] != "R":
            raise ValueError(f"功率查询目标须为网表电阻：{target}")
        dv = v_of(c["n1"]) - v_of(c["n2"])
        val_exact = (dv * dv) / c["value"]
        unit = "W"
        expr_str = str(val_exact)
    else:
        raise ValueError(f"不支持的网表查询类型：{q_kind}")

    return {
        "exact_expr": expr_str,
        "float_value": float(val_exact),
        "unit": unit,
        "node_voltages": {k: float(v) for k, v in node_v.items()},
        "query": {"kind": q_kind, "target": target},
    }


def render_netlist(netlist: dict[str, Any]) -> bytes:
    """Render an arbitrary declarative DC netlist as a clean multi-node Schemdraw SVG."""
    import schemdraw
    import schemdraw.elements as elm

    comps = netlist.get("components") or []
    non_gnd: list[str] = []
    for c in comps:
        for nd in (str(c["n1"]), str(c["n2"])):
            if not _is_gnd(nd) and nd not in non_gnd:
                non_gnd.append(nd)

    d = schemdraw.Drawing(canvas="svg", show=False, fontsize=11, unit=4)
    # Place non-ground nodes horizontally along top rail y=4, ground rail along y=0
    x_pos = {nd: float(i * 5) for i, nd in enumerate(non_gnd)}
    # Draw ground rail spanning all columns
    max_x = max(5.0, (len(non_gnd) - 1) * 5.0)
    d += elm.Line().at((0, 0)).to((max_x, 0))
    d += elm.Ground().at((0, 0))

    # Track parallel edges between same unordered node pair to offset cleanly
    pair_counts: dict[tuple[str, str], int] = {}

    def _unit_sym(kind: str) -> str:
        return {"V": "V", "I": "A", "R": "Ω"}[kind]

    for c in comps:
        kind = str(c["kind"]).upper()
        name = str(c["name"])
        val = c["value"]
        lbl = f"{name}  {val} {_unit_sym(kind)}"
        n1, n2 = str(c["n1"]), str(c["n2"])
        key = tuple(sorted((("GND" if _is_gnd(n1) else n1), ("GND" if _is_gnd(n2) else n2))))
        occ = pair_counts.get(key, 0)
        pair_counts[key] = occ + 1

        # Case 1: Vertical branch between non-ground node and GND
        if _is_gnd(n1) ^ _is_gnd(n2):
            hi = n2 if _is_gnd(n1) else n1
            bx = x_pos[hi] + occ * 2.2
            if occ > 0:
                d += elm.Line().at((x_pos[hi], 4)).to((bx, 4))
                d += elm.Line().at((x_pos[hi], 0)).to((bx, 0))
            if kind == "V":
                # Positive terminal at n1; if n1 is hi, draw up from (bx,0) to (bx,4)
                if not _is_gnd(n1):
                    d += elm.SourceV().at((bx, 0)).to((bx, 4)).label(lbl, loc="top")
                else:
                    d += elm.SourceV().at((bx, 4)).to((bx, 0)).label(lbl, loc="top")
            elif kind == "I":
                if not _is_gnd(n1):
                    d += elm.SourceI().at((bx, 4)).to((bx, 0)).label(lbl, loc="top")
                else:
                    d += elm.SourceI().at((bx, 0)).to((bx, 4)).label(lbl, loc="top")
            else:
                d += elm.Resistor().at((bx, 4)).to((bx, 0)).label(lbl, loc="bottom")
        else:
            # Case 2: Horizontal/bridging branch between two non-ground nodes
            x1, x2 = x_pos[n1], x_pos[n2]
            span = abs(x2 - x1)
            by = 4.0 + occ * 2.2 + (2.0 if span > 5.5 else 0.0)
            if by > 4.0:
                d += elm.Line().at((x1, 4)).to((x1, by))
                d += elm.Line().at((x2, 4)).to((x2, by))
            if kind == "V":
                d += elm.SourceV().at((x2, by)).to((x1, by)).label(lbl, loc="top")
            elif kind == "I":
                d += elm.SourceI().at((x1, by)).to((x2, by)).label(lbl, loc="top")
            else:
                d += elm.Resistor().at((x1, by)).to((x2, by)).label(lbl, loc="top")

    # Label non-ground nodes cleanly
    for nd, nx_x in x_pos.items():
        d += elm.Dot().at((nx_x, 4)).label(f"N{nd}", loc="top", ofst=0.25)

    return d.get_imagedata("svg")


def inputs(spec):
    topology = spec["circuit"]
    if topology == "netlist":
        netlist = spec.get("netlist")
        if not isinstance(netlist, dict) or spec["verifier"] != "numeric_unit":
            raise ValueError("通用网表电路须使用 numeric_unit 并提供 netlist 对象")
        if any(spec.get(k) for k in ("formula_expr", "expr", "var_units", "expected_unit")):
            raise ValueError("电路题由网表自动求值及定单位，不得另填 formula_expr/expected_unit")
        solved = solve_netlist_mna(netlist)
        return dict(
            spec,
            formula_expr="MNA_VAL * 1",
            vars={"MNA_VAL": solved["float_value"]},
            var_units={"MNA_VAL": solved["unit"]},
            expected_unit=solved["unit"],
            _mna_exact=solved["exact_expr"],
            _mna_solved=solved,
        )

    values = spec.get("vars") or {}
    model = _MODELS.get(topology)
    if (
        model is None
        or spec["verifier"] != "numeric_unit"
        or set(values) != set(model["var_units"])
        or any(type(x) is not int or not 1 <= x <= 99999 for x in values.values())
    ):
        need = "、".join(model["var_units"]) if model else "V、R1、R2"
        raise ValueError(f"电路题须给定正整数 {need}（上限 99999）")
    if any(spec.get(k) for k in ("formula_expr", "expr", "var_units", "expected_unit")):
        raise ValueError("电路题由拓扑决定公式及单位，不得另填")
    return dict(
        spec,
        formula_expr=model["formula"],
        expected_unit=model["unit"],
        var_units=dict(model["var_units"]),
    )


def stem(spec):
    topology = spec["circuit"]
    if topology == "netlist":
        netlist = spec["netlist"]
        comps = netlist.get("components") or []
        parts = []
        unit_map = {"V": "V", "I": "A", "R": "Ω"}
        for c in comps:
            k = str(c["kind"]).upper()
            parts.append(f"{c['name']} = {c['value']} {unit_map[k]}（接节点 {c['n1']}–{c['n2']}）")
        q = netlist.get("query") or {}
        q_desc = {
            "node_voltage": f"节点 N{q.get('target')} 对地电压",
            "branch_current": f"元件 {q.get('target')} 的支路电流",
            "power": f"电阻 {q.get('target')} 消耗的电功率",
        }.get(str(q.get("kind") or "node_voltage"), "目标电参量")
        return f"如图所示直流电路网络中，已知 {'、'.join(parts)}（节点 0 为参考地）。求 {q_desc}，注明单位。"

    values = inputs(spec)["vars"]
    if topology == "series_current":
        return (
            f"如图所示，理想直流电源电压为 {values['V']} V，"
            f"电阻 R1 = {values['R1']} Ω 与 R2 = {values['R2']} Ω 串联。求电源输出的总电流，注明单位。"
        )
    if topology == "parallel_current":
        return (
            f"如图所示，理想直流电源电压为 {values['V']} V，"
            f"电阻 R1 = {values['R1']} Ω 与 R2 = {values['R2']} Ω 并联。求电源输出的总电流，注明单位。"
        )
    if topology == "voltage_divider":
        return (
            f"如图所示，理想直流电源电压为 {values['V']} V，"
            f"电阻 R1 = {values['R1']} Ω 与 R2 = {values['R2']} Ω 串联构成分压电路。求电阻 R2 两端的输出电压，注明单位。"
        )
    if topology == "series_parallel_current":
        return (
            f"如图所示，理想直流电源电压为 {values['V']} V，"
            f"电阻 R1 = {values['R1']} Ω 与并联支路（R2 = {values['R2']} Ω、R3 = {values['R3']} Ω）串联。求电源输出的总电流，注明单位。"
        )
    if topology == "rc_time_constant":
        return (
            f"如图所示，一阶 RC 串联电路中电阻 R = {values['R']} Ω、电容 C = {values['C']} μF。"
            f"求该电路的时间常数 τ，注明单位。"
        )
    return (
        f"如图所示，惠斯通电桥处于平衡状态（检流计无电流），已知 R1 = {values['R1']} Ω、"
        f"R2 = {values['R2']} Ω、R3 = {values['R3']} Ω。求未知桥臂电阻 Rx，注明单位。"
    )


def render(topology, values, netlist=None):
    if topology == "analog":
        from .analog import render_analog
        return render_analog(netlist)
    if topology == "netlist":
        return render_netlist(netlist or {})

    import schemdraw
    import schemdraw.elements as elm

    def label(name):
        if not values:
            return {"V": "Vs", "I": "Is"}.get(name, name)
        unit = _DRAWINGS[topology]["var_units"][name].replace("uF", "μF")
        prefix = "" if name in ("V", "I") else name + "  "
        return f"{prefix}{values[name]} {unit}"

    d = schemdraw.Drawing(canvas="svg", show=False, fontsize=12, unit=4)
    if topology in ("thevenin", "norton"):
        if topology == "thevenin":
            d += elm.SourceV().up().label(label("V"))
            d += elm.Resistor().right().label(label("R"))
        else:
            d += elm.SourceI().up().label(label("I"))
            d += elm.Line().right().dot()
            d.push()
            d += elm.Resistor().down().label(label("R")).dot()
            d.pop()
        d += elm.Line().right().length(1.8).dot(open=True).label("a", loc="right")
        d += elm.Line().at((0, 0)).right().length(5.8).dot(open=True).label("b", loc="right")
    elif topology == "series_current":
        d += elm.SourceV().up().label(label("V"))
        d += elm.Resistor().right().label(label("R1"))
        d += elm.Resistor().down().label(label("R2"))
        d += elm.Line().left()
    elif topology == "parallel_current":
        d += elm.SourceV().up().label(label("V"))
        d += elm.Line().right().dot()
        d.push()
        d += elm.Resistor().down().label(label("R1"))
        d += elm.Dot()
        d += elm.Line().left()
        d.pop()
        d += elm.Line().right()
        d += elm.Resistor().down().label(label("R2"))
        d += elm.Line().left()
    elif topology == "voltage_divider":
        d += elm.SourceV().up().label(label("V"))
        d += elm.Resistor().right().label(label("R1"))
        d += elm.Dot()
        d.push()
        d += elm.Resistor().down().label(label("R2"))
        d += elm.Dot()
        d.push()
        d += elm.Line().right().length(1.8).dot(open=True)
        d.pop()
        d += elm.Line().left()
        d.pop()
        d += elm.Line().right().length(1.8).dot(open=True).label("Vout", loc="right")
    elif topology == "series_parallel_current":
        d += elm.SourceV().up().label(label("V"))
        d += elm.Resistor().right().label(label("R1")).dot()
        d.push()
        d += elm.Resistor().down().label(label("R2"))
        d += elm.Dot()
        d += elm.Line().left()
        d.pop()
        d += elm.Line().right()
        d += elm.Resistor().down().label(label("R3"))
        d += elm.Line().left()
    elif topology == "rc_time_constant":
        d += elm.SourceV().up().label("Vs")
        d += elm.Resistor().right().label(label("R"))
        d += elm.Capacitor().down().label(label("C"))
        d += elm.Line().left()
    elif topology == "wheatstone_balance":
        # Clean full-height H-bridge: Vs spans height 8 on left; R1/R3 at x=4, R2/Rx at x=10; G across (4,4)->(10,4)
        d += elm.SourceV().up().length(8).label("Vs")
        d += elm.Line().right().length(4).dot()
        d.push()
        d += elm.Resistor().down().length(4).label(label("R1"), loc="top").dot()
        d.push()
        d += elm.MeterA().right().length(6).label("G (I=0)", loc="top")
        d.pop()
        d += elm.Resistor().down().length(4).label(label("R3"), loc="top").dot()
        d += elm.Line().left().length(4)
        d.pop()
        d += elm.Line().right().length(6)
        d += elm.Resistor().down().length(4).label(label("R2"), loc="bottom").dot()
        d += elm.Resistor().down().length(4).label("Rx  ?", loc="bottom")
        d += elm.Line().left().length(6)
    else:
        raise ValueError(f"不支持的电路拓扑: {topology}")
    return d.get_imagedata("svg")


def describe(spec):
    topology = spec["circuit"]
    if topology == "netlist":
        netlist = json.loads(json.dumps(spec["netlist"], sort_keys=True))
        raw = render_netlist(netlist)
        digest = sha256(raw).hexdigest()
        return dict(
            origin="schemdraw",
            topology="netlist",
            values={},
            netlist=netlist,
            sha256=digest,
            file=f"diagram-{digest}.svg",
            caption=str(netlist.get("caption") or _MODELS["netlist"]["caption"]),
        )
    values = spec["vars"]
    digest = sha256(render(topology, values)).hexdigest()
    return dict(
        origin="schemdraw",
        topology=topology,
        values=values,
        sha256=digest,
        file=f"diagram-{digest}.svg",
        caption=_DRAWINGS[topology]["caption"],
    )


_READING = {
    "thevenin": "从 a 端向左看，内阻与电压源串联。端口开路时没有电流，内阻上没有压降。",
    "norton": "沿 a、b 两端向左看，内阻与电流源并联。端口短路时，内阻两端电压为零。",
    "series_current": "从电源正端沿回路走一圈，电流依次通过 R1、R2，中间没有分支。",
    "parallel_current": "沿上下两条导线分别找共同节点。两支路跨接在同一对节点上，因此电压相同。",
    "voltage_divider": "先找右侧两个开口端，输出电压取自 R2 两端。空载时增大 R2，输出电压怎样变？",
    "series_parallel_current": "从 R1 右端跟踪两条支路。先合并并联的 R2 和 R3，再与 R1 串联。",
    "rc_time_constant": "从电源沿 R 走到电容上端。电源接通后，电容两端电压不能突变。",
    "wheatstone_balance": "电桥平衡时，中间支路电流为零。比较左右两个分压点的电势，列出平衡条件。",
}


def lecture_diagram(topology, values, note=None):
    expected = _DRAWINGS[topology]["var_units"]
    if values and values.keys() != expected.keys():
        raise ValueError(f"{topology} 请完整填写 {', '.join(expected)}，无数值时省略 values 画符号图")
    # Avoid silently rounding the supplied component values in the artwork.
    normalized = {k: int(v) if v == int(v) else v for k, v in values.items()}
    diagram = describe({"circuit": topology, "vars": normalized})
    diagram["note"] = note or _READING[topology]
    return diagram


def materialize(checked, work, lecture_diagrams=()):
    from .chem_rdkit import render_molecule_svg

    files = {}
    questions = [item.get("diagram") for item in checked.values()]
    for diagram in [*questions, *lecture_diagrams]:
        if not diagram:
            continue
        if diagram.get("origin") == "rdkit":
            raw = render_molecule_svg(diagram["smiles"])
            digest = sha256(raw).hexdigest()
            name = f"mol-{digest}.svg"
        else:
            raw = render(diagram["topology"], diagram.get("values"), diagram.get("netlist"))
            digest = sha256(raw).hexdigest()
            name = f"diagram-{digest}.svg"
        if (digest, name) != (diagram["sha256"], diagram["file"]):
            raise ValueError("矢量图与校验时不符")
        if name not in files:
            with (work / name).open("xb") as f:
                f.write(raw)
            files[name] = digest
    return files
