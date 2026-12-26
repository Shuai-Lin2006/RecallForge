"""Synthetic mechanics, digital logic, transient and calibration examples."""

import math
import unittest

from termfinale.contracts import DataTableBlock, DiagramTeachingBlock, DiagramSpec
from termfinale.diagrams import compile_diagram
from termfinale.engineering import table_scene


def worked(**spec):
    block = DiagramTeachingBlock(spec=spec)
    return compile_diagram(block.spec.model_dump())


def calibration(rows, mode="linear", **opts):
    return table_scene(
        DataTableBlock(
            caption="标定", headers=["浓度", "吸光度"], rows=rows, plot=mode, **opts
        )
    )


class Engineering(unittest.TestCase):
    def test_beam_equilibrium_and_moment_extrema(self):
        for support, load, peak, pos in (
            ("simple", dict(point_kn=9, at_m=2), 12, 2),
            ("simple", dict(udl_kn_m=2), 9, 3),
            ("cantilever", dict(point_kn=9, at_m=6), -54, 0),
            ("cantilever", dict(point_kn=9, at_m=2), -18, 0),
            ("cantilever", dict(udl_kn_m=2), -36, 0),
        ):
            with self.subTest(support=support, load=load):
                scene = worked(kind="beam", support=support, span_m=6, **load)
                r = scene["readings"]
                self.assertAlmostEqual(
                    r["left_kn"] + r.get("right_kn", 0), load.get("point_kn", 12)
                )
                self.assertEqual(r["moment_kn_m"], peak)
                self.assertEqual(r["peak_at_m"], pos)
                if support == "simple":
                    self.assertEqual(
                        6 * r["right_kn"],
                        load.get("point_kn", 12) * load.get("at_m", 3),
                    )
                shear, moment = [
                    p["pts"] for p in scene["primitives"] if p["op"] == "polyline"
                ][-2:]
                self.assertEqual(shear[0][1], shear[-1][1])
                self.assertEqual(moment[-1][1], 69)
                self.assertEqual(moment[0][1], 69 if support == "simple" else 78)

    def test_reject_ambiguous_beams(self):
        for load in (
            {},
            dict(point_kn=2),
            dict(point_kn=2, at_m=6),
            dict(point_kn=2, at_m=1, udl_kn_m=1),
            dict(udl_kn_m=-2),
        ):
            with self.assertRaises(ValueError):
                worked(kind="beam", support="simple", span_m=6, **load)

    def test_logic_all_states_and_custom_traces(self):
        for gate, result in dict(
            AND="0001",
            OR="0111",
            XOR="0110",
            NOT="10",
            XNOR="1001",
            NOR="1000",
            NAND="1110",
        ).items():
            scene = worked(kind="timing", gate=gate)
            self.assertEqual(scene["readings"]["Y"], result)
            self.assertEqual(
                "".join(
                    p["text"]
                    for p in scene["primitives"]
                    if p["op"] == "label" and p["color"] == "crimson"
                ),
                "Y" + result,
            )
        scene = worked(kind="timing", gate="XOR", a="00110110", b="01011100")
        self.assertEqual(scene["readings"]["Y"], "01101010")
        for gate, a, b in [
            ("NOT", "11", "10"),
            ("AND", "11", "1"),
            ("OR", "001", "11"),
            ("XOR", "1x", "11"),
        ]:
            with self.assertRaises(ValueError):
                worked(kind="timing", gate=gate, a=a, b=b)

    def test_rc_units_and_complementary_steps(self):
        for mode in ("charge", "discharge"):
            r = worked(
                kind="rc_response", mode=mode, r_ohm=2000, c_uf=100, voltage_v=5
            )["readings"]
            self.assertEqual(r["tau_ms"], 200)
            self.assertAlmostEqual(
                r["voltage_at_tau_v"],
                5 / math.e if mode == "discharge" else 5 - 5 / math.e,
            )

    def test_table_fit_and_interpolation(self):
        rows = [["0", "1"], ["1", "3"], ["2", "5"]]
        r = calibration(rows, inverse_y=4)["readings"]
        self.assertEqual(
            (r["slope"], r["intercept"], r["r_squared"], r["inverse_x"]), (2, 1, 1, 1.5)
        )
        for y in (0, 6):
            with self.assertRaisesRegex(ValueError, "标定区间"):
                calibration(rows, inverse_y=y)
        for bad in ("<0.1", "NaN", "1e-999", "—", "3 mL"):
            with self.assertRaises(ValueError):
                calibration([*rows, ["3", bad]])
        with self.assertRaises(ValueError):
            calibration([*rows, ["1", "3"]], "line")
        for mode in ("line", "scatter"):
            scene = calibration(rows, mode)
            self.assertEqual(sum(p["op"] == "circle" for p in scene["primitives"]), 3)
            self.assertNotIn("readings", scene)

    def test_worked_solutions_cannot_be_question_diagrams(self):
        for kind in ("beam", "rc_response", "timing"):
            with self.assertRaises(ValueError):
                DiagramSpec(kind=kind)
