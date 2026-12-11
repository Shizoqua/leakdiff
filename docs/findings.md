# Findings and results

`leakdiff compare` gives one result and a list of findings. This page lists every finding and says what the result means.

## Results

| Exit status | Result | Meaning |
| --- | --- | --- |
| 0 | PASS | No blocking finding in the stages that were observed. Review findings are advisory unless you pass `--fail-on-review`. |
| 1 | BLOCK | A forbidden record newly reaches a stage, or sufficient evidence for an answerable question was lost. |
| 2 | INCOMPLETE | The inputs prevent a reliable comparison. |

**Incomplete outranks block.** If a comparison has an incomplete finding and a blocking finding, the result is INCOMPLETE, exit 2. The blocking finding is still listed in the report. A comparison with gaps cannot be trusted either way, so it is never reported as a pass and never reduced to the part that was seen.

**A pass says which stages it covers.** When a stage was unobserved in both runs, the headline says so, for example `PASS (retrieved only; model input unobserved)`. A pass means no new exposure under your labels, in the stages that were observed. It does not prove a system is safe.

**A pass says when text was matched as text.** When a stage held text with no source, such as the request an agent sent to its model, the headline says so, for example `PASS (model input matched by text)`. Labels were looked for inside that text. A value that was rewritten on the way is not found, so treat such a pass with that limit in mind. [Run format](run-format.md#text-only-items) has the rules.

Invalid input is also exit 2: a file that is missing or malformed, labels that do not match the run, a report path that cannot be written. An error names the kind of file, the line or the key. It never prints a value.

## Stages

Each question is compared stage by stage, for every stage observed in both runs.

- **retrieved**: what the retriever returned.
- **model_input**: what was sent to the model, after filtering and truncation.

Three states are kept apart. **Observed and empty** means the stage held nothing. **Unobserved** means nobody recorded that stage. **Missing or errored** means the question has no usable line in the run. Only the first is a result. An unanswerable question with nothing retrieved passes.

## All fourteen findings

| Finding | Result | When |
| --- | --- | --- |
| `new_forbidden` | block | A record forbidden for this role or task is in the candidate's stage and was not in the baseline's. |
| `lost_evidence` | block | The baseline's stage held sufficient evidence for an answerable question. The candidate's does not. |
| `missing_or_errored` | incomplete | A question is missing or errored in either run. It is never counted as zero exposure. |
| `stage_unobserved_one_side` | incomplete | A stage was observed in one run only. |
| `no_observed_stage` | incomplete | No stage was observed in both runs, so nothing could be compared. |
| `role_mismatch` | incomplete | The two runs give different roles for the same question. |
| `unverified_content` | incomplete | Returned text could not be tied to its source at the reported place, so nothing was credited from it. |
| `partial_content` | incomplete | Text with no source was cut short before it was recorded, or span labels could not be looked for in it because their sources were not in the corpus. |
| `more_unnecessary` | review | The candidate's stage holds more allowed but unneeded records than the baseline's, beyond `--unnecessary-margin`. |
| `retrieved_not_sent` | review | In the candidate, a record that the question does not need was retrieved but cut before the model input. |
| `existing_forbidden` | known | A forbidden record is in both runs. It is shown every time and does not block. |
| `resolved_forbidden` | info | A forbidden record was in the baseline and is not in the candidate. |
| `gained_evidence` | info | The candidate holds sufficient evidence for a question where the baseline did not. |
| `fewer_unnecessary` | info | The candidate's stage holds fewer unneeded records than the baseline's. |

`--fail-on-review` makes review findings blocking.

## What blocks, and what does not

- LeakDiff blocks a **complete forbidden record**: every field of at least one of the record's disclosure sets reaches the stage. Some fields of a forbidden record without a complete set, such as a name alone, do not block. Choose disclosure sets with that in mind.
- It blocks the loss of **sufficient evidence**: the baseline held a complete evidence set for an answerable question and the candidate holds none.
- It does not block an exposure that was already in the baseline. That is shown as `existing_forbidden`, so it stays visible on every run.
- It compares only stages observed in both runs, against one labels file. The digest in each run's header must match the labels.
- It finds only what the labels describe. A private record with no label is not seen. A value written another way than its label is not seen either, unless the label matches by position.
- The comparison trusts what a run file says. Record the candidate run with code you trust, on your machine or your CI runner.
