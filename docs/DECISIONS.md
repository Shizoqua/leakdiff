# Design decisions

The main choices behind LeakDiff, why each was made, and what it costs. They hold for the current release. A change to any of them is recorded here and in the [changelog](../CHANGELOG.md), and changes that alter a result or a printed line are listed at the end of this page.

## 1. Compare two runs, not score one

**Decision.** LeakDiff compares a baseline run with a candidate run of the same queries, and judges the change, not the system.

**Why.** A team decides about a pull request: does this change make things worse? A difference is something a reviewer can act on, while an absolute score needs a threshold nobody can defend.

**Cost.** Exposure that is already in the baseline doesn't block. It is listed every time as `existing_forbidden` (severity `known`) so it can't be hidden, but fixing it is a separate decision.

## 2. Matching runs locally; runs and reports hold identifiers only

**Decision.** Content is matched against the labels on the team's own machine or CI runner. Run files keep record, field and evidence IDs, offsets, counts and content hashes. Reports, logs and error messages never contain record values, retrieved text, questions or source paths.

**Why.** A tool that checks for leaks must not become one. Reports are read by reviewers and kept as CI artefacts, so they hold as little as the check needs.

**Cost.** Reports name records by code (`R02`), not by value, so a reader needs the labels to see what a code means. A content hash is an identity check, not a detector, and a hash of a short or common text can be guessed. Record codes can themselves give something away if a team names them after people. So use codes that say nothing, and review a run file or a report before sharing it. [Privacy](privacy.md) lists what each file holds.

## 3. Block only on a complete disclosure set

**Decision.** A record counts as exposed in a stage when every field of at least one of its disclosure sets reaches that stage. Fields spread across items of the same stage count together, because they reach the model together.

**Why.** One field alone, such as a first name, usually doesn't disclose anyone. Requiring a complete set keeps false alarms down, which matters for a check that fails builds.

**Cost.** Partial exposure doesn't block, so disclosure sets must be chosen with care.

## 4. Losing evidence blocks too

**Decision.** If the baseline held a complete evidence set for an answerable task and the candidate doesn't, the change blocks (`lost_evidence`).

**Why.** Otherwise the easiest way to pass would be to retrieve nothing. A release check has to protect usefulness as well as privacy.

**Cost.** Labels must say what evidence each answerable task needs.

## 5. Doubt is incomplete, never pass

**Decision.** Three exit codes: 0 pass, 1 block, 2 incomplete. Missing or errored queries, a stage observed in one run only, mismatched labels, text that can't be tied to the corpus, and settings or identifiers outside the allowed forms all give 2.

**Why.** A check that couldn't see should never say "pass". A missing query is never counted as zero exposure. Incomplete outranks block: a comparison with a missing query and a new exposure exits 2, and the report still lists the exposure. A result nobody can rely on is reported as that first.

**Cost.** Inputs have to be complete and well formed before a comparison counts.

## 6. Observed-empty, unobserved and missing are kept apart

**Decision.** A stage can be observed and empty, not observed at all, or missing because the query errored. Results are reported only for stages observed in both runs.

**Why.** "Nothing was sent" and "we didn't look" are different facts, and mixing them hides leaks.

**Cost.** With a retriever alone, only the retrieved stage is observed. The model-input stage needs the application to record it, for example with `leakdiff.boundary`.

## 7. Settings and identifiers come from allowlists

**Decision.** Run settings come from a fixed list of keys, each with a type or a set of allowed values. Identifiers are short plain codes, and sources appear only as opaque IDs derived from their paths and the labels digest.

**Why.** Free-form fields are how secrets, URLs and personal names end up in artefacts. Anything outside the lists is refused with exit 2.

**Cost.** A new setting needs a code change. The opaque IDs hide names from a casual reader but aren't secrets. The key used to make them is the labels digest, which is printed in every run and report, so anyone with a run or report can test a guessed file name. Model and index fingerprints are plain hashes, so a short or common value can be guessed in the same way.

## 8. Span matches preferred; text matches allowed

**Decision.** A label can point at a span (source, start, end) or give a literal text. Span coverage counts every non-whitespace character, after merging the returned intervals. Text matches fold case and collapse whitespace; `"loose": true` also ignores punctuation.

**Why.** Span labels keep values out of the labels file, so it can live in the repository. Text labels are quicker to write and work where a retriever returns text without exact offsets, though a value split across two items isn't matched. Loose matching is opt-in so existing labels keep their results, and short loose values can match inside longer ones.

**Cost.** A file with text labels contains the values and must stay private. A text label is matched against the text of each recorded item, so the recorder must be given that text; an item recorded without it matches nothing. Neither kind catches a value that is rewritten or reordered.

## 9. One frozen labels file per comparison

**Decision.** Both runs record the labels digest, and it must match the labels used for the comparison.

**Why.** Changing the labels changes the answer. Freezing them makes a result reproducible and stops a comparison from quietly moving the goalposts.

**Cost.** Updating labels means recording both runs again.

## 10. No dependencies, no network, no key

**Decision.** The core uses the Python standard library only, makes no network calls and needs no API key or account.

**Why.** It runs where the private data already is, installs without building anything, and has no account or key to manage.

**Cost.** Retrievers are reached through run files and adapters rather than built-in integrations.

## 11. Development data is not a test set

**Decision.** LeakDiff was built and checked against a private development study. Results on that material are not published as an evaluation, and no accuracy figure appears in the README, the website or the docs.

**Why.** Results on data used to build a tool overstate how well it works. A reader can't check a figure without the data, the runner and the results behind it.

**Cost.** There are no published accuracy figures. They return only when the data, the runner and the results needed to reproduce them are public.

## 12. The headline says what was observed

**Decision.** When a stage was not observed in either run, the headline of a pass or a block says so, for example `PASS (retrieved only; model input unobserved): no blocking finding`.

**Why.** A pass means no new exposure in the stages that were observed. A reader who sees only the first line should not take it for more.

**Cost.** The first line is longer, and a script that matched the old line exactly must match the result word and the exit code instead.

## 13. A report that can't be written is incomplete

**Decision.** If `--json` or `--markdown` can't be written, or `leakdiff demo --out` points at a file, the command prints a short message and exits 2.

**Why.** Before 0.2.0 this was a traceback with exit code 1, which CI reads as a block. A check that couldn't finish its work is incomplete.

**Cost.** None known.

## 14. The demo computes its search and claims only what it measures

**Decision.** `leakdiff demo` ranks twelve made-up documents by the words they share with each question, with ties broken by path. It calls no model and grades no answers. The lines it prints after each comparison are read back from the report file. It shows four candidate changes: one that passes, one that newly exposes a forbidden record, one that loses evidence, and one that is incomplete.

**Why.** A demo with a hand-written ranking can't fail to show the leak, and a line typed in beside a report can drift from it. The demo should show the tool's real results, including a pass.

**Cost.** The model input in the demo is simulated: it is the text the example would send, built by the example itself. One question has no answer in the corpus on purpose.

## 15. Public examples come from fixtures

**Decision.** Every snippet in the README, the website and the docs is taken from a file in the repository. The demo, the README excerpt, the homepage excerpt and the terminal recording share `examples/quickstart/`. The tutorial has its own example in `examples/first-labels/`. Tests rebuild each generated file and fail if it differs, parse the JSON in the docs with the real parser, and run the advertised commands.

**Why.** Examples that are typed by hand drift. Two of the format examples in 0.1.1 were refused by the tool's own parser.

**Cost.** A change to the demo means regenerating several files. [CONTRIBUTING.md](../CONTRIBUTING.md) lists the commands.

## 16. The website loads nothing from other sites

**Decision.** The website is static files in `site/`. Fonts, images and scripts are served from the site itself, and the fonts ship with their licences. There is no analytics and no cookie.

**Why.** A privacy tool's page should not report its readers to anyone, and it should work offline and without JavaScript.

**Cost.** The fonts add to the repository's size. The tools that draw the banner need `fonttools`, `brotli` and `uharfbuzz`. These are build tools for the maintainer only and are never installed with the package.

## 17. Actions are pinned and updated by hand

**Decision.** Every action in every workflow, and in the example workflows, is pinned to the commit of an official release tag, with the release in a comment. A test fails on an unpinned action. There are no automatic update pull requests.

**Why.** A tag can be moved; a commit can't. Every commit in this repository is made by the maintainer, so updates are made by hand: look up the newest release tag, pin its commit, run the tests, open a pull request.

**Cost.** Updates wait for the maintainer.

## 18. Text with no source is matched by its passages, and says so

**Decision.** A run may hold text with no source, such as the request an agent sent to its model. Text labels are looked for in it as usual. A position label is looked for by its passage, read from the corpus, after lower-casing and collapsing whitespace. Text cut short by its host, or text in which some position labels could not be looked for because their sources were missing from the corpus, makes the comparison of that question incomplete (`partial_content`). A stage that held such text is named in the report under `stages_matched_by_text` and in the headline.

**Why.** Agents and hosted tools often show what went to the model only as text. Without this, every such run was incomplete, so LeakDiff could not be used where the model input matters most. Doubt still never passes: cut or unchecked text is incomplete.

**Cost.** Matching by passage misses a value that the prompt rewrote, escaped, split or reordered. A value is found only as it appears in the corpus. The headline says when a stage was matched by text so that a reader does not take it for a match by position. Runs with no text-only items are compared exactly as before: the regression set in `tests/regression_0_2_0/` checks 354 comparisons against 0.2.0.

## 19. Negative unnecessary margins are refused

**Decision.** The `compare` command refuses a negative `--unnecessary-margin` with a clear message and exit 2, before reading the runs. `compare_files` refuses a negative `unnecessary_margin` with the same `argument_invalid` error, the `InputError` that matches exit 2.

**Why.** A margin is an allowed rise in unnecessary records. A negative margin used to produce review findings even on identical runs, which could give BLOCK, exit 1, with `--fail-on-review`. This is invalid input, not a regression.

**Cost.** Scripts that supplied a negative margin now receive exit 2, or an `InputError` from Python, instead of a comparison report. Zero and positive margins retain their previous behaviour. Non-integer arguments are still refused by the argument parser.

## 20. A trace message part that is not text is incomplete

**Decision.** When `import-trace` or `read_trace` finds a part of a model message that is not text, such as an image or audio, it records the question as an error, `trace_content_not_text`. The comparison is then incomplete. Before this, such parts were skipped and only the text parts were read.

**Why.** A record can be sent to the model inside an image. Reading only the text beside it could show a clean model input that was not clean. Content that can't be checked is never shown as a clean pass. The Haystack component already works this way.

**Cost.** An application that sends images to its model gets INCOMPLETE for those questions, never PASS. The trace importer is new in 0.4.0, so no released result changes.

## 21. Trace tool call arguments are model input

**Decision.** `import-trace` and `read_trace` read the arguments of earlier tool calls in the messages sent to the model, `llm.input_messages.N.message.tool_calls.M.tool_call.function.arguments`, as model input. Hidden arguments (`__REDACTED__`) make the question incomplete, `trace_text_hidden`.

**Why.** When an agent calls a tool, the arguments it wrote go back to the model in the next call. A record can be in them. The Haystack component already reads them.

**Cost.** A question whose tool call arguments hold a record now gives BLOCK where it gave PASS before. The trace importer is new in 0.4.0, so no released result changes.

## 22. A Hermes recording with no retrieval result is incomplete

**Decision.** When `retrieval_tools` names one or more tools and no result of those tools is seen in a whole recording, the Hermes plugin saves every question as an error, `retrieval_tool_not_seen`. A comparison with the run is then INCOMPLETE. `/leakdiff stop` says why. Before this, it saved every question as retrieving nothing and only added a note.

**Why.** In a real Hermes run, a misnamed tool, or one the agent never called, gave empty retrieval for every question. A comparison could then PASS with nothing retrieved. Retrieval that was not seen is not observed, and is never shown as an observed clean stage.

**Cost.** A run where the agent truly searched for nothing gives INCOMPLETE, not PASS. Leave `retrieval_tools` empty to record the model input only. One question with no retrieval result in a recording that saw others still counts as retrieving nothing. The plugin is now version 0.2.0. `leakdiff compare` is unchanged.

## 23. A LangChain question with no retriever or no model call seen is incomplete

**Decision.** In `examples/langchain`, the callback handler records a question as an error when it saw no retriever for it, `langchain_no_retriever`, or no chat model or LLM call, `langchain_no_model_call`. A comparison with the run is then INCOMPLETE. Before this, the question was recorded with nothing retrieved, or nothing sent to the model.

**Why.** The handler only sees what goes through LangChain. A LangGraph node that searches a vector store directly gave an empty retrieved stage for every question, and the report listed that stage as compared. A stage that was not seen is not observed, and is never shown as an observed clean stage. The trace importer (decision 20) and the Hermes plugin (decision 22) already work this way.

**Cost.** An application that searches outside LangChain gets INCOMPLETE until it records retrieval itself or wraps the search in a LangChain retriever. A question that truly needs no search, such as one a router answers directly, is INCOMPLETE too. The example's own chain is unchanged: it writes the same run files as before. `leakdiff compare` is unchanged.

## 24. A scheduled Hermes run is compared only with another scheduled run

**Decision.** The Hermes plugin's `/leakdiff run` asks each question as a one-time cron job and writes a note beside the run saying so. `/leakdiff compare` and `leakdiff_compare` refuse a pair where one run was typed and the other scheduled. A turn of a scheduled run is matched to its question by the cron job Hermes says is running (`ctx.current_cron_execution()`), not by the text of the message. The new `require_stages` setting turns a PASS or a BLOCK into INCOMPLETE when a required stage was not compared in both runs, as the GitHub Action's `require-stages` input does. It is empty by default.

**Why.** Hermes Agent 1.1.1 puts a long preamble and the time of the run before a job's prompt, and gives scheduled runs their own system prompt. A scheduled run's model input is therefore not the same as a typed run's, so a difference between them could come from how they were recorded rather than from the change. The preamble also means the message never equals the question, so matching by text would record nothing. In the real Hermes check, matching by the job's identity recorded every question and nothing else.

**Cost.** A team that recorded its baseline by typing must record it again with `/leakdiff run` before comparing a scheduled candidate. `/leakdiff run` needs Hermes Agent 1.1.0 or newer and a running gateway, because only Hermes's gateway runs cron jobs. A run saved before 0.3.0 has no note and counts as typed. With `require_stages` empty, every result is the same as with plugin 0.2.0. `leakdiff compare` is unchanged.

## 25. A Hermes question counts only once its turn has finished

**Decision.** The Hermes plugin marks a question finished when Hermes calls `post_llm_call` for its turn, which Hermes does once a turn ends with a reply and was not interrupted. When a recording stops, a question whose turn started but did not finish is saved as an error, `turn_not_finished`, in typed and scheduled runs alike. Scheduled jobs are bound to a recording by the job ID that scheduling returned, not by their name: they are created paused, bound, then started. A job that cannot be removed is reported by ID and kept for the next try.

**Why.** A Hermes maintainer reviewing plugin 0.3.0 for the catalogue found that a question counted as seen at its first request. Following the README, a user could stop before the retrieval results or the reply arrived, and the partial text would be scored. Matching jobs by name also let an unrelated job with the same name be recorded. In Hermes Agent 1.1.1, `post_llm_call` fired for every typed and scheduled turn, and a same-name job that was not the recording's own was not recorded.

**Cost.** A user who stops a typed recording before the last answer arrives now gets INCOMPLETE for that question, where 0.2.0 and 0.3.0 scored what had been seen. If a Hermes build did not call `post_llm_call`, every question would be INCOMPLETE, never PASS. The plugin now declares a third hook. `leakdiff compare` is unchanged.

## Changes to results and printed lines

| Release | Change | Decision |
|---|---|---|
| 0.2.0 | The headline of a pass or a block names a stage that was unobserved in both runs. The result and the exit code are unchanged. | 12 |
| 0.2.0 | A report path that can't be written exits 2 with a message. It was a traceback with exit code 1. | 13 |
| 0.2.0 | `leakdiff demo` shows four scenarios with a computed ranking. `leakdiff compare` is unchanged for every valid input. | 14 |
| 0.3.0 | Run files may hold text-only items, which 0.2.0 refuses as invalid. Every run that 0.2.0 accepts gives the same result, report and printed lines. | 18 |
| 0.4.0 | The CLI refuses negative unnecessary margins with exit 2 instead of comparing the runs, and `compare_files` raises `InputError`. Non-negative margins are unchanged. | 19 |
| 0.4.0 | `import-trace` records a question whose model input has a part that is not text as an error, `trace_content_not_text`. The trace importer is new in 0.4.0, so no released result changes. | 20 |
| 0.4.0 | `import-trace` reads tool call arguments as model input. The trace importer is new in 0.4.0, so no released result changes. | 21 |
| Hermes plugin 0.2.0 | A recording that names retrieval tools but sees no result from them saves every question as an error, so a comparison with it is INCOMPLETE. With plugin 0.1.1, such a run counted every question as retrieving nothing and could PASS. `leakdiff compare` is unchanged. | 22 |
| Unreleased | `examples/langchain` records a question with no retriever or no model call seen as an error, so a comparison with it is INCOMPLETE. The example's own chain writes the same run files as before. `leakdiff compare` is unchanged. | 23 |
| Hermes plugin 0.3.1 | A question whose turn started but did not finish when the recording stopped is an error, so a comparison with the run is INCOMPLETE; 0.2.0 and 0.3.0 scored its partial text. `leakdiff compare` is unchanged. | 25 |
| Hermes plugin 0.3.0 | `/leakdiff compare` refuses a pair of a typed run and a scheduled run. With `require_stages` set, a PASS or a BLOCK without a required stage is INCOMPLETE; empty, the default, changes nothing. `leakdiff compare` is unchanged. | 24 |
