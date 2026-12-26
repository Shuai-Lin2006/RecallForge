"""Exercise wiring limits, output integrity, truth tables and edge sampling."""

from hashlib import sha256
from itertools import product
import unittest
from xml.etree import ElementTree

from termfinale.analog import LESSONS, analog_diagram, parse_parts
from termfinale.circuits import render
from termfinale.contracts import AnalogTeachingBlock, DiagramSpec
from test_engineering import worked


class Electronics(unittest.TestCase):
    def test_all_presets_reproducible(self):
        digests = set()
        for name in LESSONS:
            parts = (
                ["OP U1 IN FB OUT", "R R1 FB GND", "R R2 OUT FB"]
                if name == "custom"
                else []
            )
            block = AnalogTeachingBlock(kind="analog", preset=name, parts=parts)
            fig = analog_diagram(block.preset, block.parts)
            raw = render(fig["topology"], {}, fig["netlist"])
            self.assertTrue(ElementTree.fromstring(raw).tag.endswith("svg"))
            self.assertEqual(sha256(raw).hexdigest(), fig["sha256"])
            digests.add(fig["sha256"])
        self.assertEqual(len(digests), 14)

    def test_custom_named_nodes_and_single_stage(self):
        for device in ("NPN", "PNP", "NMOS", "PMOS"):
            parts = [
                f"{device} Q1 C B E",
                "R RC VCC C",
                "R RE E GND",
                "C Cin IN B",
                "C CE E GND",
                "C Cout C OUT",
            ]
            fig = analog_diagram("custom", parts)
            svg = render("analog", {}, fig["netlist"])
            for name in ("Cin", "Cout", "Q1", "CE", "VCC"):
                self.assertIn(name.encode(), svg)
        for kind in ("R", "C", "L", "D", "ZD", "LED", "V", "I"):
            analog_diagram("custom", [f"{kind} X1 IN X", "R R1 X OUT"])
        parse_parts(["OP U1 IN OUT OUT"])
        for lines in (
            [],
            ["R R1 X GND"],
            ["R R1 IN OUT", "R R1 OUT GND"],
            ["OP U1 X Y"],
            ["R R1 IN IN"],
            ["D D1 IN VCC", "R R1 OUT GND"],
            ["D D1 <svg> OUT"],
            ["RES R1 IN OUT"],
        ):
            with self.assertRaises(ValueError):
                parse_parts(lines)

    def test_gains(self):
        for key, r, gain in (
            ("noninverting", dict(Rg=1000, Rf=2200), [3.2]),
            ("inverting", dict(Rin=1000, Rf=2200), [-2.2]),
            ("summing", dict(R1=1000, R2=2200, Rf=2200), [-2.2, -1]),
        ):
            self.assertEqual(analog_diagram(key, ohms=r)["gains"], gain)
        with self.assertRaises(ValueError):
            analog_diagram("inverting", ohms={"Rg": 1000})
        with self.assertRaises(ValueError):
            AnalogTeachingBlock(
                kind="analog", preset="inverting", ohms={"Rin": 0, "Rf": 10}
            )

    def test_expression_and_gray_code_map(self):
        scene = worked(kind="logic", expr="(A & B) | (~A & B)")
        self.assertEqual(scene["readings"]["sop"], "B")
        self.assertEqual(scene["readings"]["output_bits"], "0101")
        scene = worked(kind="logic", expr="(A & B) | (A & C) | (B & C)")
        self.assertEqual(scene["readings"]["minterms"], [3, 5, 6, 7])
        scene = worked(kind="logic", expr="(A ^ B) & (C | D)")
        truth = [(a ^ b) & (c | d) for a, b, c, d in product((0, 1), repeat=4)]
        self.assertEqual(scene["readings"]["output_bits"], "".join(map(str, truth)))
        cells = [
            p["fill"] == "navy_tint"
            for p in scene["primitives"]
            if p["op"] == "rect" and p["w"] == 11
        ]
        self.assertEqual(
            cells, [bool(truth[i * 4 + j]) for i in (0, 1, 3, 2) for j in (0, 1, 3, 2)]
        )
        for expr in [
            "AB | C",
            "A | B | C | D | E",
            "A &",
            "A(B)",
            "~~~~~~A",
            "A ** B",
            "__import__('os')",
        ]:
            with self.assertRaises(ValueError):
                worked(kind="logic", expr=expr)
        for kind in ("logic", "flipflop"):
            with self.assertRaises(ValueError):
                DiagramSpec(kind=kind)

    def test_flipflops(self):
        for edge in ("rising", "falling"):
            for device, inputs, initial, output in [
                ("D", dict(d="0110"), 1, "0110"),
                ("T", dict(t="1111"), 0, "1010"),
                ("JK", dict(j="011011", k="001111"), 0, "010010"),
            ]:
                scene = worked(
                    kind="flipflop", device=device, initial=initial, edge=edge, **inputs
                )
                self.assertEqual(scene["readings"]["q_after"], output)
                clk = next(p for p in scene["primitives"] if p["op"] == "polyline")
                self.assertEqual(clk["pts"][0][1] > clk["pts"][2][1], edge == "rising")
        for inputs in (
            dict(j="10"),
            dict(j="10", k="001"),
            dict(j="00", k="11", t="01"),
        ):
            with self.assertRaises(ValueError):
                worked(kind="flipflop", device="JK", initial=0, edge="rising", **inputs)
