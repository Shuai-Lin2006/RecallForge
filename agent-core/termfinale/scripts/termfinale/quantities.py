"""Small syntax boundary around Pint. Only multiplicative unit expressions enter the solver."""

from __future__ import annotations

from functools import lru_cache
from fractions import Fraction
import math
import re

_NUMBER = re.compile(
    r"([+-]?(?:\d+/\d+|(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?))\s*(.*)"
)
_ATOM = r"[a-zA-ZΩµμ°%]+(?:\^-?[1-9])?"
_EXPRESSION = re.compile(rf"{_ATOM}(?:[*/]{_ATOM}){{0,7}}")
# Legacy storage sizes were binary. Retain explicit aliases, never lowercase arbitrary SI prefixes.
_ALIASES = {
    "KB": "KiB",
    "MB": "MiB",
    "GB": "GiB",
    "kb": "KiB",
    "mb": "MiB",
    "gb": "GiB",
    "b": "byte",
    "m/s2": "m/s^2",
    "kg/m3": "kg/m^3",
    "g/cm3": "g/cm^3",
    "ω": "ohm",
    "kω": "kohm",
    "mω": "mohm",
    "Ohm": "ohm",
    "kOhm": "kohm",
    "KOhm": "kohm",
    "MOhm": "Mohm",
    "mOhm": "mohm",
    "db": "dB",
    "kbps": "kilobit/second",
    "mbps": "megabit/second",
    "gbps": "gigabit/second",
    "hz": "Hz",
    "khz": "kHz",
    "mhz": "MHz",
    "ghz": "GHz",
}


@lru_cache(maxsize=1)
def registry():
    from pint import UnitRegistry

    return UnitRegistry()


@lru_cache(maxsize=512)
def unit(text: str):
    from pint.errors import PintError

    normalized = (
        text.strip()
        .replace("\u2126", "Ω")
        .replace("·", "*")
        .replace("²", "^2")
        .replace("³", "^3")
    )
    normalized = _ALIASES.get(normalized, normalized)
    if not normalized:
        return registry().dimensionless
    if len(normalized) > 64 or not _EXPRESSION.fullmatch(normalized):
        raise ValueError("单位仅支持乘除和有界整数幂")
    try:
        # Affine and logarithmic scales require a distinct calculation model.
        for atom in re.split(r"[*/]", normalized):
            symbol = atom.split("^")[0]
            if (
                registry()
                .Quantity(0, registry().Unit(symbol))
                .to_base_units()
                .magnitude
                != 0
            ):
                raise ValueError("不支持带偏移或对数的单位运算")
        return registry().Unit(normalized)
    except PintError as exc:
        raise ValueError(f"无法识别单位 {text}") from exc


def quantity(value, symbol):
    return registry().Quantity(value, unit(symbol))


def base(value):
    converted = value.to_base_units()
    n = float(converted.magnitude)
    if not math.isfinite(n):
        raise ValueError("单位换算结果须为有限实数")
    # Keep radians and bits distinct even when the registry calls both dimensionless.
    return n, str(converted.units)


def parse_quantity(text: str) -> tuple[float, str]:
    match = _NUMBER.fullmatch(text.strip().replace("−", "-"))
    if not match or len(match[1]) > 160:
        raise ValueError("无法解析数值与单位")
    number, symbol = match.groups()
    try:
        val = float(Fraction(number)) if "/" in number else float(number)
    except (ArithmeticError, ValueError) as exc:
        raise ValueError("无效数值") from exc
    if not math.isfinite(val):
        raise ValueError("数值须有限")
    if symbol in ("dB", "db"):
        return val, "decibel"
    return base(quantity(val, symbol))


def evaluate(evaluator, expression, values, symbols, expected_unit):
    from pint.errors import PintError

    if symbols and set(symbols) != set(values):
        raise ValueError("var_units 必须与 vars 一一对应，无量纲变量填空字符串")
    try:
        env = {k: quantity(v, symbols[k]) if symbols else v for k, v in values.items()}
        result, computed = evaluator(expression, env)
        if not symbols:
            # RC2 scalar formulas already express a value in the requested output unit.
            value = float(result)
            canonical, dimension = parse_quantity(f"{value} {expected_unit}")
        else:
            measured = result if hasattr(result, "units") else quantity(result, "")
            canonical, dimension = base(measured)
            if expected_unit in ("dB", "db"):
                if dimension != "dimensionless":
                    raise ValueError("计算量纲与目标单位不一致")
                return canonical, canonical, "decibel", computed
            if dimension != base(quantity(1, expected_unit))[1]:
                raise ValueError("计算量纲与目标单位不一致")
            value = float(measured.to(unit(expected_unit)).magnitude)
        return value, canonical, dimension, computed
    except PintError as exc:
        raise ValueError("公式中出现不相容的量纲或单位") from exc
