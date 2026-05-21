"""
Structural validation of qualef.json.

These tests act as a contract — they catch accidental edits to the JSON
(wrong IDs, missing fields, broken penalty structure) without requiring a DB.
"""

import json
from pathlib import Path

import pytest

QUALEF_PATH = Path(__file__).parents[2] / "src" / "datagenteer" / "eval" / "qualef.json"
EVAL_DIR = Path(__file__).parents[2] / "src" / "datagenteer" / "eval"

EXPECTED_IDS = set(range(1, 34))   # 1–33 inclusive
REQUIRED_CRITERION_KEYS = {"id", "cluster", "description", "automatability",
                            "automated", "check_module", "penalties"}
PENALTY_BAND_NAMES = {"max", "serious", "moderate", "minor"}
REQUIRED_BAND_KEYS = {"description", "penalty"}


@pytest.fixture(scope="module")
def qualef():
    with open(QUALEF_PATH) as f:
        return json.load(f)


@pytest.fixture(scope="module")
def criteria(qualef):
    return qualef["criteria"]


@pytest.fixture(scope="module")
def criteria_by_id(criteria):
    return {c["id"]: c for c in criteria}


# ---------------------------------------------------------------------------
# Top-level structure
# ---------------------------------------------------------------------------

def test_qualef_has_criteria_key(qualef):
    assert "criteria" in qualef


def test_all_ids_present(criteria_by_id):
    assert set(criteria_by_id.keys()) == EXPECTED_IDS


def test_no_duplicate_ids(criteria):
    ids = [c["id"] for c in criteria]
    assert len(ids) == len(set(ids))


def test_ids_are_integers(criteria):
    for c in criteria:
        assert isinstance(c["id"], int), f"ID {c['id']!r} is not an int"


# ---------------------------------------------------------------------------
# Per-criterion required fields
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("cid", sorted(EXPECTED_IDS))
def test_criterion_has_required_keys(criteria_by_id, cid):
    c = criteria_by_id[cid]
    missing = REQUIRED_CRITERION_KEYS - set(c.keys())
    assert not missing, f"ID {cid} missing keys: {missing}"


@pytest.mark.parametrize("cid", sorted(EXPECTED_IDS))
def test_cluster_is_non_empty_string(criteria_by_id, cid):
    cluster = criteria_by_id[cid]["cluster"]
    assert isinstance(cluster, str) and cluster.strip(), f"ID {cid} bad cluster: {cluster!r}"


@pytest.mark.parametrize("cid", sorted(EXPECTED_IDS))
def test_automatability_valid(criteria_by_id, cid):
    valid = {"P", "H", "(P->H)"}
    val = criteria_by_id[cid]["automatability"]
    assert val in valid, f"ID {cid} automatability {val!r} not in {valid}"


@pytest.mark.parametrize("cid", sorted(EXPECTED_IDS))
def test_automated_field_type(criteria_by_id, cid):
    val = criteria_by_id[cid]["automated"]
    assert val is None or isinstance(val, bool), \
        f"ID {cid} automated {val!r} must be bool or null"


# ---------------------------------------------------------------------------
# Penalty bands
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("cid", sorted(EXPECTED_IDS))
def test_all_bands_present(criteria_by_id, cid):
    bands = set(criteria_by_id[cid]["penalties"].keys())
    assert bands == PENALTY_BAND_NAMES, f"ID {cid} penalty keys: {bands}"


@pytest.mark.parametrize("cid", sorted(EXPECTED_IDS))
def test_band_has_required_keys(criteria_by_id, cid):
    for band_name, band in criteria_by_id[cid]["penalties"].items():
        missing = REQUIRED_BAND_KEYS - set(band.keys())
        assert not missing, f"ID {cid} band {band_name!r} missing keys: {missing}"


@pytest.mark.parametrize("cid", sorted(EXPECTED_IDS))
def test_band_penalty_is_non_positive(criteria_by_id, cid):
    for band_name, band in criteria_by_id[cid]["penalties"].items():
        if band["penalty"] is None:
            continue  # null = band not applicable for this criterion
        assert band["penalty"] <= 0, \
            f"ID {cid} band {band_name!r} penalty {band['penalty']} > 0"


@pytest.mark.parametrize("cid", sorted(EXPECTED_IDS))
def test_max_penalty_not_less_than_serious(criteria_by_id, cid):
    """Max penalty should be ≤ serious penalty (more negative = worse).
    Null bands are not applicable for this criterion — skip comparison."""
    p = criteria_by_id[cid]["penalties"]
    max_pen = p["max"]["penalty"]
    serious_pen = p["serious"]["penalty"]
    if max_pen is None or serious_pen is None:
        return
    assert max_pen <= serious_pen, \
        f"ID {cid}: max penalty {max_pen} should be ≤ serious penalty {serious_pen}"


# ---------------------------------------------------------------------------
# check_module paths
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("cid", sorted(EXPECTED_IDS))
def test_check_module_path_exists_if_set(criteria_by_id, cid):
    module = criteria_by_id[cid]["check_module"]
    if module is None:
        return
    path = EVAL_DIR / module
    assert path.exists(), f"ID {cid} check_module {module!r} does not exist at {path}"


def test_automated_true_implies_check_module(criteria_by_id):
    """Every criterion with automated=True must have a check_module."""
    for cid, c in criteria_by_id.items():
        if c["automated"] is True:
            assert c["check_module"] is not None, \
                f"ID {cid} has automated=true but check_module is null"


def test_automated_true_needs_check_module_and_null_may_have_one(criteria_by_id):
    """automated=True must have a check_module.
    automated=null (H or signal check) may have a check_module when a programmatic
    signal is surfaced for human review (e.g. ID 30 naming)."""
    for cid, c in criteria_by_id.items():
        if c["automated"] is True:
            assert c["check_module"] is not None, \
                f"ID {cid} has automated=true but check_module is null"
