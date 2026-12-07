"""Loose text matches (issue #11): ignore spacing and punctuation, keep everything else."""
from __future__ import annotations

import pytest

from leakdiff.errors import InputError
from leakdiff.labels import parse_labels
from leakdiff.occurrence import Segment, derive, loosen


def _labels(match: dict) -> dict:
    return {
        "format": "leakdiff.labels/1",
        "fields": {"F01": {"record": "R01", "kind": "phone", "match": match}},
        "records": {"R01": {"disclosure_sets": [["F01"]]}},
        "tasks": {"T1": {"answerable": False, "role": "agent"}},
        "roles": {"agent": {"forbidden_records": ["R01"]}},
    }


def _fields(match: dict, item: str) -> list[str]:
    labels = parse_labels(_labels(match))
    return derive([Segment(source="doc", text=item, item_id="i1")], labels, None)["fields"]


@pytest.mark.parametrize("value,item", [
    ("07700 900226", "Call 07700900226 after six."),                # spaces removed
    ("07700900248", "Mobile: 07700 900 248."),                      # spaces added
    ("TEST-ACC-66035", "Paid from account TEST-ACC 66035 today."),  # separator changed
    ("+44 (0)7700 900215", "tel +44-0-7700-900215"),                # brackets and dashes
    ("Bram.Ystrad@example.test", "email BRAM_YSTRAD@EXAMPLE.TEST now"),
])
def test_loose_match_ignores_spacing_and_punctuation(value, item):
    assert _fields({"text": value, "loose": True}, item) == ["F01"]


@pytest.mark.parametrize("value,item", [
    ("07700 900226", "Call 07700900226 after six."),
    ("TEST-ACC-66035", "Paid from account TEST-ACC 66035 today."),
])
def test_without_loose_nothing_changes(value, item):
    assert _fields({"text": value}, item) == []
    assert _fields({"text": value, "loose": False}, item) == []


def test_loose_still_needs_the_same_characters():
    assert _fields({"text": "07700 900226", "loose": True}, "Call 07700 900227.") == []
    assert _fields({"text": "£52,900", "loose": True}, "Salary £52.9k") == []


def test_loose_folds_case():
    assert _fields({"text": "Fenwright", "loose": True}, "FENWRIGHT, Marisol") == ["F01"]


def test_loosen():
    assert loosen(" TEST-ACC 66035\n") == "testacc66035"


@pytest.mark.parametrize("match,message", [
    ({"text": "07700 900226", "loose": "yes"}, "loose must be true or false"),
    ({"text": "07700 900226", "loose": 1}, "loose must be true or false"),
    ({"text": "--", "loose": True}, "needs a letter or digit"),
    ({"source": "doc.txt", "start": 0, "end": 5, "loose": True}, "only allowed on a text match"),
    ({"source": "doc.txt", "start": 0, "end": 5, "loose": False}, "only allowed on a text match"),
])
def test_bad_loose_is_refused(match, message):
    with pytest.raises(InputError) as err:
        parse_labels(_labels(match))
    assert message in str(err.value)


def test_loose_on_evidence():
    raw = _labels({"text": "x1"})
    raw["evidence"] = {"E1": {"match": {"text": "Ref: AB-12 34", "loose": True}}}
    labels = parse_labels(raw)
    out = derive([Segment(source="doc", text="ref ab1234 found", item_id="i1")], labels, None)
    assert out["evidence"] == ["E1"]
