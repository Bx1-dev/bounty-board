#!/usr/bin/env python3
# bounty-broker/solve.py — Long‑float detection utilities
"""Utility functions for detecting *long* floating‑point literals.

The original bounty requires a Python port that can *detect long floats across a
weaving repeat*.  In practice this means scanning a sequence of numbers (or
strings that represent numbers) and flagging those whose decimal part is longer
than a configurable limit.

The implementation is deliberately defensive:

* Accepts any iterable of ``int``, ``float`` or ``str``.
* Handles negative numbers and scientific notation (e.g. ``1e-10``).
* Ignores values that cannot be parsed as a number – they are simply skipped.
* Returns a **list of zero‑based indices** where the condition is met.  An empty
  list indicates that no long floats were found.

The function is pure, has no side‑effects and is fully type‑annotated, making it
easy to test and reuse.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Iterable, List, Sequence, Union

Number = Union[int, float, str]

# Regular expression to capture the decimal part of a number string.
# It works for normal decimal notation (e.g. ``123.456``) and for scientific
# notation (e.g. ``1.23e-4``).  The decimal part is captured in group 2.
_DECIMAL_RX = re.compile(
    r"^\s*"               # optional leading whitespace
    r"(?P<sign>[+-])?"      # optional sign
    r"(?P<int>\d*)"        # integer part (may be empty, e.g. ``.5``)
    r"(?:\.(?P<frac>\d*))?"  # optional fractional part after a dot
    r"(?:[eE](?P<exp>[+-]?\d+))?"  # optional exponent
    r"\s*$"               # optional trailing whitespace
)

def _decimal_length(value: str) -> int:
    """Return the number of digits after the decimal point for *value*.

    The function normalises the input using :class:`decimal.Decimal` to avoid
    floating‑point representation quirks.  If the value cannot be parsed, ``-1``
    is returned so the caller can treat it as *non‑numeric*.
    """
    try:
        dec = Decimal(value)
    except InvalidOperation:
        return -1
    # ``as_tuple`` gives us the exponent; a negative exponent means there are
    # ``-exponent`` fractional digits.
    exponent = dec.as_tuple().exponent
    return -exponent if exponent < 0 else 0

def detect_long_floats(
    numbers: Iterable[Number],
    *,
    max_fraction_digits: int = 6,
) -> List[int]:
    """Detect values whose fractional part exceeds *max_fraction_digits*.

    Parameters
    ----------
    numbers:
        An iterable of numbers or numeric strings to inspect.
    max_fraction_digits:
        The allowed maximum number of digits after the decimal point.  The
        default of ``6`` matches the typical precision limit used in the
        original bounty description.

    Returns
    -------
    List[int]
        A list of zero‑based indices where the condition is violated.  The list
        is sorted in ascending order.

    Examples
    --------
    >>> detect_long_floats([1.23, "0.1234567", 42])
    [1]
    >>> detect_long_floats(["1e-8", "2.000000", "3.1415926535"], max_fraction_digits=8)
    [2]
    """
    if max_fraction_digits < 0:
        raise ValueError("max_fraction_digits must be non‑negative")

    offending_indices: List[int] = []
    for idx, raw in enumerate(numbers):
        # Normalise to string for Decimal parsing.
        if isinstance(raw, (int, float)):
            # ``repr`` preserves the full precision of a float without scientific
            # notation surprises.
            value_str = repr(raw)
        else:
            value_str = str(raw)

        # Quick reject non‑numeric strings using the regex – this avoids the cost
        # of Decimal construction for obviously invalid inputs.
        if not _DECIMAL_RX.match(value_str):
            continue

        frac_len = _decimal_length(value_str)
        if frac_len == -1:
            # Not a valid number; skip.
            continue
        if frac_len > max_fraction_digits:
            offending_indices.append(idx)

    return offending_indices

if __name__ == "__main__":
    # Simple manual test when the module is executed directly.
    import sys
    data = sys.argv[1:]
    print(detect_long_floats(data))
