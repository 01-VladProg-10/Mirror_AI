"""Obliczenia poza modelem: działania, procenty, jednostki i daty."""

import ast
import operator
import re
from datetime import date, timedelta

from mirror.polish_time import MONTHS, WEEKDAYS
from mirror.voice.intelligence.tools import ToolResult

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

_PERCENT = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(?:%|procent\w*)\s*(?:z|ze|od)?\s*(\d+(?:[.,]\d+)?)",
    re.IGNORECASE,
)
_EXPR = re.compile(r"\d+(?:[.,]\d+)?(?:\s*[-+*/x×:]\s*\d+(?:[.,]\d+)?)+")
_SPAN = re.compile(r"(\d{4}-\d{2}-\d{2}).{0,12}(\d{4}-\d{2}-\d{2})")
_IN_DAYS = re.compile(r"za\s+(\d{1,4})\s+dni", re.IGNORECASE)
_KM = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:km|kilometr\w*)", re.IGNORECASE)
_M = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:m|metr\w*)\b", re.IGNORECASE)
_C = re.compile(
    r"(-?\d+(?:[.,]\d+)?)\s*(?:stopni\s*)?(?:°?\s*c|celsjusz\w*)",
    re.IGNORECASE,
)
_F = re.compile(
    r"(-?\d+(?:[.,]\d+)?)\s*(?:stopni\s*)?(?:°?\s*f|fahrenheit\w*)",
    re.IGNORECASE,
)


def answer(text: str) -> ToolResult:
    try:
        speech = _solve(text)
    except (ValueError, ZeroDivisionError, OverflowError):
        return ToolResult("Nie potrafię policzyć tego działania.", uncertain=True, ok=False)
    if speech is None:
        return ToolResult("Podaj działanie, które mam policzyć.", uncertain=True, ok=False)
    return ToolResult(speech, sources=[{"title": "Kalkulator", "source": "lokalnie", "updated_at": ""}])


def _solve(text: str) -> str | None:
    span = _SPAN.search(text)
    if span and "dni" in text.lower():
        start = date.fromisoformat(span.group(1))
        end = date.fromisoformat(span.group(2))
        return f"Od {span.group(1)} do {span.group(2)} jest {abs((end - start).days)} dni."

    ahead = _IN_DAYS.search(text)
    if ahead and any(word in text.lower() for word in ("jaki dzień", "jaki dzien", "jaka data", "będzie", "bedzie")):
        target = date.today() + timedelta(days=int(ahead.group(1)))
        spoken = f"{WEEKDAYS[target.weekday()]}, {target.day} {MONTHS[target.month - 1]}"
        return f"Za {int(ahead.group(1))} dni będzie {spoken}."

    percent = _PERCENT.search(text)
    if percent:
        rate = _number(percent.group(1)) / 100
        base = _number(percent.group(2))
        return f"{_nice(percent.group(1))} procent z {_nice(percent.group(2))} to {_nice(rate * base)}."

    unit = _units(text)
    if unit:
        return unit

    match = _EXPR.search(text.lower().replace("×", "x"))
    if not match:
        return None
    expression = match.group(0).replace("x", "*").replace(":", "/").replace(",", ".")
    expression = re.sub(r"\s+", "", expression)
    value = _evaluate(expression)
    return f"Wynik to {_nice(value)}."


def _units(text: str) -> str | None:
    folded = text.lower()
    if ("km" in folded or "kilometr" in folded) and "metr" in folded:
        km = _KM.search(text)
        if km and ("na met" in folded or "w met" in folded):
            meters = _number(km.group(1)) * 1000
            return f"{_nice(km.group(1))} kilometrów to {_nice(meters)} metrów."
        meters = _M.search(text)
        if meters and ("na kilometry" in folded or "w kilometrach" in folded or "na km" in folded):
            km = _number(meters.group(1)) / 1000
            return f"{_nice(meters.group(1))} metrów to {_nice(km)} kilometrów."
    if "celsjusz" in folded and "fahrenheit" in folded:
        celsius = _C.search(text)
        if celsius:
            value = _number(celsius.group(1)) * 9 / 5 + 32
            return f"{_nice(celsius.group(1))} stopni Celsjusza to {_nice(value)} stopni Fahrenheita."
        fahrenheit = _F.search(text)
        if fahrenheit:
            value = (_number(fahrenheit.group(1)) - 32) * 5 / 9
            return f"{_nice(fahrenheit.group(1))} stopni Fahrenheita to {_nice(value)} stopni Celsjusza."
    return None


def _evaluate(expression: str) -> float:
    tree = ast.parse(expression, mode="eval")
    return float(_walk(tree.body))


def _walk(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_walk(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        if isinstance(node.op, ast.Pow):
            raise ValueError("Potęgowanie jest wyłączone.")
        left = _walk(node.left)
        right = _walk(node.right)
        if isinstance(node.op, (ast.Div, ast.Mod)) and right == 0:
            raise ZeroDivisionError
        value = _OPS[type(node.op)](left, right)
        if abs(value) > 1_000_000_000_000:
            raise OverflowError
        return value
    raise ValueError("Niedozwolone działanie.")


def _number(raw: str) -> float:
    return float(str(raw).replace(",", "."))


def _nice(value) -> str:
    number = float(value)
    if number.is_integer():
        return str(int(number))
    return f"{number:.4f}".rstrip("0").rstrip(".")
