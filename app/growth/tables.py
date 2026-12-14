"""WHO / CDC LMS reference tables and a linear-interpolating lookup.

Tables are bundled CSVs in ``app/growth/data`` (columns ``sex,x,L,M,S``);
see ``data/SOURCES.md``. ``x`` is age in days for WHO age charts, age in months
for CDC charts, and length in cm for ``who_wfl``.
"""

from bisect import bisect_left
from dataclasses import dataclass
from functools import lru_cache
import csv
from pathlib import Path
from typing import Literal

ChartId = Literal[
    "who_wfa", "who_lhfa", "who_hcfa", "who_wfl", "cdc_wtage", "cdc_statage", "cdc_bmiage"
]
Sex = Literal["M", "F"]

_DATA_DIR = Path(__file__).resolve().parent / "data"


@dataclass(frozen=True)
class LMS:
    l: float
    m: float
    s: float


@lru_cache(maxsize=None)
def _load(chart: str, sex: str) -> tuple[tuple[float, ...], tuple[LMS, ...]]:
    xs: list[float] = []
    vals: list[LMS] = []
    with open(_DATA_DIR / f"{chart}.csv", newline="") as fh:
        for row in csv.DictReader(fh):
            if row["sex"] != sex:
                continue
            xs.append(float(row["x"]))
            vals.append(LMS(float(row["L"]), float(row["M"]), float(row["S"])))
    return tuple(xs), tuple(vals)


def lms_at(chart: ChartId, sex: Sex, x: float) -> LMS | None:
    """LMS parameters at ``x``, linearly interpolated; ``None`` outside the table."""
    xs, vals = _load(chart, sex)
    if not xs or x < xs[0] or x > xs[-1]:
        return None
    i = bisect_left(xs, x)
    if xs[i] == x:
        return vals[i]
    x0, x1 = xs[i - 1], xs[i]
    t = (x - x0) / (x1 - x0)
    a, b = vals[i - 1], vals[i]
    return LMS(a.l + (b.l - a.l) * t, a.m + (b.m - a.m) * t, a.s + (b.s - a.s) * t)


def chart_range(chart: ChartId, sex: Sex) -> tuple[float, float] | None:
    """(min x, max x) covered by a chart table, or ``None`` if it is empty."""
    xs, _ = _load(chart, sex)
    return (xs[0], xs[-1]) if xs else None
