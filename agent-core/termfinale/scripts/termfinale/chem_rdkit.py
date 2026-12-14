"""Deterministic Organic Chemistry verifier and 2D skeletal vector renderer (RDKit, BSD-3-Clause).

Verifies SMILES structural equivalence, structural isomerism, Hill molecular formula,
exact molecular weight, chiral centers, and SMARTS functional groups — AND renders
publication-grade 2D vector SVG skeletal structures directly into Typst PDFs.
"""

from __future__ import annotations

import re
from hashlib import sha256
from importlib.util import find_spec
from typing import Any

_COMMON_SMARTS: dict[str, tuple[str, str]] = {
    "carboxyl": ("[CX3](=O)[OX2H1]", "羧基 (-COOH)"),
    "hydroxyl": ("[OX2H][CX4]", "醇羟基 (-OH)"),
    "phenol": ("[OX2H]c1ccccc1", "酚羟基"),
    "ester": ("[CX3](=O)[OX2][#6]", "酯基 (-COO-)"),
    "aldehyde": ("[CX3H1](=O)[#6,#1]", "醛基 (-CHO)"),
    "ketone": ("[#6][CX3](=O)[#6]", "酮羰基 (>C=O)"),
    "amine": ("[NX3;H2,H1;!$(NC=O)]", "氨基 (-NH2/-NH-)"),
    "amide": ("[NX3][CX3](=[OX1])[#6]", "酰胺基 (-CONH-)"),
    "benzene": ("c1ccccc1", "苯环"),
    "alkene": ("[CX3]=[CX3]", "碳碳双键 (C=C)"),
    "alkyne": ("[CX2]#[CX2]", "碳碳三键 (C≡C)"),
    "ether": ("[OD2]([#6])[#6]", "醚键 (-O-)"),
    "nitro": ("[$([NX3](=O)=O),$([NX3+](=O)[O-])]", "硝基 (-NO2)"),
}


def has_rdkit() -> bool:
    return find_spec("rdkit") is not None


def _norm_formula(s: str) -> str:
    return re.sub(r"\s+", "", s).strip()


def render_molecule_svg(smiles: str, width: int = 320, height: int = 200) -> bytes:
    """Render a crisp 2D publication-grade skeletal structure SVG via RDKit."""
    from rdkit import Chem
    from rdkit.Chem import rdDepictor
    from rdkit.Chem.Draw import rdMolDraw2D

    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError(f"无法解析 SMILES 分子结构：{smiles}")
    rdDepictor.Compute2DCoords(mol)
    drawer = rdMolDraw2D.MolDraw2DSVG(width, height)
    opts = drawer.drawOptions()
    opts.bondLineWidth = 1.6
    opts.padding = 0.14
    opts.addStereoAnnotation = True
    drawer.DrawMolecule(mol)
    drawer.FinishDrawing()
    svg = drawer.GetDrawingText()
    return svg.encode("utf-8")


def describe_molecule_diagram(smiles: str, caption: str | None = None) -> dict[str, Any]:
    raw = render_molecule_svg(smiles)
    digest = sha256(raw).hexdigest()
    return {
        "origin": "rdkit",
        "smiles": smiles,
        "sha256": digest,
        "file": f"mol-{digest}.svg",
        "caption": caption or f"分子结构式（{smiles}）",
    }


def _fail(msg: str) -> dict[str, Any]:
    return {
        "status": "failed",
        "verifier": "organic_chem",
        "expected": None,
        "answer_ok": False,
        "formula_ok": False,
        "error": msg,
        "proof": None,
    }


def verify_organic_chem(spec: dict[str, Any], answer: str) -> dict[str, Any]:
    if not has_rdkit():
        return _fail("未安装可选有机化学依赖（rdkit），请使用 setup_skill.py --with-extras 安装")
    from rdkit import Chem
    from rdkit.Chem import Descriptors, rdMolDescriptors

    op = str(spec.get("chem_op") or "").strip().lower()
    smiles = str(spec.get("smiles") or "").strip()
    if not smiles:
        return _fail("organic_chem 须提供 smiles 分子结构")
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return _fail(f"无效的 SMILES：{smiles}")

    canonical = Chem.MolToSmiles(mol, canonical=True, isomericSmiles=True)
    formula = rdMolDescriptors.CalcMolFormula(mol)
    mol_wt = float(Descriptors.MolWt(mol))
    ans_s = str(answer).strip()

    diagram = None
    if spec.get("render_structure", True):
        cap = spec.get("caption") or f"{formula} 分子结构式"
        diagram = describe_molecule_diagram(canonical, caption=str(cap))

    if op in ("same_molecule", "canonical_smiles"):
        ans_mol = Chem.MolFromSmiles(ans_s)
        ans_can = (
            Chem.MolToSmiles(ans_mol, canonical=True, isomericSmiles=True)
            if ans_mol is not None
            else None
        )
        ok = ans_can == canonical
        return {
            "status": "verified" if ok else "failed",
            "verifier": "organic_chem",
            "expected": canonical,
            "answer_ok": ok,
            "formula_ok": True,
            "error": None if ok else f"SMILES 结构与标准分子 {canonical} 不一致",
            "proof": None,
            "detail": f"RDKit canonical SMILES = {canonical} ({formula})",
            "diagram": diagram,
            "spec_meta": {"chem_op": op, "smiles": canonical},
        }

    if op == "isomer":
        other_s = str(spec.get("smiles_b") or ans_s).strip()
        other = Chem.MolFromSmiles(other_s)
        if other is None:
            return _fail(f"参考答案或对比结构 SMILES 无效：{other_s}")
        can_b = Chem.MolToSmiles(other, canonical=True, isomericSmiles=True)
        form_b = rdMolDescriptors.CalcMolFormula(other)
        is_iso = (form_b == formula) and (can_b != canonical)
        if spec.get("smiles_b"):
            expected = "是" if is_iso else "否"
            accepted = (["是", "true", "yes", "同分异构体"] if is_iso
                        else ["否", "false", "no", "非同分异构体"])
            ok = ans_s.lower() in accepted
            return {
                "status": "verified" if ok else "failed",
                "verifier": "organic_chem",
                "expected": expected,
                "accepted": accepted,
                "answer_ok": ok,
                "formula_ok": True,
                "error": None if ok else f"同分异构判定应为 {expected}",
                "proof": None,
                "detail": f"{canonical} ({formula}) vs {can_b} ({form_b}) -> isomer={is_iso}",
                "diagram": diagram,
                "spec_meta": {"chem_op": op, "smiles": canonical, "smiles_b": can_b},
            }
        # Student provides an isomer SMILES directly as answer
        return {
            "status": "verified" if is_iso else "failed",
            "verifier": "organic_chem",
            "expected": can_b,
            "answer_ok": is_iso,
            "formula_ok": True,
            "error": None if is_iso else f"{other_s} ({form_b}) 不是 {canonical} ({formula}) 的同分异构体",
            "proof": None,
            "detail": f"Isomer verified: {canonical} vs {can_b} (both {formula})",
            "diagram": diagram,
            "spec_meta": {"chem_op": op, "smiles": canonical, "formula": formula},
        }

    if op == "formula":
        ok = _norm_formula(ans_s) == formula
        return {
            "status": "verified" if ok else "failed",
            "verifier": "organic_chem",
            "expected": formula,
            "answer_ok": ok,
            "formula_ok": True,
            "error": None if ok else f"分子式应为 {formula}，与 {ans_s} 不符",
            "proof": None,
            "detail": f"RDKit CalcMolFormula({canonical}) = {formula}",
            "diagram": diagram,
            "spec_meta": {"chem_op": op, "smiles": canonical},
        }

    if op == "mol_weight":
        try:
            got = float(re.sub(r"\s*(?:g/mol|g·mol\^-1|Da|u)\s*$", "", ans_s, flags=re.I))
        except ValueError:
            return _fail(f"相对分子质量须为数值：{ans_s}")
        tol = float(spec.get("tolerance") or 0.05)
        ok = abs(got - mol_wt) <= max(tol, abs(mol_wt) * 1e-3)
        return {
            "status": "verified" if ok else "failed",
            "verifier": "organic_chem",
            "expected": repr(mol_wt),
            "answer_ok": ok,
            "formula_ok": True,
            "error": None if ok else f"相对分子质量应约为 {mol_wt:.2f}，与 {ans_s} 偏差超限",
            "proof": None,
            "detail": f"RDKit MolWt({canonical}, {formula}) = {mol_wt:.4f}",
            "diagram": diagram,
            "spec_meta": {"chem_op": op, "smiles": canonical, "tolerance": tol},
        }

    if op == "chiral_centers":
        centers = Chem.FindMolChiralCenters(mol, includeUnassigned=True)
        cnt = len(centers)
        ok = ans_s == str(cnt)
        return {
            "status": "verified" if ok else "failed",
            "verifier": "organic_chem",
            "expected": str(cnt),
            "answer_ok": ok,
            "formula_ok": True,
            "error": None if ok else f"手性碳中心个数应为 {cnt}，与 {ans_s} 不符",
            "proof": None,
            "detail": f"RDKit FindMolChiralCenters({canonical}) = {centers} (count={cnt})",
            "diagram": diagram,
            "spec_meta": {"chem_op": op, "smiles": canonical},
        }

    if op == "functional_group":
        fg_key = str(spec.get("smarts") or "").strip()
        if fg_key.lower() in _COMMON_SMARTS:
            smarts_str, fg_label = _COMMON_SMARTS[fg_key.lower()]
        else:
            smarts_str, fg_label = fg_key, fg_key
        if not smarts_str:
            return _fail("官能团判定需要非空 smarts")
        patt = Chem.MolFromSmarts(smarts_str)
        if patt is None:
            return _fail(f"无效的官能团 SMARTS：{smarts_str}")
        has_fg = mol.HasSubstructMatch(patt)
        expected = "有" if has_fg else "无"
        accepted = (["有", "是", "yes", "true", fg_label.lower(), fg_key.lower()]
                    if has_fg else ["无", "否", "no", "false"])
        ok = ans_s.lower() in accepted
        return {
            "status": "verified" if ok else "failed",
            "verifier": "organic_chem",
            "expected": expected,
            "accepted": accepted,
            "answer_ok": ok,
            "formula_ok": True,
            "error": None if ok else f"官能团 {fg_label} 匹配结果应为 {expected}",
            "proof": None,
            "detail": f"RDKit SMARTS({smarts_str}) on {canonical} -> {has_fg}",
            "diagram": diagram,
            "spec_meta": {"chem_op": op, "smiles": canonical, "smarts": smarts_str},
        }

    return _fail(f"不支持的有机化学验证操作：{op}")


def grade_organic_chem(checked_item: dict[str, Any], submission: str) -> bool:
    if not has_rdkit():
        return False
    from rdkit import Chem
    from rdkit.Chem import rdMolDescriptors

    meta = checked_item.get("spec_meta") or {}
    op = meta.get("chem_op")
    sub = submission.strip()
    exp = str(checked_item.get("expected") or "").strip()

    if op in ("same_molecule", "canonical_smiles"):
        m = Chem.MolFromSmiles(sub)
        if m is None:
            return False
        return Chem.MolToSmiles(m, canonical=True, isomericSmiles=True) == exp
    if checked_item.get("accepted"):
        return sub.lower() in checked_item["accepted"]
    if op == "isomer" and "formula" in meta:
        ref_can, ref_form = meta["smiles"], meta["formula"]
        m = Chem.MolFromSmiles(sub)
        if m is None:
            return False
        can = Chem.MolToSmiles(m, canonical=True, isomericSmiles=True)
        return rdMolDescriptors.CalcMolFormula(m) == ref_form and can != ref_can
    if op == "formula":
        return _norm_formula(sub) == _norm_formula(exp)
    if op == "mol_weight":
        try:
            got = float(re.sub(r"\s*(?:g/mol|g·mol\^-1|Da|u)\s*$", "", sub, flags=re.I))
            want = float(exp)
            tol = float(meta.get("tolerance") or 0.05)
            return abs(got - want) <= max(tol, abs(want) * 1e-3)
        except ValueError:
            return False
    if op == "chiral_centers":
        return sub == exp
    if op == "functional_group":
        return sub in (("有", "是", "yes", "true") if exp == "有" else ("无", "否", "no", "false"))
    return sub.lower() == exp.lower()
