"""Deterministic verifier for Economics, Finance, and Accounting (13th Verifier)."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from typing import Any


def _to_decimal(val: Any) -> Decimal:
    s = str(val).strip().replace(",", "").replace("¥", "").replace("$", "").replace("元", "")
    try:
        d = Decimal(s)
    except InvalidOperation as exc:
        raise ValueError(f"无法解析金额或数值: {val}") from exc
    if not d.is_finite():
        raise ValueError("金额须为有限实数")
    return d


def _parse_journal_text(text: str) -> list[tuple[str, str, Decimal]]:
    """Parse Chinese/English double-entry journal lines into [(side, account, amount)]."""
    entries: list[tuple[str, str, Decimal]] = []
    # Split by semicolons, newlines, or explicit 借/贷 markers
    chunks = re.split(r"[;\n；]+", text.strip())
    for raw in chunks:
        line = raw.strip()
        if not line:
            continue
        # Handle multiple entries on one line separated by 借/贷
        subparts = re.split(r"(?=(?:借|贷|Dr|Cr)\s*[：:\s])", line, flags=re.IGNORECASE)
        for part in subparts:
            p = part.strip().rstrip("。.,，")
            if not p:
                continue
            m = re.match(
                r"^(借|贷|Dr|Cr)\s*[：:\s]\s*(.+?)\s+([0-9][0-9,]*(?:\.[0-9]+)?)\s*(万元|元)?$",
                p,
                flags=re.IGNORECASE,
            )
            if not m:
                raise ValueError(f"无法解析会计分录行（格式如 借：银行存款 10000）：{p}")
            side_raw, acct, amt, unit_tag = m.groups()
            side = "debit" if side_raw.lower() in ("借", "dr") else "credit"
            d_amt = _to_decimal(amt)
            if unit_tag == "万元":
                d_amt *= Decimal("10000")
            if d_amt <= 0:
                raise ValueError("会计分录金额须大于零")
            entries.append((side, acct.strip(), d_amt))
    if not entries:
        raise ValueError("会计分录不能为空")
    return entries


def _normalize_journal(entries: list[tuple[str, str, Decimal]]) -> list[tuple[str, str, Decimal]]:
    # Aggregate duplicate (side, account) pairs cleanly and sort canonically
    agg: dict[tuple[str, str], Decimal] = {}
    for side, acct, amt in entries:
        key = (side, acct.strip())
        agg[key] = agg.get(key, Decimal("0")) + amt
    return sorted((s, a, v) for (s, a), v in agg.items())


def _solve_irr(cfs: list[float]) -> float:
    """Compute Internal Rate of Return (root of NPV(r)=0) via bracketed bisection."""
    if len(cfs) < 2:
        raise ValueError("IRR 至少需要 2 期现金流")
    if not (any(c < 0 for c in cfs) and any(c > 0 for c in cfs)):
        raise ValueError("IRR 现金流须同时包含正负值")

    # A single change of sign gives a unique positive discount factor.
    # A first sign-changing grid interval alone cannot establish uniqueness.
    nonzero = [cf for cf in cfs if cf]
    if sum((a < 0) != (b < 0) for a, b in zip(nonzero, nonzero[1:])) != 1:
        raise ValueError("现金流多次变号，IRR 可能多解，请改用人工评阅")
    values = [Decimal(str(cf)) for cf in cfs]

    def residual(r: Decimal) -> Decimal:
        # Horner evaluation in a variable with magnitude at most one.
        # For negative rates multiply through by (1+r)**n, preserving sign.
        factor = 1 + r if r < 0 else 1 / (1 + r)
        total = Decimal(0)
        for cf in (values if r < 0 else reversed(values)):
            total = total * factor + cf
        return total

    if sum(values) == 0:
        return 0.0
    lo, hi = Decimal("-0.95"), Decimal("5")
    left, right = residual(lo), residual(hi)
    if left == 0 or right == 0:
        return float(lo if left == 0 else hi)
    if (left > 0) == (right > 0):
        raise ValueError("IRR 超出当前复算区间 [-95%, 500%]")
    for _ in range(100):
        mid = (lo + hi) / 2
        value = residual(mid)
        if value == 0 or mid in (lo, hi):
            return float(mid)
        if (left > 0) == (value > 0):
            lo = mid
        else:
            hi = mid
    return float((lo + hi) / 2)


_UNITS = {"元": ("CNY", 1), "人民币": ("CNY", 1), "RMB": ("CNY", 1),
          "CNY": ("CNY", 1), "万元": ("CNY", 10000), "亿元": ("CNY", 100000000),
          "美元": ("USD", 1), "USD": ("USD", 1)}
_AMOUNT_OPS = {"npv", "tvm", "bond_price"}


def _money_parts(text: str) -> tuple[float, str]:
    s = text.strip().replace("−", "-").upper()
    prefix = {"¥": "CNY", "$": "USD"}.get(s[:1])
    if prefix:
        s = s[1:].strip()
    unit = next((u for u in sorted(_UNITS, key=len, reverse=True) if s.endswith(u)), "")
    if unit:
        if prefix and prefix != _UNITS[unit][0]:
            raise ValueError("金额币种冲突")
        s = s[:-len(unit)].strip()
    if "," in s and not re.fullmatch(r"[+-]?[0-9]{1,3}(?:,[0-9]{3})+(?:[.][0-9]+)?", s):
        raise ValueError("金额千位分隔格式错误")
    return float(s.replace(",", "")), unit or prefix or ""


def _parse_fin_number(text: str, op: str, unit: str) -> float:
    s = text.strip().replace("−", "-")
    if op not in _AMOUNT_OPS:
        return float(s[:-1].strip()) / 100 if s.endswith("%") else float(s)
    value, submitted_unit = _money_parts(s)
    if not submitted_unit:
        return value
    currency, scale = _UNITS[submitted_unit]
    expected_currency, expected_scale = _UNITS[unit or "元"]
    if currency != expected_currency:
        raise ValueError("作答与题目币种不一致")
    return value * (scale / expected_scale)


class FinanceAccountingVerifier:
    name = "finance_accounting"
    discipline = "economics_finance_accounting"
    deterministic = True
    independent_proof = True
    auto_gradable = True

    def verify(
        self,
        spec: dict[str, Any],
        answer: str,
        prompt: str = "",
        options: Sequence[str] = (),
    ) -> dict[str, Any]:
        op = spec.get("fin_op")
        params = spec.get("params") or {}
        data = [float(x) for x in (spec.get("data") or [])]
        rel_tol = float(spec.get("rel_tol", 0.01))

        if op == "journal_balance":
            raw_entries = spec.get("journal_entries") or []
            if not raw_entries:
                raise ValueError("journal_balance 需要提供 journal_entries")
            expected_list: list[tuple[str, str, Decimal]] = []
            for e in raw_entries:
                side = str(e["side"])
                if side not in ("debit", "credit"):
                    raise ValueError("分录方向须为 debit 或 credit")
                amt = _to_decimal(e["amount"])
                if amt <= 0:
                    raise ValueError("分录金额须大于零")
                expected_list.append((side, str(e["account"]).strip(), amt))
            d_sum = sum((a for s, _, a in expected_list if s == "debit"), Decimal("0"))
            c_sum = sum((a for s, _, a in expected_list if s == "credit"), Decimal("0"))
            if d_sum <= 0 or d_sum != c_sum:
                raise ValueError(f"会计分录借贷不平衡：借方 {d_sum} != 贷方 {c_sum}")
            norm_exp = _normalize_journal(expected_list)
            norm_ans = _normalize_journal(_parse_journal_text(answer))
            ok = norm_ans == norm_exp
            fmt = "；".join(
                f"{'借' if s == 'debit' else '贷'}：{acct} {amt:f}"
                for s, acct, amt in norm_exp
            )
            return dict(
                status="verified" if ok else "wrong",
                verifier=self.name,
                fin_op=op,
                expected=fmt,
                expected_journal=[[s, a, str(v)] for s, a, v in norm_exp],
                debit_total=str(d_sum),
                credit_total=str(c_sum),
                answer_ok=ok,
                formula_ok=None,
                stem=None,
                proof=None,
            )

        if op == "npv":
            if not data:
                raise ValueError("npv 需要现金流数组 data（t=0,1,2,...）")
            r = float(params["r"])
            if r <= -1.0:
                raise ValueError("折现率须大于 -1")
            factor = Decimal(1) + Decimal(str(r))
            val = float(sum(Decimal(str(cf)) / (factor**t) for t, cf in enumerate(data)))
        elif op == "irr":
            val = _solve_irr(data)
        elif op == "tvm":
            target = str(spec.get("target") or "fv")
            r = float(params["r"])
            n = float(params["n"])
            if r <= -1.0 or not (0.0 <= n <= 1000.0):
                raise ValueError("利率须大于 -1 且期数须在 0–1000 之间")
            if target == "fv":
                val = float(params["pv"]) * ((1.0 + r) ** n)
            elif target == "pv":
                val = float(params["fv"]) / ((1.0 + r) ** n)
            elif target == "annuity_pv":
                pmt = float(params["pmt"])
                val = pmt * n if abs(r) < 1e-12 else pmt * (1.0 - (1.0 + r) ** (-n)) / r
            elif target == "annuity_fv":
                pmt = float(params["pmt"])
                val = pmt * n if abs(r) < 1e-12 else pmt * (((1.0 + r) ** n) - 1.0) / r
            else:
                raise ValueError(f"不支持的 tvm 目标: {target}")
        elif op == "bond_price":
            face = float(params.get("face", 1000.0))
            c_rate = float(params["coupon_rate"])
            ytm = float(params["ytm"])
            years = float(params["years"])
            frequency = float(params.get("freq", 1))
            if not frequency.is_integer() or not (years * frequency).is_integer():
                raise ValueError("计息频次与总期数须为整数，零头期请人工核算")
            freq = int(frequency)
            if freq < 1 or not (0 < years <= 200) or (ytm / freq) <= -1.0:
                raise ValueError("债券计息频次、期限与到期收益率参数无效")
            n = int(round(years * freq))
            c = face * c_rate / freq
            r = ytm / freq
            pv_c = c * n if abs(r) < 1e-12 else c * (1.0 - (1.0 + r) ** (-n)) / r
            val = pv_c + face / ((1.0 + r) ** n)
        elif op == "wacc":
            we, re_c = float(params["we"]), float(params["re"])
            wd, rd_c = float(params["wd"]), float(params["rd"])
            tax = float(params.get("tax", 0.0))
            if not math.isclose(we + wd, 1.0, abs_tol=1e-4):
                raise ValueError("WACC 权益权重与债务权重之和须为 1")
            val = we * re_c + wd * rd_c * (1.0 - tax)
        elif op == "elasticity":
            # Midpoint (arc) elasticity: ((q2-q1)/((q1+q2)/2)) / ((p2-p1)/((p1+p2)/2))
            p1, p2 = float(params["p1"]), float(params["p2"])
            q1, q2 = float(params["q1"]), float(params["q2"])
            if p1 == p2 or (q1 + q2) == 0 or (p1 + p2) == 0:
                raise ValueError("弹性计算价格须变化且均值不为零")
            val = ((q2 - q1) / ((q1 + q2) / 2.0)) / ((p2 - p1) / ((p1 + p2) / 2.0))
        else:
            raise ValueError(f"不支持的 finance_accounting 操作: {op}")

        if not math.isfinite(val):
            raise ValueError("金融/经济计算结果非有限实数")
        unit = ""
        if op in _AMOUNT_OPS:
            # Legacy packs express all amounts in the authored answer's unit.
            unit = str(spec.get("expected_unit") or "").strip().upper() or _money_parts(answer)[1]
            if unit and unit not in _UNITS:
                raise ValueError("请明确金额单位，例如元、万元、亿元、USD")
        ans_val = _parse_fin_number(answer, op, unit)
        ok = math.isclose(ans_val, val, rel_tol=rel_tol)
        return dict(
            status="verified" if ok else "wrong",
            verifier=self.name,
            fin_op=op,
            expected=(repr(val).removesuffix(".0") + " " + unit).strip(),
            amount_unit=unit,
            expected_val=val,
            rel_tol=rel_tol,
            answer_ok=ok,
            formula_ok=None,
            stem=None,
            proof=None,
        )


def grade_finance_accounting(checked_item: dict[str, Any], submitted: str) -> bool:
    if checked_item.get("fin_op") == "journal_balance":
        exp = [(s, a, Decimal(v)) for s, a, v in checked_item["expected_journal"]]
        try:
            got = _normalize_journal(_parse_journal_text(submitted))
        except ValueError:
            return False
        return got == exp
    try:
        val = _parse_fin_number(submitted, checked_item["fin_op"], checked_item.get("amount_unit", ""))
    except ValueError:
        return False
    exp = float(checked_item["expected_val"])
    return math.isclose(val, exp, rel_tol=float(checked_item.get("rel_tol", 0.01)))
