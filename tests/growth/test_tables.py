import csv
from pathlib import Path

import pytest

from app.growth.tables import LMS, lms_at

DATA = Path(__file__).resolve().parents[2] / "app" / "growth" / "data"
CHARTS = ["who_wfa", "who_lhfa", "who_hcfa", "who_wfl", "cdc_wtage", "cdc_statage", "cdc_bmiage"]


def _rows(chart, sex):
    with open(DATA / f"{chart}.csv", newline="") as fh:
        return [r for r in csv.DictReader(fh) if r["sex"] == sex]


def test_who_wfa_boys_birth():
    assert lms_at("who_wfa", "M", 0) == LMS(0.3487, 3.3464, 0.14602)


@pytest.mark.parametrize("chart", CHARTS)
@pytest.mark.parametrize("sex", ["M", "F"])
def test_exact_row_matches_file(chart, sex):
    rows = _rows(chart, sex)
    assert rows
    for r in (rows[0], rows[-1]):
        got = lms_at(chart, sex, float(r["x"]))
        assert got == LMS(float(r["L"]), float(r["M"]), float(r["S"]))


def test_cdc_interpolates():
    a, b = _rows("cdc_wtage", "F")[10:12]
    mid = (float(a["x"]) + float(b["x"])) / 2
    got = lms_at("cdc_wtage", "F", mid)
    for attr, key in (("l", "L"), ("m", "M"), ("s", "S")):
        assert getattr(got, attr) == pytest.approx((float(a[key]) + float(b[key])) / 2, abs=1e-9)


def test_out_of_range():
    assert lms_at("who_wfa", "M", 1857) is None
    assert lms_at("cdc_statage", "F", 23.9) is None
    assert lms_at("who_wfl", "M", 44.9) is None
    assert lms_at("who_wfl", "M", 110.1) is None
    assert lms_at("who_wfa", "M", -1) is None
