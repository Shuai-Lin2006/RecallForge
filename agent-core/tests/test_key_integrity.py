"""Grading invariants for precision, admissible answers and task identity."""

import math
import unittest
from importlib.util import find_spec

from termfinale.assessment import task_digest
from termfinale.verifiers import grade_submission, verify_assessment


class KeyIntegrity(unittest.TestCase):
    def key(self, spec, answer):
        result = verify_assessment(spec, answer)
        self.assertEqual(result["status"], "verified")
        self.assertTrue(grade_submission(result, answer))
        self.assertTrue(grade_submission(result, result["expected"]))
        return result

    def test_labeled_solutions_follow_variables(self):
        spec = dict(
            verifier="sympy_linalg",
            linalg_op="solve",
            matrix=[[1, 0], [0, 1]],
            rhs_vector=[2, 3],
        )
        r = self.key(spec, "x2 = 3, x1 = 2")
        self.assertTrue(grade_submission(r, "y=3 x=2"))
        for value in ("x2=2,x1=3", "x=2,x=3", "x=2,3", "2,1/0", "2,3,4"):
            self.assertFalse(grade_submission(r, value))
        self.assertEqual(verify_assessment(spec, "x2=2,x1=3")["status"], "wrong")

    def test_admissible_probability(self):
        spec = dict(
            verifier="stats_prob", stats_op="binomial_pmf", params=dict(n=3, k=3, p=1)
        )
        r = self.key(spec, "100%")
        self.assertFalse(grade_submission(r, "100.1%"))
        self.assertEqual(verify_assessment(spec, "1.001")["status"], "wrong")
        with self.assertRaisesRegex(ValueError, "浮点"):
            verify_assessment(dict(spec, params=dict(n=200, k=200, p=1e-10)), "0")

    def test_formula_aliases_in_history(self):
        base = dict(verifier="scipy_stats", scipy_op="quad", params=dict(a=0, b=1))
        first = task_digest(dict(base, formula_expr="x*x"))
        self.assertEqual(first, task_digest(dict(base, expr="x * x")))
        self.assertNotEqual(first, task_digest(dict(base, formula_expr="x")))

    @unittest.skipUnless(find_spec("scipy"), "optional SciPy")
    def test_tail_probability_and_quadrature(self):
        spec = dict(verifier="scipy_stats", scipy_op="normal_cdf", rel_tol=1e-10)
        tail = self.key(
            dict(spec, params=dict(x=-7)), str(math.erfc(7 / math.sqrt(2)) / 2)
        )
        self.assertFalse(grade_submission(tail, "0"))
        self.assertEqual(
            verify_assessment(dict(spec, params=dict(x=-7)), "0")["status"], "wrong"
        )
        self.key(
            dict(spec, params=dict(x=1)), str(0.5 + math.erf(1 / math.sqrt(2)) / 2)
        )
        integral = dict(spec, scipy_op="quad", params=dict(a=0, b=1))
        self.key(dict(integral, expr="x*x"), "1/3")
        with self.assertRaisesRegex(ValueError, "未收敛"):
            verify_assessment(dict(integral, expr="1/x"), "76.3342")
        with self.assertRaisesRegex(ValueError, "target"):
            verify_assessment(dict(spec, scipy_op="t_test_1samp", target="pvalue"), "1")

    def test_currency_and_precision(self):
        spec = dict(
            verifier="finance_accounting",
            fin_op="npv",
            data=[-100, 60, 60],
            params=dict(r=0.1),
            rel_tol=1e-10,
        )
        r = self.key(spec, "4.13223140495867 万元")
        self.assertFalse(grade_submission(r, "4.13223140495867 元"))
        self.assertTrue(grade_submission(r, "41,322.31404958677 元"))
        self.assertFalse(grade_submission(r, "41322.31404958677 USD"))
        self.assertFalse(grade_submission(r, "4,1,322.31404958677 元"))
        self.key(dict(spec, expected_unit="万元"), "41322.31404958677元")
        zero = self.key(dict(spec, data=[-100, 110]), "0")
        self.assertFalse(grade_submission(zero, "0.0000001"))

    def test_irr_sign_and_scale(self):
        spec = dict(verifier="finance_accounting", fin_op="irr", rel_tol=1e-12)
        for data in ([-100, 110], [-1e-16, 1.1e-16], [100, -110]):
            self.key(dict(spec, data=data), "10%")
        self.key(dict(spec, data=[-100, 90]), "-10%")
        self.key(dict(spec, data=[-100, 0, 121]), "10%")
        with self.assertRaisesRegex(ValueError, "多解"):
            verify_assessment(dict(spec, data=[-100, 230, -132]), "10%")
        with self.assertRaisesRegex(ValueError, "总期数"):
            verify_assessment(
                dict(
                    spec,
                    fin_op="bond_price",
                    params=dict(years=2.2, freq=2, coupon_rate=0.05, ytm=0.04),
                ),
                "0",
            )

    def test_mass_key_precision(self):
        self.key(
            dict(
                verifier="chemistry_stoich",
                chem_op="molar_mass",
                expr="H2O",
                rel_tol=1e-10,
            ),
            "18.015",
        )

    @unittest.skipUnless(find_spec("rdkit"), "optional RDKit")
    def test_structure_alias_and_formula_case(self):
        base = dict(verifier="organic_chem", smiles="CCO", render_structure=False)
        r = self.key(dict(base, chem_op="formula"), "C2H6O")
        self.assertFalse(grade_submission(r, "c2h6o"))
        self.key(dict(base, chem_op="isomer", smiles_b="COC"), "yes")
        self.key(dict(base, chem_op="isomer"), "COC")
        self.key(dict(base, chem_op="functional_group", smarts="hydroxyl"), "YES")
