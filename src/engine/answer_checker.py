"""Checks a student's answer against the expected answer.

Understands equivalent forms: 1/2 = 0.5, x = 5 = 5, 2(x+3) = 2x+6,
"24 cm^2" = 24, and several answers such as "x = 2, 3".
Falls back to a forgiving text comparison for word answers.
"""

import re

from sympy import Eq, Symbol, N, expand, simplify, sympify
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

TRANSFORMS = standard_transformations + (
    implicit_multiplication_application,
    convert_xor,
)

MAX_LENGTH = 120

REPLACEMENTS = {
    "×": "*", "·": "*", "÷": "/", "−": "-", "–": "-", "—": "-",
    "π": "pi", "√": "sqrt", "²": "**2", "³": "**3", "°": "",
}

UNIT_PATTERN = re.compile(
    r"^(?P<num>[-+]?\d*\.?\d+(?:/\d+)?)\s*"
    r"(?:sq\.?|square|cubic|cu\.?)?\s*"
    r"(?:cm|mm|m|km|kg|g|l|ml|units?|rs\.?|rupees|years?|days?|"
    r"hours?|minutes?|degrees?|metres?|meters?|%)"
    r"\s*(?:\^?\s*\*{0,2}\s*[23])?\.?$"
)


def _clean(text):
    text = str(text).strip().lower()

    for old, new in REPLACEMENTS.items():
        text = text.replace(old, new)

    text = re.sub(r"^(ans(wer)?|result)\s*[:=]\s*", "", text)
    text = text.strip().rstrip(".")

    return text


def _strip_units(text):
    if text.rstrip().endswith("%"):
        return text

    match = UNIT_PATTERN.match(text)

    return match.group("num") if match else text


def _to_expr(text):
    text = _strip_units(text.strip())

    if not text or len(text) > MAX_LENGTH:
        raise ValueError("unparseable")

    text = text.replace("%", "/100")
    text = text.replace("^", "**")

    # Allow only mathematical characters (no names that could run code).
    if re.search(r"[^a-z0-9+\-*/().\s=,]", text):
        raise ValueError("unsafe")

    if re.search(r"[a-z]{4,}", text.replace("sqrt", "").replace("pi", "")):
        raise ValueError("words")

    return parse_expr(
        text,
        transformations=TRANSFORMS,
        local_dict={"pi": sympify("pi")},
        evaluate=True,
    )


def _split_parts(text):
    parts = [p.strip() for p in re.split(r"[,;]| and | or ", text) if p.strip()]

    return parts or [text]


def _value_of(part):
    """Parse 'x = 5' as 5, 'a = b' stays an equation, else an expression."""

    if "=" in part:

        left, right = [side.strip() for side in part.split("=", 1)]

        if re.fullmatch(r"[a-z]", left):
            return _to_expr(right)

        return Eq(_to_expr(left), _to_expr(right))

    return _to_expr(part)


def _same(a, b):
    if isinstance(a, Eq) or isinstance(b, Eq):

        if not (isinstance(a, Eq) and isinstance(b, Eq)):
            return False

        da = expand(a.lhs - a.rhs)
        db = expand(b.lhs - b.rhs)

        if simplify(da - db) == 0 or simplify(da + db) == 0:
            return True

        if db != 0:
            ratio = simplify(da / db)
            return ratio.is_number and ratio != 0

        return False

    difference = simplify(expand(a - b))

    if difference == 0:
        return True

    if not difference.free_symbols:
        return abs(N(difference)) < 1e-6

    return False


def _plain(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _text_match(student, expected):
    s, e = _plain(student), _plain(expected)

    if not s:
        return False

    if s == e:
        return True

    # Short word answers (yes/no, rational, ...) must match exactly;
    # longer text may be contained in the other.
    if len(e.split()) >= 3 and (s in e or e in s) and len(s.split()) >= 2:
        return True

    return False


def answers_match(student_answer, expected_answer):
    """Return True if the student's answer is equivalent to the expected one."""

    student = _clean(student_answer)
    expected = _clean(expected_answer)

    if _compare(student, expected):
        return True

    # "50" should be accepted for "50%" (and the other way round).
    if "%" in student or "%" in expected:
        return _compare(student.replace("%", ""), expected.replace("%", ""))

    return False


def _compare(student, expected):

    if not student:
        return False

    try:

        s_parts = _split_parts(student)
        e_parts = _split_parts(expected)

        s_values = [_value_of(p) for p in s_parts]
        e_values = [_value_of(p) for p in e_parts]

        if len(s_values) == len(e_values):

            unmatched = list(e_values)

            for value in s_values:

                for candidate in unmatched:
                    if _same(value, candidate):
                        unmatched.remove(candidate)
                        break
                else:
                    return _text_match(student, expected)

            return True

        return False

    except Exception:
        return _text_match(student, expected)
