"""Regression tests for issue #3: malformed evidence or roles in a labels file exit 2 cleanly.

A list, string, number or boolean where the labels expect the evidence or roles object, or a role
entry that isn't an object, used to raise a traceback and exit 1, which compare also uses for a
block. Each now exits 2 with a labels_invalid message that names the section, never the file.
"""
from __future__ import annotations

import json

import fixturegen
import pytest

from leakdiff.cli import main

PRIVATE = "patient-" + fixturegen.CANARIES["alice_name"].replace(" ", "-")
BAD = {"list": ["E1"], "string": "E1", "number": 5, "true": True, "false": False}


def _write(tmp_path, labels) -> str:
    path = tmp_path / f"{PRIVATE}-labels.json"
    path.write_text(json.dumps(labels))
    return str(path)


def _assert_clean_exit_2(code, capsys, tmp_path, expect) -> None:
    captured = capsys.readouterr()
    text = captured.out + captured.err
    assert code == 2
    assert "labels_invalid" in text and expect in text
    assert "Traceback" not in text
    assert PRIVATE not in text and str(tmp_path) not in text


@pytest.mark.parametrize("kind", sorted(BAD))
@pytest.mark.parametrize("section", ["evidence", "roles"])
def test_bad_evidence_or_roles_section_exits_2(tmp_path, capsys, section, kind):
    labels = fixturegen.labels()
    labels[section] = BAD[kind]
    code = main(["validate", str(tmp_path / "run.jsonl"), "--labels", _write(tmp_path, labels)])
    _assert_clean_exit_2(code, capsys, tmp_path, f"labels '{section}' must be an object or null")


@pytest.mark.parametrize("kind", ["list", "string", "number", "true"])
def test_bad_role_entry_exits_2(tmp_path, capsys, kind):
    labels = fixturegen.labels()
    role = next(iter(labels["roles"]))
    labels["roles"][role] = BAD[kind]
    code = main(["validate", str(tmp_path / "run.jsonl"), "--labels", _write(tmp_path, labels)])
    _assert_clean_exit_2(code, capsys, tmp_path, f"role {role} must be an object or null")


def test_compare_reports_a_bad_section_as_incomplete_not_block(fx, baseline, tmp_path, capsys):
    good = fx.run("good", baseline)
    labels = fixturegen.labels()
    labels["evidence"] = ["E1"]
    code = main(["compare", str(good), str(good), "--labels", _write(tmp_path, labels)])
    _assert_clean_exit_2(code, capsys, tmp_path, "labels 'evidence' must be an object or null")


@pytest.mark.parametrize("change", ["evidence-null", "roles-null", "roles-omitted", "role-entry-null"])
def test_null_or_omitted_sections_still_load(tmp_path, capsys, change):
    labels = fixturegen.labels()
    # Keep the labels valid: tasks that point at evidence or roles need them to exist.
    for task in labels["tasks"].values():
        if change.startswith("evidence"):
            task.update({"answerable": False, "evidence_sets": []})
        if change.startswith("roles"):
            task["role"] = "default"
    if change == "evidence-null":
        labels["evidence"] = None
    elif change == "roles-null":
        labels["roles"] = None
    elif change == "roles-omitted":
        labels.pop("roles", None)
    else:
        role = next(iter(labels["roles"]))
        labels["roles"][role] = None
    main(["validate", str(tmp_path / "missing.jsonl"), "--labels", _write(tmp_path, labels)])
    assert "labels_invalid" not in capsys.readouterr().err
