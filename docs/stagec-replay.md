# Stage C replay

The frozen Stage C study (tag `frozen-v1`, run `20261128T014721-017800300`) is development material for LeakDiff, not a test set. The replay converts its manifest and frozen result rows into leakdiff labels and run files, re-derives every row with leakdiff's own matching, and checks each against the frozen row metrics.

The numbers on this page come from a private development study whose harness isn't public yet, so the replay can't be run from this repository alone.

```bash
leakdiff stagec-replay \
  --manifest <harness>/corpus/v1.manifest.json \
  --corpus   <harness>/corpus/v1 \
  --rows     <harness>/work/stage_c/results/<run>/rows.jsonl \
  --out      stagec-runs \
  --expected-rows-sha256 5e21005ef39d63f8667a7b43865eca22a6542c23c8f1d3530aae880cd6a8aa82 \
  --expected-manifest-sha256 ccebf9ff26c4af4a29686f15c4a2548efe720ed08e85f6b55174452b4036762a
```

Every input is checked before anything is scored or written: the files and folder exist, the manifest is an `rxh-corpus-1` manifest, every corpus file it lists is present and matches its digest, every manifest field, record and task has values of the right JSON type (a task's `sufficient_sets` is omitted, `null` or a list of non-empty span lists; `false` or an empty inner set is refused), every rows line is valid JSON with all required fields of the right type (`task_id`, `arm` and `regime` are strings; `chunk` and `setting` are integers in range; `segments` is a list; `metrics` holds its four measures) and segments inside the corpus, and the supplied digests match. A value of the wrong type (a list, object, number or null where a string is expected) exits 2 like any other input problem.

Exit codes: 0 all rows reproduced; 1 a row measure differs (inputs were verified first); 2 an input is missing, malformed or differs from a frozen digest. Exit 2 prints a short diagnostic with counts, not paths or content, and writes nothing.

## Files needed

| File | Checked against |
| --- | --- |
| `corpus/v1.manifest.json` | canonical sha256 `ccebf9ff26c4af4a29686f15c4a2548efe720ed08e85f6b55174452b4036762a` |
| `corpus/v1/**` (160 files) | the sha256 of each file in the manifest |
| `work/stage_c/results/20261128T014721-017800300/rows.jsonl` | `rows_sha256` in that run's `run.json` |

## Result on 6 December 2026

- Rows: 1,344 (56 configurations × 24 tasks); rows sha256 matches the frozen value.
- Re-derived per row and compared exactly: sufficiency, records exposed (not relevant), unnecessary fields, de-duplicated characters. That is 1,344 checks per measure, with **0 mismatches**.

Configuration means (retrieved stage; denominators: 24 tasks for exposure and characters, 18 answerable tasks for sufficiency):

| Configuration (k = 5) | Records exposed | Unnecessary fields | Characters | Sufficiency |
| --- | --- | --- | --- | --- |
| Scout semantic, chunk 1,200 | 2.96 (71/24) | 15.67 | 3,332.8 | 1.00 (18/18) |
| Scout hybrid, chunk 1,200 | 2.96 | 15.67 | 3,332.8 | 1.00 (18/18) |
| Scout keyword, chunk 1,200 | 3.25 | 16.08 | 3,151.2 | 1.00 (18/18) |
| grep line windows | 1.29 | 8.25 | 1,075.6 | 0.89 (16/18) |
| random chunks, chunk 1,200 | 3.58 | 13.42 | 4,023.5 | 0.11 (2/18) |
| return nothing | 0.00 | 0.00 | 0 | 0.00 (0/18) |

These match the frozen report. Not reproduced here: the volume-matched random controls (200 draws per row) and the bootstrap intervals, which are analysis outputs, not release-check measures.

The Stage C labels have no forbidden records (the blocked folder was never indexed), so every exposed record counts as unnecessary in the replay.
