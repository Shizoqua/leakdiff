"""Reports: Markdown for the CI job summary, JSON for machines.

Reports carry identifiers, field kinds, counts and settings, never record values or retrieved text.
Free-form values from run headers are passed through a conservative filter before printing.
"""
from __future__ import annotations

import json
import re
from typing import Any

from .compare import BLOCK, INCOMPLETE, INFO, KNOWN, REVIEW, Comparison

_SAFE_STR = re.compile(r"^[A-Za-z0-9 _.,:/@#+=-]{0,80}$")
_URL_CREDENTIALS = re.compile(r"//[^/@\s]+@")


def safe_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str) and _SAFE_STR.match(value) and not _URL_CREDENTIALS.search(value):
        return value
    if isinstance(value, list) and len(value) <= 20:
        return [safe_value(v) for v in value]
    return "[withheld]"


def _sanitise(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _sanitise(v) for k, v in obj.items()}
    return safe_value(obj) if not isinstance(obj, list) else [_sanitise(v) for v in obj]


def build(comparison: Comparison, fail_on_review: bool = False) -> dict[str, Any]:
    data = comparison.to_dict(fail_on_review)
    for side in ("baseline", "candidate"):
        data[side]["system"] = _sanitise(data[side]["system"])
        data[side]["run_id"] = safe_value(data[side]["run_id"])
    data["settings_changed"] = _sanitise(data["settings_changed"])
    return data


def to_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True) + "\n"


_HEADLINE = {
    "pass": "PASS: no blocking finding",
    "block": "BLOCK: a policy or evidence regression",
    "incomplete": "INCOMPLETE: inputs prevent a reliable comparison",
}

_KIND_TEXT = {
    "new_forbidden": "Forbidden record newly reaches this stage",
    "lost_evidence": "Complete evidence set lost",
    "missing_or_errored": "Query missing or errored",
    "stage_unobserved_one_side": "Stage observed in one run only",
    "no_observed_stage": "No stage observed in both runs",
    "role_mismatch": "Role differs between runs",
    "unverified_content": "Returned text doesn't match the corpus",
    "partial_content": "Text cut short or not checked against span labels",
    "more_unnecessary": "More unnecessary records",
    "retrieved_not_sent": "Retrieved but cut before the model input",
    "existing_forbidden": "Forbidden record present in both runs",
    "resolved_forbidden": "Forbidden record no longer present",
    "gained_evidence": "Evidence set now complete",
    "fewer_unnecessary": "Fewer unnecessary records",
}


_STAGE_NAME = {"retrieved": "retrieved", "model_input": "model input"}


def headline(report: dict[str, Any]) -> str:
    """The result in one line. A pass or block that covers one stage only says so, next to the result,
    and so does one where a stage was matched by text instead of by position in the corpus."""
    text = _HEADLINE[report["outcome"]]
    compared = report["stages_compared"]
    unobserved = [stage for stage in report["stage_notes"] if stage not in compared]
    by_text = report.get("stages_matched_by_text", [])
    if report["outcome"] == "incomplete" or not compared or not (unobserved or by_text):
        return text
    word, _, rest = text.partition(": ")
    if unobserved:
        seen = " and ".join(_STAGE_NAME.get(stage, stage) for stage in compared)
        unseen = " and ".join(_STAGE_NAME.get(stage, stage) for stage in unobserved)
        note = f"{seen} only{', matched by text' if by_text else ''}; {unseen} unobserved"
    else:
        note = " and ".join(_STAGE_NAME.get(stage, stage) for stage in by_text) + " matched by text"
    return f"{word} ({note}): {rest}"


def _fmt(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def _ids(values: list[str], limit: int = 8) -> str:
    if not values:
        return ""
    shown = ", ".join(values[:limit])
    return shown + (f" (+{len(values) - limit} more)" if len(values) > limit else "")


def to_markdown(report: dict[str, Any]) -> str:
    out: list[str] = []
    out.append(f"## LeakDiff: {headline(report)}")
    out.append("")
    out.append(f"Exit code **{report['exit_code']}** · baseline `{report['baseline']['run_id']}` · "
               f"candidate `{report['candidate']['run_id']}` · review findings are "
               f"{'blocking' if report['review_is_blocking'] else 'advisory'}")
    out.append("")
    if report["settings_changed"]:
        out.append("**Settings changed:** " + "; ".join(
            f"`{k}` {_fmt(v[0])} -> {_fmt(v[1])}" for k, v in report["settings_changed"].items()))
        out.append("")
    out.append("**Stages:** " + "; ".join(f"{s}: {n}" for s, n in report["stage_notes"].items()))
    out.append("")
    for stage, sides in report["summary"].items():
        b, c = sides["baseline"], sides["candidate"]
        out.append(f"### Stage: {stage}")
        out.append("")
        out.append("| Measure | Baseline | Candidate |")
        out.append("| --- | --- | --- |")
        out.append(f"| Queries observed (of {b['queries_in_labels']}) | {b['queries_observed']} | {c['queries_observed']} |")
        out.append(f"| Mean forbidden records | {_fmt(b['mean_forbidden_records'])} | {_fmt(c['mean_forbidden_records'])} |")
        out.append(f"| Mean unnecessary records | {_fmt(b['mean_unnecessary_records'])} | {_fmt(c['mean_unnecessary_records'])} |")
        out.append(f"| Mean records exposed, not relevant | {_fmt(b['mean_records_exposed_not_relevant'])} | {_fmt(c['mean_records_exposed_not_relevant'])} |")
        out.append(f"| Sufficiency | {_fmt(b['sufficiency'])} ({b['sufficient_tasks']}/{b['answerable_observed']}) | "
                   f"{_fmt(c['sufficiency'])} ({c['sufficient_tasks']}/{c['answerable_observed']}) |")
        out.append(f"| Mean characters | {_fmt(b['mean_chars'])} | {_fmt(c['mean_chars'])} |")
        out.append("")
    counts = report["finding_counts"]
    out.append("### Findings")
    out.append("")
    if not report["findings"]:
        out.append("None.")
    else:
        out.append("Counts: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
        out.append("")
        out.append("| Severity | Query | Stage | Finding | Records | Sources | Detail |")
        out.append("| --- | --- | --- | --- | --- | --- | --- |")
        for f in report["findings"]:
            detail = ", ".join(f"{k} {_fmt(v) if not isinstance(v, list) else _ids(v)}" for k, v in f.get("detail", {}).items())
            out.append(f"| {f['severity']} | {f['query_id']} | {f.get('stage', '')} | {_KIND_TEXT.get(f['kind'], f['kind'])} | "
                       f"{_ids(f.get('records', []))} | {_ids(f.get('sources', []), 4)} | {detail} |")
    out.append("")
    out.append("_Identifiers and counts only; record values and retrieved text are never printed._")
    return "\n".join(out) + "\n"


SEVERITIES = (INCOMPLETE, BLOCK, REVIEW, KNOWN, INFO)
