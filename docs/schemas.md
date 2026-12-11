# Schemas and the conformance set

[`schemas/`](../schemas/) holds a JSON Schema (draft 2020-12) for each LeakDiff format. A program in any language can use one to check a file's structure without LeakDiff.

| Schema | Format | What one document is |
| --- | --- | --- |
| [`run.schema.json`](../schemas/run.schema.json) | `leakdiff.run/1` | One line of a run file: the header or a query line. |
| [`labels.schema.json`](../schemas/labels.schema.json) | `leakdiff.labels/1` | A whole labels file. |
| [`report.schema.json`](../schemas/report.schema.json) | `leakdiff.report/1` | A whole JSON report from `leakdiff compare --json`. |
| [`capture.schema.json`](../schemas/capture.schema.json) | `leakdiff.capture/1` | One line of a capture. A capture holds raw text: keep it private. |

Run files and captures are JSON Lines, so check each line on its own.

## What a schema does not check

A schema checks one document's structure. LeakDiff checks more, so a file that passes a schema can still be refused. A schema cannot check:

- rules that join the lines of a file: the first line is the header, each query line agrees with the header's stages, no query appears twice;
- rules that join two files: a run's `labels_sha256` is the digest of the labels, and every ID in a run is defined in the labels;
- rules that join two values: an `item_id` starts with its `source_id`, a span starts before it ends, a task lists no record as both relevant and forbidden, `records` follow from `fields`.

`leakdiff validate RUN --labels labels.json` checks all of it for a run file.

## The conformance set

[`conformance/`](../conformance/) holds 55 small files, all made up. [`cases.json`](../conformance/cases.json) gives two answers for each: what LeakDiff does with it (`accepted`, or the error code), and whether the schema accepts it.

| Format | Both accept | Both refuse | Only LeakDiff refuses | Known difference |
| --- | --- | --- | --- | --- |
| run | 4 | 15 | 9 | 3 |
| labels | 3 | 7 | 4 | 1 |
| capture | 3 | 4 | 2 | 0 |

Run and capture files use the labels in `conformance/labels/valid.json`. Captures are imported with the two-file corpus in `conformance/corpus/`. `tools/make_conformance.py` writes every file, and `tests/test_conformance.py` checks both answers for each one. The tests also check that every committed run and labels file in this repository passes its schema, and that every report from the 0.2.0 regression set and from the conformance runs passes the report schema.

## Known differences

The schemas follow the format pages. In these cases LeakDiff accepts a file that the schema refuses. They are listed, not changed, because changing them would refuse input that LeakDiff accepts today.

| Case | What LeakDiff accepts |
| --- | --- |
| `run/known-difference-id-newline.jsonl` | An identifier that ends with a newline. Python's `$` matches just before a final newline. The schemas end their patterns with `(?![\s\S])`, which is the true end in Python and JavaScript. |
| `run/known-difference-stage-extra-key.jsonl` | A key outside the format inside an observed stage. [The run format](run-format.md#rules-the-loader-enforces) says such keys are refused, and LeakDiff refuses them everywhere else in a run. |
| `run/known-difference-error-stages-null.jsonl` | A failed query whose `stages` is `null`, or another empty value, instead of absent or `{}`. |
| `labels/known-difference-position-as-text.json` | A span position written as a string of digits, such as `"18"`. |

Two smaller ones have no case file. LeakDiff accepts `null` for a run query's optional `role` and `error_code`. And for a whole number written with a decimal point, such as `1.0`, it is the other way round: JSON Schema counts it as an integer, LeakDiff refuses it. `run/item-whole-number-with-point.jsonl` shows that one.

## Using a schema

In Python, with the `jsonschema` package:

```python
import json
from jsonschema import Draft202012Validator

validator = Draft202012Validator(json.load(open("schemas/run.schema.json", encoding="utf-8")))
with open("run.jsonl", encoding="utf-8") as lines:
    for number, line in enumerate(lines, start=1):
        for error in validator.iter_errors(json.loads(line)):
            print(f"line {number}: {error.message}")
```

`jsonschema` is used only by the tests. LeakDiff itself needs only the Python standard library.
