"""SPD from the run length (v1.3).

Each LC method runs for a fixed time, so the chromatogram length names the
method even when the file name doesn't: plate-loader names carry no SPD at all.
"""

from __future__ import annotations

import pytest

from mdqc.classifier import spd_from_run_length
from mdqc.config.schema import Config
from mdqc.extractor.report import chromatogram_end_time
from mdqc.types import TargetMetric

RUN_LENGTHS = Config().spd_run_lengths_min
TOLERANCE = Config().spd_run_length_tolerance_min


@pytest.mark.parametrize(
    ("end_min", "spd"),
    [
        # The vendor's 24 runs of 8 Oct 2026 spanned these ranges.
        (6.38, 200), (6.40, 200), (3.93, 300), (3.95, 300), (2.29, 500), (2.30, 500),
        # A real 200 SPD Exploris run read here: 6.398 min.
        (6.398228645324707, 200),
        # A ZenoTOF 8600 500 SPD run: 2.27 min.
        (2.27, 500),
    ],
)
def test_each_method_is_recognised_by_its_run_length(end_min: float, spd: int) -> None:
    assert spd_from_run_length(end_min, RUN_LENGTHS, TOLERANCE) == spd


@pytest.mark.parametrize("end_min", [None, 6.97, 5.0, 1.0])
def test_a_run_matching_no_method_gives_no_spd(end_min: float | None) -> None:
    """6.97 min is a Vanquish Neo run: not one of the known methods, so no guess."""
    assert spd_from_run_length(end_min, RUN_LENGTHS, TOLERANCE) is None


def test_a_run_matching_two_methods_gives_no_spd() -> None:
    assert spd_from_run_length(5.0, {100: 4.95, 120: 5.05}, 0.1) is None


def test_a_new_method_is_a_settings_change() -> None:
    cfg = Config.model_validate({"spd_run_lengths_min": {60: 21.0}})
    assert spd_from_run_length(21.04, cfg.spd_run_lengths_min, cfg.spd_run_length_tolerance_min) == 60


def _target(**extra: float) -> TargetMetric:
    return TargetMetric(target_id="T", peptide_sequence="PEP", extra_metrics=dict(extra))


def test_the_longest_pivoted_end_time_is_the_run_length_and_the_columns_go() -> None:
    """MDQC's own report pivots one column per transition, named after the
    replicate, so those columns would differ on every run if left in."""
    targets = [
        _target(**{"0 SSC_r01 ChromatogramEndTime": 6.3855, "1 SSC_r01 ChromatogramEndTime": 6.3985,
                   "PrecursorCharge": 2.0}),
        _target(**{"0 SSC_r01 ChromatogramEndTime": 6.12}),
    ]
    assert chromatogram_end_time(targets) == pytest.approx(6.3985)
    assert targets[0].extra_metrics == {"PrecursorCharge": 2.0}
    assert targets[1].extra_metrics == {}


def test_a_plain_end_time_column_is_read_and_kept() -> None:
    """A transition-level report has a single ChromatogramEndTime column,
    already in some payloads; it stays."""
    targets = [_target(**{"Chromatogram End Time": 2.27}), _target(ChromatogramEndTime=2.26)]
    assert chromatogram_end_time(targets) == pytest.approx(2.27)
    assert targets[0].extra_metrics == {"Chromatogram End Time": 2.27}


def test_a_report_without_an_end_time_gives_none() -> None:
    assert chromatogram_end_time([_target(PrecursorCharge=2.0)]) is None
    assert chromatogram_end_time([]) is None


def test_the_bundled_report_asks_skyline_for_the_end_time() -> None:
    from pathlib import Path

    skyr = Path(__file__).resolve().parents[2] / "assets" / "MD_QC_Report.skyr"
    assert "Chromatogram.ChromatogramEndTime" in skyr.read_text(encoding="utf-8")
