"""The byte-level format of an ngspice binary rawfile.

BLOCK-SPECIFIC. Shared by ``noise.read_raw`` and ``pierce/run.py``'s
``read_raw``. Which files a reader accepts, what it calls its vectors and what
type it returns stay with that reader.

A plot is a text header, then ``MARKER``, then native doubles with the vectors
interleaved point by point (a complex value is two doubles). Vector ``k`` of
``n`` real ones is therefore ``doubles(payload)[k::n]``.
"""

from __future__ import annotations

import array

MARKER = b"Binary:\n"


def header(head: bytes) -> tuple[list[str], int, int]:
    """The header's lines, vector count and point count."""
    lines = head.decode().splitlines()
    n_var = int(next(x for x in lines if x.startswith("No. Variables:")).split(":")[1])
    n_pts = int(next(x for x in lines if x.startswith("No. Points:")).split(":")[1])
    return lines, n_var, n_pts


def names(lines: list[str], start: int, n_var: int) -> list[str]:
    """Names, as written, of the variable table whose first row is ``lines[start]``."""
    return [lines[start + k].split()[1] for k in range(n_var)]


def doubles(payload: bytes) -> array.array:
    values = array.array("d")
    values.frombytes(payload)
    return values
