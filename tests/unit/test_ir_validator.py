from __future__ import annotations

import copy

import pytest

from strata.ir.span import IRValidationError
from strata.ir.validator import validate_ir


def test_validate_accepts_canonical_layers(
    sample_core4_exit42,
    sample_core3_exit42,
    sample_core2_exit42,
    sample_core1_exit42,
):
    validate_ir(sample_core4_exit42, "core4")
    validate_ir(sample_core3_exit42, "core3")
    validate_ir(sample_core2_exit42, "core2")
    validate_ir(sample_core1_exit42, "core1")


def test_validate_rejects_missing_span(sample_core4_exit42):
    broken = copy.deepcopy(sample_core4_exit42)
    del broken["body"][0]["span"]
    with pytest.raises(IRValidationError):
        validate_ir(broken, "core4")


@pytest.mark.parametrize("bad_span", [
    {"file": "", "line": 1, "col": 1},
    {"file": "a.core", "line": 0, "col": 1},
    {"file": "a.core", "line": 1, "col": 0},
    {"file": "a.core", "line": -2, "col": 3},
])
def test_validate_rejects_invalid_span_values(sample_core4_exit42, bad_span):
    broken = copy.deepcopy(sample_core4_exit42)
    broken["body"][0]["span"] = bad_span
    with pytest.raises(IRValidationError):
        validate_ir(broken, "core4")


def test_validate_rejects_missing_tags(sample_core2_exit42):
    broken = copy.deepcopy(sample_core2_exit42)
    del broken["body"][0]["tags"]
    with pytest.raises(IRValidationError):
        validate_ir(broken, "core2")


def test_validate_rejects_unknown_layer(sample_core4_exit42):
    with pytest.raises(IRValidationError):
        validate_ir(sample_core4_exit42, "core99")
