# Changelog

All notable changes to LeakDiff are listed here. Versions follow [Semantic Versioning](https://semver.org/); while the version starts with 0, a minor release may change formats or results.

## Unreleased

- The Hermes Agent plugin is version 0.3.2, after the Hermes catalogue review of 0.3.1. When `/leakdiff stop` cannot write the run file, it now keeps the recording and its scheduled jobs and says so, so the stop can be run again or the jobs removed with `/leakdiff clear`. Before, the recording was dropped and the job IDs were lost. A scheduled run writes its note before its run file. The plugin README now says which turns the hooks read in a scheduled run.
- The Hermes Agent plugin is version 0.3.1, after review in the Hermes plugin catalogue. A question counts only once its turn has finished: Hermes calls `post_llm_call` when a turn ends with a reply and was not interrupted. A question whose turn started but did not finish when the recording stopped is saved as an error, `turn_not_finished`, so a comparison with the run is INCOMPLETE; before, its partial text was scored. This applies to typed runs too. `/leakdiff run` now binds each job by the ID that scheduling returned, creating the jobs paused and starting them once bound, so another job with the same name is never recorded. A job that cannot be removed is reported by ID, and its ID is kept so the next `stop`, `clear` or `run` tries again. See decision 25.
- The Hermes Agent plugin is version 0.3.0. On Hermes Agent 1.1.0 or newer, `/leakdiff run <name>` asks the questions for you: it schedules one one-time cron job per question, so each is asked once in a new session, and records the turns of those jobs. A turn is matched to its question by the job Hermes says is running, not by its text. Scheduled runs are compared only with other scheduled runs, because Hermes puts its own instructions before a job's prompt. A new setting, `require_stages`, makes a comparison INCOMPLETE when a required stage was not observed in both runs; it is empty by default, as before. Tested by hand in Hermes Agent 1.1.1 with a stand-in model. See decision 24. `leakdiff compare` is unchanged.
- `examples/langchain/graph.py` runs the same support assistant as a LangGraph agent: the model calls a search tool, and the documents go back to it in a tool message. The same callback handler records it, passed in the config of `invoke`. Dropping the retriever's filter gives BLOCK, and keeping it gives PASS. A test runs it with LangGraph 1.3.3 on the Python 3.14 jobs.
- The LangChain callback handler records a question as an error when no retriever ran for it, `langchain_no_retriever`, or no chat model or LLM, `langchain_no_model_call`, so a comparison with the run is INCOMPLETE. Before, a node that searched outside LangChain gave an empty retrieved stage that counted as compared. The example's own chain writes the same run files as before. See decision 23. `leakdiff compare` is unchanged.
- `examples/lightrag/` works in LightRAG's graph modes, `local`, `global`, `hybrid` and `mix`, as well as `naive`. Pick one with `--mode`. Each entity and relation in the prompt is traced back to the chunks its description was written from, and those chunks count as retrieved and as sent to the model. A source chunk that can't be found makes the question an error, so a comparison with the run is INCOMPLETE. Adding the `hr` folder gives BLOCK in every mode. `leakdiff` itself is unchanged.

## 0.4.1 (12 December 2026)

A release for the docs on PyPI: the README now lists the frameworks LeakDiff has been shown with. Apart from the version number, the package code is the same as 0.4.0, so `leakdiff compare` gives the same result for every input.

- `examples/haystack/` is a Haystack pipeline over the quickstart's made-up documents that records runs with `LeakDiffRecorder`. Retrieving 3 documents instead of 2 gives BLOCK. No model is called. A test runs it on the Python 3.14 jobs.
- `examples/lightrag/` is a LightRAG app over the same documents that records what each question retrieved and sent to the model. Adding the `hr` folder to the index gives BLOCK. A stand-in model, embedding and tokenizer take the place of real ones, so it runs offline. A test runs it with LightRAG 1.5.8 on the Python 3.14 jobs.
- `examples/llamaindex/` is a LlamaIndex query engine over the same documents. An event handler records what each question retrieved and sent to the model, from LlamaIndex's instrumentation events. Dropping a metadata filter that keeps out the HR documents gives BLOCK. A stand-in LLM and embedding take the place of real ones, so it runs offline. A test runs it with LlamaIndex 0.14.26 on the Python 3.14 jobs.
- `examples/langchain/` is a LangChain retrieval chain over the same documents. A callback handler records what each question retrieved and sent to the model, with the arguments of earlier tool calls. Dropping the retriever's filter that keeps out the HR documents gives BLOCK. A test runs it with LangChain 1.9.4 on the Python 3.14 jobs.
- The README has a Works with section, and the website links each framework page.
- The Hermes Agent plugin is version 0.2.0. When `retrieval_tools` is set but no result from those tools is seen in a whole recording, every question is saved as an error, `retrieval_tool_not_seen`, so a comparison with the run is INCOMPLETE. With 0.1.1 such a run counted every question as retrieving nothing and could PASS. See decision 22 in [Decisions](docs/DECISIONS.md). `leakdiff compare` is unchanged.

## 0.4.0 (12 December 2026)

Adds the GitHub Action, the trace importer, the Haystack component and the schemas. `leakdiff compare` gives the same result as 0.3.0 for every valid input. The one change is for invalid input: a negative margin is now refused (decision 19). The regression set of 354 comparisons against 0.2.0 still passes.

- `action.yml` makes this repository a GitHub Action. It compares a baseline run with a candidate run and reports PASS, BLOCK or INCOMPLETE in the job summary. Both stages are required by default, so a stage that was not observed gives INCOMPLETE, never PASS. The full report is in the summary only when `publish-report` is `true`. See [the GitHub Action](docs/github-action.md).
- `action-check.yml` runs the Action from this repository on Linux, Windows and macOS.
- [Run LeakDiff on Windows](docs/windows.md) covers installing LeakDiff, running the demo and checking exit statuses in PowerShell. The commands have not been run in PowerShell in CI. Contributed by Rapheal Yusuf.
- `examples/gitlab-ci/` runs the quickstart check in a GitLab merge request pipeline. It has not run on GitLab yet. Contributed by Rapheal Yusuf.
- A negative `--unnecessary-margin` is refused with exit 2, and a negative `unnecessary_margin` in `compare_files` raises `InputError`. Before, it gave review findings even on identical runs. See decision 19. The command line change was contributed by Rapheal Yusuf.
- `leakdiff import-trace` and `read_trace` turn OpenInference traces in OTLP JSON into a run file. Model input includes the arguments of earlier tool calls (decision 21). The question ID comes from a metadata key, `leakdiff_query_id` by default. A question with no retriever span, no LLM span, hidden text, or a message part that is not text, such as an image, is recorded as an error, so its comparison is incomplete. See decision 20 and [Import OpenInference traces](docs/trace-import.md).
- `leakdiff.haystack` holds a Haystack component, `LeakDiffRecorder`. Install it with `pip install "leakdiff[haystack]"`, on Python 3.11 or newer. It records what each question retrieved and sent to the model, passes both on unchanged, and writes a run file. Content that is not text makes the question incomplete. The tests run real Haystack 3.6.0 pipelines in CI. `pip install leakdiff` still installs no dependencies. See [Haystack component](docs/haystack.md).
- The Hermes Agent plugin, version 0.1.1, works with `leakdiff` 0.3 or 0.4. `/leakdiff stop` now says when no result from the retrieval tools was seen in a whole recording. Its README says to ask the questions in the same order in a new session for each run, and what was checked: the plugin ran once in Hermes Agent 0.23.6 with a stand-in model, and gave BLOCK, PASS and INCOMPLETE where expected.
- `schemas/` holds a JSON Schema for the run, labels, report and capture formats. `conformance/` holds 55 small made-up files, each with what LeakDiff does with it and whether its schema accepts it. Four cases where LeakDiff accepts what the schema refuses are listed in [Schemas and conformance](docs/schemas.md). LeakDiff's own results are unchanged.

## 0.3.0 (11 December 2026)

For the Hermes Agent plugin. Every run that 0.2.0 accepts gives the same result, report and printed lines: a regression set of 354 comparisons checks this against 0.2.0.

- `Recorder` records a run from inside a Python application and writes a run file. Matching happens in memory, so the run file holds no text. `compare_files` returns the same report as `leakdiff compare --json`. [Record from Python](docs/python-api.md) shows both.
- A run can hold text with no source, such as the request an agent sent to its model. Labels are looked for inside it, and the headline says the stage was matched by text. Text cut short, or text that position labels could not be looked for in, is incomplete (`partial_content`, the fourteenth finding). See decision 18.
- `leakdiff import-capture` turns a private `leakdiff.capture/1` file, written by `Recorder.write_capture`, into a run file.
- `leakdiff compare --json -` prints the JSON report instead of the Markdown one.
- The quickstart's `record_run.py` records with the `Recorder`. It writes the same run files as before.
- `hermes_leakdiff/` is a Hermes Agent plugin, kept in this repository and not part of the package. While a recording is on, it reads the requests the agent sends to its model and the results of the retrieval tools you name, then writes a run file with the `Recorder`. `/leakdiff compare` and the `leakdiff_compare` tool compare two runs. See [its README](hermes_leakdiff/README.md).

## 0.2.0 (11 December 2026)

This release makes the demo, the docs and the website say only what the tool does, and adds a quickstart that anyone can run. `leakdiff compare` gives the same result and exit code as 0.1.1 for every valid input.

### The demo

- `leakdiff demo` now shows four candidate changes against one baseline: a safe change (PASS, exit 0), a newly exposed record (BLOCK, exit 1), lost evidence (BLOCK, exit 1) and a run with a query missing (INCOMPLETE, exit 2).
- The demo's search is computed. It ranks twelve made-up documents by the words they share with each question. One question has no answer in the corpus.
- The demo says that the data is made up, that no model is called and that no answers are graded. What it calls the model input is simulated: the text the example would send.
- Every line printed after a comparison is read back from the report file. The demo prints the `leakdiff compare` command for each scenario, and says that `leakdiff demo` itself exits 0 when all four behave as expected.

### Quickstart and CI

- `examples/quickstart/` holds the demo's corpus, labels, questions, settings and run files, and a self-contained `record_run.py`. Two comments mark the places to replace with your own retriever and your own prompt assembly, and the recorder sits where the model call would be.
- A workflow in this repository, `quickstart-check.yml`, runs the comparison on pull requests that touch the quickstart. It takes the baseline, labels, questions and corpus from the base branch, runs with read-only permissions, and always reports a result.
- The Hermes Scout example workflow declines a pull request that changes the corpus or the labels, says "retrieval checked; model input unobserved" in its result, uploads no report unless asked, and pins its actions to a commit.

### Results and messages

- The headline of a pass or a block names a stage that was unobserved in both runs, for example `PASS (retrieved only; model input unobserved): no blocking finding`. The result and the exit code are unchanged.
- A report path that can't be written, and `leakdiff demo --out` pointing at a file, exit 2 with a short message. Before, each was a traceback with exit code 1.
- `leakdiff --help` no longer lists `stagec-replay`, a development command that needs private files. The command still exists.

### Docs and website

- The README is shorter: what LeakDiff checks, the demo, use in a pull request, then formats. It has a "what it is not" list, a comparison table and a status line.
- New pages: [findings and results](docs/findings.md), with all thirteen findings and the rule that incomplete outranks block; [privacy of runs and reports](docs/privacy.md); [Hermes Scout](docs/hermes-scout.md); and a [docs index](docs/README.md).
- The examples in the run format and labels format pages are taken from the quickstart and are accepted by the real parser. The run format page says how to compute the labels digest and a source ID.
- Install steps read `python -m pip install leakdiff` everywhere. Development setup moved to `CONTRIBUTING.md`.
- Privacy wording is more careful. The comparison runs locally. Reports hold IDs and counts, not text or values. Source IDs are not secrets: anyone with a run or report can test a guessed file name. Review a run file or a report before sharing it.
- The website's drawings are labelled as illustrations and its output as an excerpt. The figures section is removed; no accuracy figures are published until the data, the runner and the results behind them are public.
- The website has a menu on phones, larger buttons and no text smaller than 12 pixels. The tutorial page has Copy buttons and a hint where a table or a code block scrolls sideways.
- The README banner moves, and people who have asked for less motion see a still picture. It is an illustration of the CI check and is built by `tools/make_banner_svg.py`.
- The downloads badge is removed from the README.

### Project

- Working notes in `docs/dev-notes/` are folded into [docs/DECISIONS.md](docs/DECISIONS.md), which gains decisions 12 to 17 and a table of changes to results and printed lines.
- Three test files are renamed after what they test.
- CI lints `tools` as well as `src` and `tests`, and the publish workflow runs the tests before it uploads.
- A feature request form, a documentation link on PyPI, and a `README.md` in each example folder.

## 0.1.1 (9 December 2026)

The first release on PyPI: `pip install leakdiff`. The package code is the same as 0.1.0; this release adds the project's documentation, website and look, and the publishing workflow.

- `leakdiff` is published on PyPI by a workflow that runs when a GitHub release is published. It uses PyPI trusted publishing, so no upload token is stored anywhere.
- The README opens with an animated recording of `leakdiff demo`, built from the command's real output and checked by a test (#21).
- A project website at https://shizoqua.github.io/leakdiff/, published from `site/` with GitHub Pages. It loads nothing from other sites (#23).
- A tutorial, "Write your first labels", in `docs/` and on the website, with a worked example in `examples/first-labels/`. A test runs it as written.
- A new look: a logo (a D with one piece slipped out), a banner at the top of the README, and a rebuilt website with a moving background. The site has a phone layout and a still version for people who have asked for less motion. Brand files and colours are in `docs/assets/brand/`.
- Badges, issue and pull request templates, a code of conduct, a citation file, package links and classifiers, CI actions pinned to a commit and updated to `actions/checkout` 7.0.1 and `actions/setup-python` 7.1.0, and a coverage report on one CI job.

## 0.1.0 (9 December 2026)

The first release, tagged on GitHub. It was not published on PyPI; 0.1.1 is the first version there.

### What it does

- `leakdiff compare` compares a baseline run with a candidate run, query by query and stage by stage, against one frozen labels file, and exits 0 (pass), 1 (block) or 2 (incomplete).
- It blocks when a forbidden record newly reaches an observed stage as a complete disclosure set, or when an answerable task loses a complete evidence set.
- Inputs it can't trust make the result incomplete, never pass: missing or errored queries, a stage observed in one run only, mismatched labels, unverified text, and settings or identifiers outside the allowed forms.
- Runs and reports hold identifiers, offsets, counts and content hashes only, never record values, retrieved text, questions or source paths.
- `leakdiff validate` checks run files against the labels; `leakdiff source-id` maps a file to its opaque ID on your own machine.
- `leakdiff export-scout` turns saved Hermes Scout `search --json` outputs into a run file, crediting only text it can tie to the corpus.
- `leakdiff.boundary` records what actually crosses the model boundary, so an application can supply a real `model_input` stage.
- `leakdiff stagec-replay` reproduces the frozen Stage C development study from its private harness.
- `leakdiff demo` runs a small made-up example and compares two runs of it.
- Formats: `leakdiff.run/1` (JSON Lines) and `leakdiff.labels/1` (JSON). A `text` match can add `"loose": true` to ignore spacing and punctuation (#11).
- No runtime dependencies. Python 3.10 or later. Tested on Linux, Windows and macOS with Python 3.10 and 3.14 on every pull request and every push to `main` (#13).

### Also in this release

- The GitHub Actions example's `release_check.py` is tested end to end in CI on Linux, Windows and macOS (#15).
- `SECURITY.md`, `CONTRIBUTING.md` and `docs/DECISIONS.md`.
- The Stage C replay page says its numbers come from a private development study (#17).

### Known limits

- A forbidden record whose fields arrive without a complete disclosure set (a name alone, say) doesn't block.
- A `text` match doesn't catch a value that is rewritten (`£52.9k` for `£52,900`) or reordered (a surname first), even with `loose`.
- Only stages observed in both runs are compared. With Hermes Scout alone, only the retrieved stage is observed.
- The Hermes Scout example workflow, with Ollama and a real embedding model, hasn't run on GitHub.
