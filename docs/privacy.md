# Privacy of runs and reports

This page says what run files and reports hold, what they do not hold, and what to check before you share one.

## In short

- The comparison runs locally and makes no network calls.
- Normal reports hold IDs and counts, not text or values.
- Use non-sensitive IDs, such as `R07`, never a name.
- Keep labels that match by text private. Keep raw captures private.
- Review a run file or a report before you share it.

## What each file holds

| File | Holds | Does not hold |
| --- | --- | --- |
| Run file | IDs of queries, fields, records and evidence. Opaque source and item IDs. Positions, character counts and, for some items, a hash of the item's text. Settings from the allowed list. | Record values, retrieved text, questions, file names. |
| Report | The same IDs, field kinds, counts and settings. | Record values, retrieved text, questions, file names. |
| Labels with position matches | Source paths and positions. | Values. |
| Labels with `text` matches | **The values themselves.** | |
| Raw captures, such as a retriever's own output or a `leakdiff.capture/1` file | **Questions, retrieved text and what was sent to the model.** | |

The last two stay on your machine or your CI runner. Do not commit them to a public repository and do not upload them as artefacts.

## What to check before sharing a run file or report

1. **IDs.** They appear exactly as you wrote them. If an ID is a person's name or an account number, it is in the file.
2. **Source IDs are not secret.** A source ID is derived from the file path and the labels digest, and the digest is printed in every run and report. Anyone with a run or a report can test a guessed file name and learn whether that file was retrieved. They hide names from a reader. They do not hide them from someone who guesses.
3. **Hashes can be guessed too.** A content hash or a model or index fingerprint is the hash of a text or a name. A short or common value can be found by trying likely ones.
4. **Counts tell a story.** A report says which record reached which role on which question. That is its purpose, and it is also information about your data.

## In CI

The comparison trusts what the run files say. Whoever writes the candidate run could leave an exposure out. So make both runs with code you trust, on your own runner, and take the baseline, the labels and the questions from the base branch, never from the pull request. Do not upload a report or post it on a pull request until someone has looked at what it holds.

## Settings

A run's header may carry settings, so a report can say what changed. Only these keys are accepted, each with its own kind of value. Any other key, such as an API key, a URL or a free-text note, is refused with exit status 2, and so is a value of the wrong kind.

| Setting | Kind of value |
| --- | --- |
| `retriever` | One of `hermes-scout`, `scout_keyword`, `scout_semantic`, `scout_hybrid`, `grep`, `random`, `nothing`, `bm25`, `dense`, `hybrid`, `fixture`, `other` |
| `ranking` | `hybrid`, `semantic` or `keyword` |
| `regime` | `k` or `budget` |
| `chunk_chars`, `top_k`, `budget_chars`, `context_budget_chars`, `setting` | Whole numbers in a fixed range. `chunk_chars` may be empty |
| `role_filter`, `rerank` | `true` or `false` |
| `embedding_model`, `index` | Names, stored only as fingerprints: `fp-` and 16 hex digits |
| `source` | Reserved for a development tool. Not for general use |

The list limits what a run file can carry by accident. It is not a guarantee that a run file holds nothing private.

## Identifiers

Query, record, field, evidence, role and run IDs are short plain codes. Sources and items appear only as opaque IDs: `s-` and 16 hex digits. Run `leakdiff source-id PATH --labels labels.json` on your own machine to see the ID for a file. [Run format](run-format.md#source-ids) says how the ID is computed.

## Errors

An error names the kind of file, the line or the key. It does not print a value, a file name or a path.
