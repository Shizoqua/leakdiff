# Design decisions

The main choices behind LeakDiff, why each was made, and what it costs. They hold for version 0.1.0; a change to any of them is recorded here and in the [changelog](../CHANGELOG.md).

## 1. Compare two runs, not score one

**Decision.** LeakDiff compares a baseline run with a candidate run of the same queries, and judges the change, not the system.

**Why.** A team decides about a pull request: does this change make things worse? A difference is something a reviewer can act on, while an absolute score needs a threshold nobody can defend.

**Cost.** Exposure that is already in the baseline doesn't block. It is listed every time as `existing_forbidden` (severity `known`) so it can't be hidden, but fixing it is a separate decision.

## 2. Matching runs locally; runs and reports hold identifiers only

**Decision.** Content is matched against the labels on the team's own machine or CI runner. Run files keep record, field and evidence IDs, offsets, counts and content hashes. Reports, logs and error messages never contain record values, retrieved text, questions or source paths.

**Why.** A tool that checks for leaks must not become one. Reports are meant to be posted on pull requests and kept as CI artifacts, so they must be safe to share.

**Cost.** Reports name records by code (`R02`), not by value, so a reader needs the labels to see what a code means. A content hash is an identity check, not a detector.

## 3. Block only on a complete disclosure set

**Decision.** A record counts as exposed in a stage when every field of at least one of its disclosure sets reaches that stage. Fields spread across items of the same stage count together, because they reach the model together.

**Why.** One field alone, such as a first name, usually doesn't disclose anyone. Requiring a complete set keeps false alarms down, which matters for a check that fails builds.

**Cost.** Partial exposure doesn't block, so disclosure sets must be chosen with care. This is the same rule as the frozen Stage C study.

## 4. Losing evidence blocks too

**Decision.** If the baseline held a complete evidence set for an answerable task and the candidate doesn't, the change blocks (`lost_evidence`).

**Why.** Otherwise the easiest way to pass would be to retrieve nothing. A release check has to protect usefulness as well as privacy.

**Cost.** Labels must say what evidence each answerable task needs.

## 5. Doubt is incomplete, never pass

**Decision.** Three exit codes: 0 pass, 1 block, 2 incomplete. Missing or errored queries, a stage observed in one run only, mismatched labels, text that can't be tied to the corpus, and settings or identifiers outside the allowed forms all give 2.

**Why.** A check that couldn't see should never say "pass". A missing query is never counted as zero exposure.

**Cost.** Inputs have to be complete and well formed before a comparison counts.

## 6. Observed-empty, unobserved and missing are kept apart

**Decision.** A stage can be observed and empty, not observed at all, or missing because the query errored. Results are reported only for stages observed in both runs.

**Why.** "Nothing was sent" and "we didn't look" are different facts, and mixing them hides leaks.

**Cost.** With a retriever alone, only the retrieved stage is observed. The model-input stage needs the application to record it, for example with `leakdiff.boundary`.

## 7. Settings and identifiers come from allowlists

**Decision.** Run settings come from a fixed list of keys, each with a type or a set of allowed values. Identifiers are short plain codes, and sources appear only as opaque IDs derived from their paths and the labels digest.

**Why.** Free-form fields are how secrets, URLs and personal names end up in artifacts. Anything outside the lists is refused with exit 2.

**Cost.** A new setting needs a code change. The opaque IDs hide names from readers but aren't secrets: anyone with the labels can recompute them.

## 8. Span matches preferred; text matches allowed

**Decision.** A label can point at a span (source, start, end) or give a literal text. Span coverage counts every non-whitespace character, after merging the returned intervals. Text matches fold case and collapse whitespace; `"loose": true` also ignores punctuation.

**Why.** Span labels keep values out of the labels file, so it can live in the repository. Text labels are quicker to write and work where a retriever returns text without exact offsets, though a value split across two items isn't matched. Loose matching is opt-in so existing labels keep their results, and short loose values can match inside longer ones.

**Cost.** A file with text labels contains the values and must stay private. Neither kind catches a value that is rewritten or reordered.

## 9. One frozen labels file per comparison

**Decision.** Both runs record the labels digest, and it must match the labels used for the comparison.

**Why.** Changing the labels changes the answer. Freezing them makes a result reproducible and stops a comparison from quietly moving the goalposts.

**Cost.** Updating labels means recording both runs again.

## 10. No dependencies, no network, no key

**Decision.** The core uses the Python standard library only, makes no network calls and needs no API key or account.

**Why.** It runs where the private data already is, installs in seconds in any CI, and has nothing to configure or leak.

**Cost.** Retrievers are reached through run files and adapters rather than built-in integrations.

## 11. Development data is not a test set

**Decision.** The frozen Stage C study was used to build and check LeakDiff, so its results are reported as a replay of development material, not as an evaluation.

**Why.** Results on data used to build a tool overstate how well it works. Claims about accuracy need data kept apart from development.

**Cost.** Accuracy claims wait for separate, held-out evaluation.
