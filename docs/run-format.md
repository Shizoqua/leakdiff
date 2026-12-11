# Run format: `leakdiff.run/1`

A run file is JSON Lines: one header line, then one line for each query. The code that writes it runs where the raw content is, on your machine or your CI runner. The file itself holds IDs, positions, counts and hashes. It holds no record values, no retrieved text and no questions.

The examples on this page are taken from [`examples/quickstart/baseline.jsonl`](../examples/quickstart/baseline.jsonl), wrapped over several lines to be readable. In the file, each is one line. A test checks that this page and that file agree.

The easiest way to write a run file is from Python, as [`examples/quickstart/record_run.py`](../examples/quickstart/record_run.py) does. The rest of this page is for writing one from another language.

## Header

```json
{"kind": "header", "format": "leakdiff.run/1", "run_id": "baseline",
 "labels_sha256": "2d4c236a7049225d5ceb05ff5a7c1412ed3ed18ee3921432959f73e358c115e9",
 "stages": {"retrieved": "observed", "model_input": "observed"},
 "system": {"top_k": 2}}
```

| Key | Meaning |
| --- | --- |
| `format` | Always `leakdiff.run/1`. |
| `run_id` | A plain identifier for the run. |
| `labels_sha256` | Required. The digest of the labels the IDs in this file come from. See below. A missing, malformed or different digest stops the comparison with exit status 2. |
| `stages` | Each of `retrieved` and `model_input` is `observed` or `unobserved`. Every query line must agree. |
| `system` | The settings, so a report can say what changed. Only settings on the allowed list may appear, each of its own kind. [Privacy of runs and reports](privacy.md#settings) has the list. Model and index names are stored as fingerprints. Anything else is refused. |

### The labels digest

`labels_sha256` is the SHA-256 of the labels file's JSON, written in one fixed way: keys sorted, `,` and `:` as separators with no spaces, characters outside ASCII kept as they are, encoded as UTF-8. In Python:

```python
import hashlib, json

labels = json.load(open("labels.json", encoding="utf-8"))
canonical = json.dumps(labels, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
```

`leakdiff validate RUN --labels labels.json` prints the first 12 digits of the digest, so you can check yours.

## Query line

```json
{"kind": "query", "query_id": "Q2", "status": "ok",
 "stages": {
   "retrieved": {"observed": true, "chars": 193,
     "fields": ["F01", "F02"], "records": ["R01"], "evidence": ["E02"],
     "items": [
       {"chars": 101, "end": 101, "item_id": "s-47dce39b599f0e76#r1", "rank": 1, "source_id": "s-47dce39b599f0e76", "start": 0},
       {"chars": 92, "end": 92, "item_id": "s-3426a82b5ea1208d#r2", "rank": 2, "source_id": "s-3426a82b5ea1208d", "start": 0}]},
   "model_input": {"observed": true, "chars": 193,
     "fields": ["F01", "F02"], "records": ["R01"], "evidence": ["E02"],
     "items": [
       {"chars": 101, "end": 101, "item_id": "s-47dce39b599f0e76#r1", "rank": 1, "source_id": "s-47dce39b599f0e76", "start": 0},
       {"chars": 92, "end": 92, "item_id": "s-3426a82b5ea1208d#r2", "rank": 2, "source_id": "s-3426a82b5ea1208d", "start": 0}]}}}
```

| Key | Meaning |
| --- | --- |
| `query_id` | The ID of a task in the labels. |
| `status` | `ok` or `error`. |
| `role` | Optional. Overrides the task's role from the labels. It must be a role the labels register. |
| `items` | What the stage held, in rank order. `[]` means the stage was observed and held nothing. |
| `fields` | IDs of the fields whose spans or values were fully present in the stage. |
| `records` | IDs of the records with at least one complete disclosure set present. |
| `evidence` | IDs of the evidence present. |
| `chars` | Characters held, counted once where items overlap. |

Each item has:

| Key | Meaning |
| --- | --- |
| `source_id` | An opaque ID for the source file: `s-` and 16 hex digits. See below. A file path is refused. |
| `item_id` | `<source_id>#<suffix>`. The suffix is 1 to 40 letters, digits or `_.:~=+-`. |
| `rank` | The item's position, from 1. |
| `start`, `end` | Character positions in the source, where known. |
| `chars` | Characters in the item. |
| `content_sha256` | Optional. The SHA-256 of the item's text. |
| `unverified` | `true` when the item has no verified position in its source. Nothing is credited from it, and the comparison is incomplete. |

### Source IDs

A source ID is `s-` followed by the first 16 hex digits of an HMAC-SHA256. The key is the labels digest, as 32 bytes. The message is the source path as written in the labels, encoded as UTF-8. In Python:

```python
import hashlib, hmac

source_id = "s-" + hmac.new(bytes.fromhex(digest), path.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
```

`leakdiff source-id PATH --labels labels.json` prints the ID for a path. Source IDs keep file names out of runs and reports, but they are not secret. The key is printed in every run and report, so anyone with one of those can test a guessed file name.

## Rules the loader enforces

- An observed stage must state `items`, `fields`, `records`, `evidence` and `chars`, even when they are empty. `[]` and `0` are observations. A missing key is not.
- An observed stage with no items must have empty `fields`, `records` and `evidence`, and `chars` of 0.
- Every ID must be one the labels define. `records` must be exactly what the labels' disclosure sets give for `fields`. No ID may repeat.
- An unobserved stage carries nothing but `{"observed": false}`.
- A query that failed has `"status": "error"` and an optional `error_code`, a plain identifier. It carries no stages and no message, because a message could hold content.
- Keys outside the format are refused.

A query that is absent from the file is **missing**. Missing and errored queries make the comparison incomplete. They are never counted as zero exposure.

## How fields, records and evidence are derived

- A label that matches by position counts as present when every character of its span that is not whitespace was returned. Overlapping items from the same source are merged first.
- A label that matches by `text` is compared after lower-casing and collapsing whitespace, and must appear inside one item.
- Records follow from fields through the labels' disclosure sets, so a run and its labels must match.

## Text-only items

Some systems can show the text that reached a stage but not where it came from. The request an agent sends to its model is the usual case. Such text is recorded as a **text-only item**: `{"item_id": "t#r1", "text_only": true, "rank": 1, "chars": 2310, "content_sha256": "..."}`. It has no `source_id`, `start` or `end`, and like every item it holds no text, only its length and digest.

Labels are looked for inside it:

- A label that matches by `text` is looked for as above.
- A label that matches by position is looked for by its passage: the text between `start` and `end` in the corpus, lower-cased with whitespace collapsed, must appear inside the item. This needs the corpus at recording time.

Two flags make a comparison of that question incomplete:

- `"unchecked": true`: some position labels point at a source that was not in the corpus, so their passages could not be looked for.
- `"truncated": true`: the host cut the text short before it was recorded. Any item may carry it.

The report lists such stages under `stages_matched_by_text`, and the headline says so, for example `PASS (model input matched by text)`.

### Defined behaviour

| Case | Result | Test |
| --- | --- | --- |
| A position label's passage appears in a text-only item, and the corpus was given | The field counts as present | `test_row1_span_labels_match_inside_text_when_the_corpus_is_given` |
| The passage appears with different case or spacing | The field counts as present | `test_row2_text_reformatted_only_in_case_and_spacing_still_matches` |
| The passage was rewritten, reordered or escaped | Not found. This is the limit of matching by text | `test_row3_rewritten_text_is_not_matched_which_is_the_documented_limit` |
| Position labels, no corpus | `unchecked`, so INCOMPLETE (`partial_content`) | `test_row4_text_with_span_labels_and_no_corpus_is_incomplete` |
| The host cut the text short | `truncated`, so INCOMPLETE (`partial_content`) | `test_row5_text_the_host_cut_short_is_incomplete` |
| Text labels only, no corpus | Looked for as usual, not `unchecked` | `test_row6_text_labels_match_text_items_without_a_corpus` |
| Nothing changed, text-only on both sides | PASS, and the headline says the stage was matched by text | `test_row7_unchanged_text_passes_and_says_it_was_matched_by_text` |
| Runs with no text-only items | Exactly as in 0.2.0 | `test_row8_runs_without_text_items_report_exactly_as_before` and `test_regression_0_2_0.py` |

The tests are in `tests/test_recorder_and_text.py`.
