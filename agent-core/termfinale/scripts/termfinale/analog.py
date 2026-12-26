"""Symbolic small-signal teaching schematics, not SPICE device simulations."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import re

# Captions describe only the illustrated circuit, never a source figure.
LESSONS = {
    "common_emitter": (
        "共射极放大电路",
        "从基极输入，集电极输出。在线性放大区的中频段，集电极电流增加时，RC 上的压降增大，输出电压降低。",
    ),
    "common_base": (
        "共基极放大电路",
        "CB 将基极交流旁路到地，信号从发射极输入，从集电极输出。注意交流接地和直流偏置的区别。",
    ),
    "emitter_follower": (
        "共集电极放大电路",
        "集电极直接接电源，从发射极取输出。中频小信号下，发射极电压随基极同向变化。",
    ),
    "common_source": (
        "NMOS 共源极放大电路",
        "栅极接分压偏置，从漏极取输出。在线性小信号近似下，漏极电流增大使 RD 上的压降增大。",
    ),
    "inverting": (
        "反相比例放大器",
        "输入电阻和反馈电阻汇合于反相端。理想运放在线性负反馈下，电压增益为 −Rf/Rin。",
    ),
    "noninverting": (
        "同相比例放大器",
        "从同相端输入，反相端接反馈分压点。理想运放在线性负反馈下，电压增益为 1 + Rf/Rg。",
    ),
    "follower": (
        "电压跟随器",
        "输出直接接回反相端。在线性工作范围内，理想电压增益为 1。",
    ),
    "integrator": (
        "反相积分器",
        "反馈支路是电容。正的恒定输入会使输出向负方向线性变化，实际运放达到饱和后不再满足积分关系。",
    ),
    "differentiator": (
        "反相微分器",
        "电容位于输入支路。理想条件下，输出正比于输入变化率的相反数，高频噪声也会被放大。",
    ),
    "summing": (
        "双输入反相加法器",
        "先列反相端的节点电流方程，两个输入各自经过一个电阻，反馈电阻承担两路电流之和。",
    ),
    "halfwave": (
        "半波整流电路",
        "左侧接交流输入。正半周达到导通条件时电流经二极管流向负载，负半周二极管截止。",
    ),
    "bridge": (
        "单相桥式整流电路",
        "交流输入接 A、B，负载接正负输出端。A 电势较高且导通时经过 D1、负载和 D4，反向半周经过 D2、负载和 D3。",
    ),
    "zener": (
        "稳压二极管并联稳压电路",
        "稳压管反向并联在负载两端，串联电阻用来限流。需另核对稳压管电流范围与功耗。",
    ),
    "custom": (
        "自定义电路 · 同名节点相连",
        "同名端点表示同一根导线，按节点名追踪各支路。运放省略电源脚，图中未评估工作点或器件额定值。",
    ),
}

_PINS = {
    "NPN": ("collector", "base", "emitter"),
    "PNP": ("collector", "base", "emitter"),
    "NMOS": ("drain", "gate", "source"),
    "PMOS": ("drain", "gate", "source"),
    "OP": ("in2", "in1", "out"),
}
_TWO = {
    "R": "Resistor",
    "C": "Capacitor",
    "L": "Inductor",
    "D": "Diode",
    "ZD": "Zener",
    "LED": "LED",
    "V": "SourceV",
    "I": "SourceI",
}
_ACTIVE = {
    "NPN": "BjtNpn",
    "PNP": "BjtPnp",
    "NMOS": "NMos",
    "PMOS": "PMos",
    "OP": "Opamp",
}
_PORTS = {"IN", "IN1", "IN2", "OUT", "VCC", "VDD", "VSS", "VEE", "GND"}


def parse_parts(lines):
    if not 1 <= len(lines) <= 12:
        raise ValueError("自定义接线须有 1–12 个元件")
    parts = []
    names = set()
    nodes = Counter()
    for i, line in enumerate(lines, 1):
        tokens = line.split()
        kind = tokens[0] if tokens else ""
        if kind not in _TWO and kind not in _PINS:
            raise ValueError(f"第 {i} 个元件类型不支持，参见 deliver.md")
        if len(tokens) != (5 if kind in _PINS else 4) or not all(
            re.fullmatch("[A-Za-z][A-Za-z0-9]{0,6}", t) for t in tokens[1:]
        ):
            raise ValueError(
                f"第 {i} 项须填器件类型、编号和正确数量的节点名（1–7 位字母数字）"
            )
        _, name, *nets = tokens
        if name in names:
            raise ValueError(f"重复元件编号 {name}")
        if len(set(nets)) != len(nets) and not (
            kind == "OP" and nets[0] != nets[1] and nets[1] == nets[2]
        ):
            raise ValueError(
                f"{name} 两个端点同名，请核对短接；不支持的特殊接法请用原图"
            )
        names.add(name)
        nodes.update(nets)
        parts.append((kind, name, nets))
    dangling = sorted(n for n, num in nodes.items() if num == 1 and n not in _PORTS)
    if dangling:
        raise ValueError("悬空节点或端口名有误：" + "、".join(dangling))
    seen = set(parts[0][2])
    for _ in parts:
        for _, _, nets in parts:
            if seen.intersection(nets):
                seen.update(nets)
    if seen != set(nodes):
        raise ValueError("支路完全断开，请检查节点名或拆图")
    return parts


def _wired_stage(d, e, parts):
    """Route one transistor stage only if every branch has an unambiguous lane."""
    active = [p for p in parts if p[0] in _ACTIVE]
    if len(active) != 1 or active[0][0] == "OP":
        return False
    kind, device, pins = active[0]
    upper, control, lower = pins if kind in ("NPN", "NMOS") else pins[::-1]
    if _PORTS.intersection(pins):
        return False
    groups = {n: [] for n in pins}
    for k, name, nets in parts:
        if k in _ACTIVE:
            continue
        near = set(nets).intersection(pins)
        if len(near) != 1:
            return False
        node = near.pop()
        end = nets[1] if node == nets[0] else nets[0]
        if end not in _PORTS:
            return False
        groups[node].append((end, k, name, nets[0] == node))
    lanes = {}
    for node, items in groups.items():
        for end, k, name, forward in sorted(items):
            if node == control:
                lane = (
                    "up"
                    if end in ("VCC", "VDD")
                    else "down"
                    if end in ("VSS", "VEE", "GND")
                    else "left"
                )
            else:
                lane = (
                    ("up" if node == upper else "down")
                    if end in ("VCC", "VDD", "VEE", "VSS", "GND")
                    else "right"
                )
            if (node, lane) in lanes:
                if node == control or lane == "right" or (node, "parallel") in lanes:
                    return False
                lane = "parallel"
            lanes[node, lane] = (end, k, name, forward)
    dev = d.add(
        getattr(e, _ACTIVE[kind])().theta(0).anchor("center").at((0, 0)).scale(1.5)
    )
    d.add(e.Label().at((1.1, 0)).label(device))
    for pin, node in zip(_PINS[kind], pins):
        a = dev.absanchors[pin]
        pos = (-3.6, a.y) if node == control else (0, 2 if node == upper else -2)
        d.add(e.Line().at(a).to(pos).dot())
        for (n, lane), (end, k, name, forward) in lanes.items():
            if n != node:
                continue
            start = pos
            if lane == "parallel":
                # Extend away from the signal branch; never cross the bias divider.
                start = (-1.85, pos[1])
                d.add(e.Line().at(pos).to(start))
                lane = "up" if node == upper else "down"
            dest = {
                "up": (start[0], 5.7),
                "down": (start[0], -5.7),
                "left": (-7, pos[1]),
                "right": (3.5, pos[1]),
            }[lane]
            u, v = (start, dest) if forward != (k == "V") else (dest, start)
            d.add(getattr(e, _TWO[k])().at(u).to(v).label(name, loc="top"))
            if end == "GND" and lane == "down":
                d.add(e.Ground().at(dest))
            else:
                loc = {"up": "top", "down": "bottom"}.get(lane, lane)
                d.add(e.Dot(open=True).at(dest).label(end, loc=loc, color="#17695e"))
    return True


def _custom(d, e, parts):
    if _wired_stage(d, e, parts):
        return
    # Net labels replace crossing wires. Each branch is drawn exactly once.
    for i, (kind, name, nets) in enumerate(parts):
        x, y = (i % 2) * 9, -(i // 2) * 4.2
        if kind in _TWO:
            a, b = (x - 1.65, y), (x + 1.65, y)
            # Schemdraw's positive voltage terminal is at end; I points start -> end.
            start, end = (b, a) if kind == "V" else (a, b)
            d.add(getattr(e, _TWO[kind])().at(start).to(end).label(name, loc="top"))
            for pos, node, side in zip((a, b), nets, ("left", "right")):
                d.add(e.Dot(open=True).at(pos).label(node, loc=side, color="#17695e"))
        else:
            op = kind == "OP"
            dev = d.add(
                getattr(e, _ACTIVE[kind])().theta(0).anchor("center").at((x, y))
            )
            d.add(e.Label().at((x, y + 1.55)).label(name))
            for pin, node in zip(_PINS[kind], nets):
                a = dev.absanchors[pin]
                right = pin == "out" if op else pin not in ("base", "gate")
                side = "right" if right else "left"
                d.add(
                    e.Line()
                    .at(a)
                    .to((x + (1.65 if right else -1.65), a.y))
                    .dot(open=True)
                    .label(node, loc=side, color="#17695e")
                )


def _opamp(d, e, preset, ohms):
    def label(name):
        if name not in ohms:
            return name
        r = ohms[name]
        value = f"{r / 1000:g} kΩ" if r >= 1000 else f"{r:g} Ω"
        return name + "  " + value

    op = d.add(e.Opamp().at((0, 0)).theta(0))
    node = (-1.4, op.in1.y)
    d.add(e.Line().at(node).to(op.in1).idot())
    d.add(e.Line().at(op.out).to((3.6, 0)).dot())
    d.add(e.Line().right().length(1.1).dot(open=True).label("OUT", loc="right"))
    d.add(e.Line().at(node).to((-1.4, 2.8)))
    if preset == "follower":
        feedback = e.Line()
    elif preset == "integrator":
        feedback = e.Capacitor().label("Cf")
    else:
        feedback = e.Resistor().label(label("Rf"))
    d.add(feedback.at((-1.4, 2.8)).to((3.6, 2.8)))
    d.add(e.Line().to((3.6, 0)))
    if preset in ("noninverting", "follower"):
        d.add(
            e.Line()
            .at(op.in2)
            .left()
            .length(2.6)
            .dot(open=True)
            .label("IN", loc="left")
        )
        if preset == "noninverting":
            d.add(e.Resistor().at(node).left().length(3.2).label(label("Rg")))
            d.add(e.Ground())
    else:
        d.add(e.Line().at(op.in2).left().length(0.55))
        d.add(e.Ground())
        for i in range(2 if preset == "summing" else 1):
            level = node[1] - 1.75 * i
            if i:
                d.add(e.Line().at(node).to((-1.4, level)))
            name = "R" + str(i + 1) if preset == "summing" else "Rin"
            part = (
                e.Capacitor().label("Cin")
                if preset == "differentiator"
                else e.Resistor().label(label(name))
            )
            tag = f"IN{i + 1}" if preset == "summing" else "IN"
            d.add(
                part.at((-1.4, level))
                .left()
                .length(3.7)
                .dot(open=True)
                .label(tag, loc="left")
            )


def _amplifier(d, e, preset):
    mos = preset == "common_source"
    follower = preset == "emitter_follower"
    cb = preset == "common_base"
    dev = d.add(
        (e.NMos() if mos else e.BjtNpn())
        .theta(0)
        .anchor("center")
        .at((0, 0))
        .scale(1.55)
    )
    top, control, bot = (
        (dev.drain, dev.gate, dev.source)
        if mos
        else (dev.collector, dev.base, dev.emitter)
    )
    d.add(e.Label().at((1.12, 0)).label("M1" if mos else "Q1"))
    d.add(e.Line().at(top).to((0, 1.9)).dot())
    part = e.Line() if follower else e.Resistor().label("RD" if mos else "RC")
    d.add(part.at((0, 1.9)).to((0, 4.65)))
    d.add(e.Line().left().length(3.3))
    d.add(e.Dot().at((0, 4.65)).label("VDD" if mos else "VCC", loc="top"))
    d.add(e.Resistor().at((-3.3, 4.65)).to((-3.3, control.y)).label("R1").dot())
    d.add(e.Resistor().down().length(4.65 + control.y).label("R2"))
    d.add(e.Ground())
    d.add(e.Line().at((-3.3, control.y)).to(control))
    d.add(e.Line().at(bot).to((0, -1.9)))
    d.add(e.Resistor().down().length(2.75).label("RS" if mos else "RE"))
    d.add(e.Ground())
    d.add(
        e.Capacitor()
        .at((-3.3, control.y))
        .left()
        .length(3)
        .label("CB" if cb else "Cin")
    )
    if cb:
        d.add(e.Ground())
        d.add(e.Dot().at((0, -1.9)))
        d.add(
            e.Capacitor()
            .at((0, -1.9))
            .right()
            .length(3)
            .dot(open=True)
            .label("Cin")
            .label("IN", loc="right")
        )
    else:
        d.add(e.Dot(open=True).label("IN", loc="left"))
    out = (0, -1.9 if follower else 1.9)
    d.add(e.Dot().at(out))
    d.add(
        e.Capacitor()
        .at(out)
        .right()
        .length(3)
        .dot(open=True)
        .label("Cout")
        .label("OUT", loc="right")
    )


def _rectifier(d, e, preset):
    if preset == "bridge":
        a, b, hi, lo = (-3.5, 0), (3.5, 0), (0, 2.25), (0, -2.25)
        for i, (u, v) in enumerate(((a, hi), (b, hi), (lo, a), (lo, b)), 1):
            d.add(e.Diode().at(u).to(v).label(f"D{i}"))
        for pos, tag, side in [
            (a, "A", "left"),
            (b, "B", "right"),
            (hi, "+", "top"),
            (lo, "−", "bottom"),
        ]:
            d.add(e.Dot().at(pos).label(tag, loc=side))
        d.add(e.Line().at(hi).to((6, 2.25)))
        d.add(e.Resistor().down().length(4.5).label("RL"))
        d.add(e.Line().to(lo))
    else:
        zener = preset == "zener"
        part = e.Resistor().label("Rs") if zener else e.Diode().label("D1")
        d.add(part.at((0, 0)).right().length(3.2))
        d.add(e.Dot(open=True).at((0, 0)).label("IN", loc="left"))
        d.add(e.Ground().at((0, -3)))
        d.add(e.Line().at((0, -3)).to((6, -3)))
        d.add(e.Line().at((3.2, 0)).to((6, 0)).dot())
        d.add(e.Resistor().at((6, 0)).to((6, -3)).label("RL").dot())
        if zener:
            d.add(e.Zener().at((3.2, -3)).to((3.2, 0)).idot().dot())
        d.add(
            e.Line()
            .at((6, 0))
            .right()
            .length(1)
            .dot(open=True)
            .label("OUT", loc="right")
        )


def render_analog(spec):
    import schemdraw
    import schemdraw.elements as e

    preset = spec["preset"]
    d = schemdraw.Drawing(canvas="svg", show=False, fontsize=12, unit=3)
    if preset == "custom":
        _custom(d, e, parse_parts(spec["parts"]))
    elif preset in (
        "common_emitter",
        "common_base",
        "common_source",
        "emitter_follower",
    ):
        _amplifier(d, e, preset)
    elif preset in ("halfwave", "bridge", "zener"):
        _rectifier(d, e, preset)
    else:
        _opamp(d, e, preset, spec.get("ohms", {}))
    return d.get_imagedata("svg")


def analog_diagram(preset, parts=None, note=None, ohms=None):
    caption, reading = LESSONS[preset]
    spec = dict(preset=preset, parts=parts or [], ohms=ohms or {})
    gains = []
    if ohms:
        inputs = {
            "inverting": ["Rin"],
            "noninverting": ["Rg"],
            "summing": ["R1", "R2"],
        }.get(preset)
        if not inputs or set(ohms) != {"Rf", *inputs}:
            raise ValueError(
                "ohms 只支持反相 Rin,Rf、同相 Rg,Rf、加法 R1,R2,Rf，单位 Ω"
            )
        for name in inputs:
            ratio = ohms["Rf"] / ohms[name]
            gains.append(1 + ratio if preset == "noninverting" else -ratio)
        coeff = "、".join(f"{g:.6g}" for g in gains)
        label = "两路增益依次为 " if len(gains) > 1 else "电压增益为 "
        note = (note or reading) + " " + label + coeff + "。"

    digest = sha256(render_analog(spec)).hexdigest()
    return dict(
        origin="schemdraw",
        topology="analog",
        netlist=spec,
        values={},
        caption=caption,
        note=note or reading,
        gains=gains,
        sha256=digest,
        file=f"diagram-{digest}.svg",
    )
