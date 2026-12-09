# Milestone 1: local pass (6 December 2026)

The project was called need2know during Milestone 1 and was renamed LeakDiff (package `leakdiff`) on 7 December 2026. Commit history keeps the old name; these notes use the new one.

Scope: the baseline-versus-candidate CLI, the Hermes Scout exporter and end-to-end check, a mock model boundary, the Stage C replay, and a GitHub Actions example. Local branch `milestone-1`; nothing pushed or published.

## Decisions applied

1. **Stages.** Scout-only runs observe retrieval; the model input is recorded as unobserved. Results are reported only for stages observed in both runs. `leakdiff.boundary` records the final context after filtering and truncation, giving a real model-input stage.
2. **Identity and matching.** Stable record, field and evidence IDs, with per-stage occurrence lists derived locally where content is available. Run files keep IDs, offsets, counts and content hashes; a hash is an identity check, never a detector. Labels are JSON so the core stays dependency-free.
3. **States.** Observed-empty, unobserved, and missing or errored are distinct. A no-answer task with nothing retrieved passes. Lost evidence is its own finding. Existing forbidden exposure is always listed (severity `known`). A self-comparison yields no new regression; a swap reverses the deltas, and the block applies in one direction only.
4. **Outcomes.** 0 pass (review findings advisory), 1 block, 2 invalid or incomplete. The workflow shows each in the job summary and as the step result.
5. **Study material.** The frozen Stage C data is development material. When the paper is written, outcomes are classified against frozen labels; the checker's verdict is never the ground truth. Novelty stays provisional until the full-text review.

## Assumptions

- A record counts as exposed in a stage when any complete disclosure set is present across the stage's items (union per source), matching the frozen Stage C rule. Fields spread over two items of the same stage count, because both reach the model together.
- `more_unnecessary` compares counts per query with a default margin of 0; the records listed are those new in the candidate.
- `retrieved_not_sent` is computed within the candidate only, when both stages are observed.
- A role in the run overrides the task's role from the labels; a role that differs between runs makes the comparison incomplete.
- The Scout exporter narrows a result to its exact text inside the reported line range. Superseded by the review fixes below: text that can't be tied to the range (verbatim, or the same tokens in order) is stored as `unverified` and gets no credit; the whole line range is never credited.
- Performance targets (10,000 queries with 20 items each, under 60 s and 1 GB) are working targets, not requirements from users.

## Verification

```bash
pip install -e . pytest && python -m pytest -q                       # 36 passed, 1 skipped
LEAKDIFF_STAGEC_DIR=<harness> python -m pytest -q                          # 37 passed
leakdiff stagec-replay --manifest ... --corpus ... --rows ... --out stagec-runs \
  --expected-rows-sha256 5e21005ef39d63f8667a7b43865eca22a6542c23c8f1d3530aae880cd6a8aa82
python -m build && pip install dist/*.whl && leakdiff --version       # clean environment, no dependencies
```

## Open

- The workflow example has not run on GitHub; the Ollama image tag and the digest step are unverified there.
- Clean installs were checked on Linux only.
- The sdist doesn't yet run its own tests from the unpacked archive.
- No outside user has run the tool.

## Review fixes (7 December 2026)

An independent review (Linux, Hermes Scout 0.6.0: 36 passed, Stage C replay skipped) raised these; each has a regression test in `tests/test_review_fixes.py`.

1. **Settings and identifiers.** Run IDs, query, record, field, evidence, role and error IDs, source and item IDs, and settings are checked against fixed forms when written and when read. Unsafe values are refused with exit 2 instead of being scrubbed or withheld, and errors name the place, not the value. Unknown query IDs are counted, not listed. Scout metadata that isn't plain is left out.
2. **Labels digest.** `labels_sha256` is required, must be a sha256 hex digest and must match the labels in use.
3. **Annotations.** Observed stages must state `items`, `fields`, `records`, `evidence` and `chars`; IDs must be defined by the labels, unique, and `records` must follow from `fields`. Unobserved stages and error lines carry no observations. Unknown keys are refused.
4. **Roles.** A role in a run must be registered in the labels (`role_unknown`, exit 2). When a run's role forbids a record the task lists as relevant, forbidden wins.
5. **Empty versus missing.** `[]` and `0` are observations; a missing key, a missing query or an error is not.
6. **Scout text verification.** A result's text must be found at the reported line range (verbatim, or differing only in whitespace; tightened to token-by-token matching in the second review) before its span is credited. Otherwise the item is stored as `unverified`, nothing span-based is credited, and the comparison is incomplete.
7. **Replay digests.** `stagec-replay` exits 2 when the rows file, the manifest (`--expected-manifest-sha256`) or a corpus file differs from the frozen digests.

The new checks also caught two settings of our own with spaces (the replay's `source` and the boundary demo's `context_builder`); both now use plain values.

Documented: the example workflow compares settings on a shared corpus, and v0.1 blocks a forbidden record only when a complete disclosure set reaches the stage.

## Second review fixes (7 December 2026)

A second independent review (Linux, Python 3.12, Hermes Scout 0.6.0: 69 passed, 1 skipped) confirmed the role fix and accepted the complete-record disclosure rule for v0.1. It raised five more findings; regression tests are in `tests/test_review_fixes.py` (finding 1) and `tests/test_rereview_fixes.py` (findings 2 to 5).

1. **Sensitive metadata.** A credential passed as an allowed-looking setting still reached the run file, the JSON report and stdout. Settings now come from a fixed allowlist with a type or enumerated values per key; model and index names are stored as fingerprints. Sources and items appear only as opaque IDs derived from their paths and the labels digest; `leakdiff source-id` maps them back locally. Fixture record and field IDs are now codes (`R01`, `F01`), not names.
2. **Inconsistent empty observations.** An observed stage with no items can no longer claim fields, records, evidence or characters (exit 2). Genuine observed-empty results, including no-answer cases, stay valid.
3. **Word boundaries.** Scout passages are verified token by token: whitespace and line endings may differ, word boundaries may not; only the first and last tokens may be partial, where a chunk cut a word. Unverifiable passages get no span credit and make the comparison incomplete.
4. **Replay inputs.** Files, formats and digests are checked before anything is scored or written; any problem exits 2 with a count-based diagnostic and no traceback. Exit 1 now means only a row measure mismatch.
5. **Workflow message.** The block message is stage-neutral; the shared-corpus scope stays documented.

## Third review fixes (7 December 2026)

1. **File names in diagnostics.** Run files are named in errors and output by role ("baseline", "candidate", or "run1", "run2" for `validate`), never by file name; the labels file is "the labels file". Unreadable paths (a folder, permissions) also exit 2 without naming the file.
2. **Replay row fields.** Every required row field (`task_id`, `arm`, `chunk`, `regime`, `setting`, `segments`, `metrics` and its four measures) is checked for presence and kind, including against the settings allowlist, before any output is created. A missing or malformed field exits 2 with a diagnostic naming the line and field, and leaves no output.

Regression tests: `tests/test_final_fixes.py`.

## Fourth review fix (7 December 2026)

1. **Replay value types.** `task_id`, `arm`, `regime` and each segment's source and line range must be strings before they are looked up, and every manifest field, record and task value the replay reads is checked for its JSON type. A list, object, number or null in any of these exits 2 with a diagnostic naming the line or manifest section, with no traceback and no output.

Regression tests: `tests/test_replay_types.py` (58 cases).

## Fifth review fix (7 December 2026)

1. **Empty and boolean sufficient sets.** The replay accepted `sufficient_sets: false` (read as no sets) and `sufficient_sets: [[]]`. An empty set is a subset of anything, so it marked an answer sufficient even when nothing was retrieved. Omitted or `null` still means no sets; `false`, any other non-list, an empty inner set or a non-list inner set now exits 2 before any output. Labels apply the same rule: `evidence_sets` must be a list or null with no empty set, and a record can't have an empty disclosure set.

Regression tests: `tests/test_sufficient_sets.py` (16 cases; 11 fail on 9419a28).

Docs: the quick start installs from a clone (the package isn't on PyPI yet), the README describes the current Scout matching rule, and the example workflow is marked as untested.

## Labels sections (issue #3, 7 December 2026)

Found while reviewing PR #2 and fixed after Milestone 1 closed. A labels file whose `evidence` or `roles` was a list, string, number or boolean, or whose role entry wasn't an object, raised a traceback and exited 1, the same code `compare` uses for a block. Each case now exits 2 with a `labels_invalid` message naming the section. Omitted or `null` still means none, and a `null` role entry is a role that forbids nothing.

Regression tests: `tests/test_labels_sections.py` (19 cases; 15 fail on da7a3a0).

## One-command demo (7 December 2026)

`leakdiff demo` builds a small made-up example and runs the check on it: a support assistant answers three questions from three documents, and a change from the top 2 to the top 3 search results sends an employee HR record to the support role, so the comparison blocks. It writes the labels, both runs and the report to `leakdiff-demo/` (or `--out`), prints no record values or file names, and exits 0 when the demo itself ran. The README now opens with it.

Tests: `tests/test_demo.py` (3 cases).

## Windows output (issue #7, 7 December 2026)

Found by running the test suite and the demo on a Windows laptop. Python gives a pipe or redirect the cp1252 encoding on Windows, which has no `→`, so printing a report whose settings changed raised `UnicodeEncodeError` and exited 1, the same code `compare` uses for a block. The settings line now uses `->`, and the CLI replaces any character the console can't encode instead of crashing. The test suite also failed to load on Windows because `tests/test_stagec_and_scale.py` imported `resource`. The import is now optional: without it the scale test still checks time and skips the memory limit. Peak memory is now read in bytes on macOS and kilobytes on Linux.

Regression tests: `tests/test_windows_output.py` (5 cases; all 5 fail on 926db69).

## Release check test on Windows (issue #9, 7 December 2026)

Found by running the full suite on a Windows laptop with Hermes Scout on the PATH, after issue #7 was fixed. `tests/test_release_check.py` started the release check with a hand-built environment that only worked on Linux and macOS: PATH was joined with `:`, and `SYSTEMROOT` and `USERPROFILE` were missing, so `hermes-scout` couldn't be found and the check exited 2. The test now builds its environment with `os.pathsep`, keeps `SYSTEMROOT` on Windows, points the home and cache folders into its temporary folder, and shows the release check's error output when an exit code is wrong. The release check script itself is unchanged.

Tests: `tests/test_release_check.py` (2 cases, one new).

## Loose text matches (issue #11, 7 December 2026)

A text match folded case and collapsed whitespace, and nothing more, so the same phone number or account written with different spacing or punctuation was missed. In a test on made-up data, values written another way were the only text-match misses, and about half of them differed only in spacing or punctuation. A text match can now add `"loose": true`: the value and each item are then case-folded and compared with every character that is not a letter or digit removed. Matches without the key behave exactly as before, and span matches are unchanged. `loose` on a span match, a `loose` that is not `true` or `false`, or a loose value with no letter or digit exits 2 with `labels_invalid`. It does not catch rewritten or reordered values.

Tests: `tests/test_loose_text_match.py` (16 cases).

## Tests in CI (issue #13, 7 December 2026)

The suite had only been run by hand, on Linux and on one Windows laptop, and never on macOS. `.github/workflows/tests.yml` now runs on every push to `main` and every pull request, on Linux, Windows and macOS with Python 3.10 and 3.14. Each job installs LeakDiff from the checkout, runs `ruff check` and the full suite, builds the wheel and the source package, and installs each one into a fresh virtual environment to run `leakdiff demo` and check that it blocks. On macOS, Python 3.10 runs on an Intel runner (`macos-15-intel`) and Python 3.14 on Apple silicon (`macos-latest`): the Apple silicon queue cancelled the 3.10 job twice for lack of capacity. pytest, ruff and build are pinned. The Scout end-to-end test and the Stage C replay test are skipped in CI, as Hermes Scout and the private harness aren't installed there.

## Release check example in CI (issue #15, 7 December 2026)

The README called `examples/github-actions/` untested. Its workflow installed `leakdiff` from PyPI, where it isn't published, and CI skipped `tests/test_release_check.py`, which runs `release_check.py` end to end on the Scout demo, because Hermes Scout wasn't installed. The Tests workflow now installs `hermes-scout==0.6.0` on the Python 3.14 jobs (Scout needs Python 3.11 or newer) and fails before the tests there if it is missing, so the end-to-end test runs on Linux, Windows and macOS. The example now installs LeakDiff from GitHub at a fixed commit (7f437f4), with a comment to switch to a PyPI version once one exists. The example workflow file itself, with Ollama and a real embedding model, still hasn't run on GitHub in this repository, and the README says so.

The first CI run with Scout installed failed on Windows with Python 3.14: `tests/test_release_check.py` put only the interpreter's own folder on PATH, but a plain Windows install keeps `hermes-scout` in the `Scripts` folder beside it (a virtual environment keeps both in one folder, which is why it passed on a laptop). The test now also adds `sysconfig.get_path("scripts")`. The release check script itself is unchanged. The Scout jobs are picked by Python version rather than by a matrix key, after the run with the key failed to start on GitHub.

## Security and contributing files (9 December 2026)

Added before the repository can go public. `SECURITY.md` asks for security problems through GitHub's private vulnerability reporting, never a public issue, with made-up data only, and lists what counts: anything that puts record values, retrieved text, questions or source paths into a run, report, log or error, a `compare` that passes when it should block or be incomplete, and anything that gets a secret, URL or free text past the allowlists. `CONTRIBUTING.md` sets the rules for changes: an issue first, made-up data only, one focused change per pull request, a regression test for every fix, the privacy promise, a dev-notes entry, and the checks CI runs. The README links both.

## Version 0.1.0, changelog and design decisions (issue #19, 9 December 2026)

The version is now 0.1.0 and set in one place, `leakdiff.__version__`, which `pyproject.toml` reads. `leakdiff --version` prints it, and `tests/test_version.py` checks the CLI output and that installed package metadata agrees. `CHANGELOG.md` records what 0.1.0 does, what was fixed during development, and its known limits. `docs/DECISIONS.md` records eleven design choices, each with why it was made and what it costs. The README links both. LeakDiff is still not on PyPI; publishing is a separate decision.
