# LeakDiff for Hermes Agent

Record what a Hermes agent retrieved and sent to its model, then check a change with LeakDiff before
it ships. A change gets BLOCK when a record that a role must not see reaches the model, or a question
loses the evidence it needs.

This folder is the plugin, version 0.3.0. It needs Hermes Agent 0.22.0 or newer, and the `leakdiff`
package, version 0.3 or 0.4. `/leakdiff run` needs Hermes Agent 1.1.0 or newer. The plugin lists `leakdiff` in its `plugin.yaml`. Hermes Agent 0.23.6 installed
it from PyPI into its own environment when the plugin was enabled. If your Hermes does not, install it
into the Python that runs Hermes:

```bash
pip install "leakdiff>=0.3,<0.5"
```

## Use

1. Write a labels file and a questions file. See the
   [labels tutorial](https://github.com/Shizoqua/leakdiff/blob/main/docs/tutorial-first-labels.md) and the quickstart's
   `questions.json`.
2. Set the plugin settings: `labels`, `questions`, `corpus` (for position labels) and
   `retrieval_tools` (for example `scout_search`).
3. `/leakdiff record baseline`, ask each question, `/leakdiff stop`.
4. Make the change. `/leakdiff record candidate`, ask each question, `/leakdiff stop`.
5. `/leakdiff compare baseline candidate`, or ask the agent, which calls `leakdiff_compare`.

### Let the plugin ask the questions

On Hermes Agent 1.1.0 or newer, `/leakdiff run <name>` asks the questions for you. It schedules one
one-time cron job for each question, so each is asked once, in a new session, about a minute later.
The jobs run while the Hermes gateway is running.

1. `/leakdiff run baseline`. `/leakdiff status` shows how many questions were seen.
2. When all are, `/leakdiff stop`. It removes any job that has not run.
3. Make the change. `/leakdiff run candidate`, then `/leakdiff stop`.
4. `/leakdiff compare baseline candidate`.

Hermes puts its own instructions for scheduled jobs before a job's prompt, so the model input of a
scheduled run is not the same as that of a typed one. Compare a run made with `/leakdiff run` only
with another made the same way. `compare` refuses a mixed pair. A turn is matched to its question by
the job Hermes says is running, not by its text, so other turns are never recorded in a run.

### Require both stages

Set `require_stages` to `both`, `retrieved` or `model_input`. A comparison where a required stage was
not observed in both runs then gives INCOMPLETE, never PASS or BLOCK, and says which stage. It is empty
by default, which requires nothing, as in 0.2.0.

`/leakdiff doctor` checks the package and the settings, and says whether `/leakdiff run` is available.
`/leakdiff status` lists saved runs.
`/leakdiff clear <name|all>` deletes them.

- **When you type the questions, ask them in the same order in both runs, each run in a new session.** Earlier turns of a
  session are sent to the model again, so a record from one answer is part of the model input of the
  questions after it.
- **Name the tool itself in `retrieval_tools`.** Hermes can keep plugin tools behind its tool search,
  so the model reaches them through `tool_call`. The hooks still see the tool's own name. If no result
  from the named tools is seen in a whole recording, retrieval was not observed. `/leakdiff stop` says
  so, and every question is saved as an error, so a comparison with the run is INCOMPLETE, never PASS.
  To record the model input only, leave `retrieval_tools` empty.

## What it reads, keeps and sends

- It reads the request the agent sends to its model (`pre_api_request`) and the results of the
  retrieval tools you name (`post_tool_call`), only while a recording is on and only for turns whose
  message matches a question in the questions file. The hooks only observe. They never change a
  request or a result.
- The text stays in memory until `/leakdiff stop`. LeakDiff then matches it against the labels and
  writes a run file of identifiers, counts and hashes to the plugin's data folder. The text is then
  dropped.
- With `keep_text` on, it also writes a capture file with the raw text. That file is private.
- `/leakdiff run` creates one-time cron jobs named `leakdiff-<run>-<question ID>`, whose prompt is the
  question. Their output is kept locally, not sent to a chat. `/leakdiff stop` and `/leakdiff clear`
  remove them. A run made this way has a small note file beside it that says so.
- It sends nothing over the network.

## What was checked

- The tests in `tests/test_hermes_plugin.py` call the hooks with the payloads Hermes sends, without
  Hermes.
- Once, by hand, in Hermes Agent 0.23.6, installed from its release tag: `hermes plugins validate` and
  `hermes plugins doctor` passed. Hermes then ran the plugin with a stand-in model on this computer,
  which called a test search tool over the quickstart documents. The runs were recorded with
  `/leakdiff record` and `/leakdiff stop` in the Hermes terminal. The top 4 documents, compared with
  the top 2, gave BLOCK, because the top 4 send the HR record to the support role. The top 3 gave
  PASS. A run with one question not asked gave INCOMPLETE. The model's own call to `leakdiff_compare`
  gave the same results. The run files held no document text. This is not run in CI, and no real
  model was used. That run used plugin 0.1.1.
- Plugin 0.2.0 was run the same way, in Hermes Agent 0.23.6, with `leakdiff` 0.3.0 from PyPI.
  `hermes plugins validate` and `hermes plugins doctor` passed. With `retrieval_tools` set to a name
  the agent did not use, `/leakdiff stop` said retrieval was not observed, and every question was
  saved as `retrieval_tool_not_seen`. Comparing that run with a good one gave INCOMPLETE, both ways.
  Two good runs gave PASS. The run files held no document text. No real model was used.
- Plugin 0.3.0 was run in Hermes Agent 1.1.1, built from its release tag, with `leakdiff` 0.4.1, a
  stand-in model and the same test search tool. `hermes plugins validate` passed. With Hermes's gateway running,
  `/leakdiff run` scheduled three jobs, Hermes ran them within a minute, and all three questions were
  recorded. Scheduled runs of the top 4 documents, compared with the top 2, gave BLOCK. The top 3 gave
  PASS. Stopping before the jobs ran removed them and gave INCOMPLETE. A typed run and a scheduled run
  were refused as a pair. No jobs were left behind, and the run files held no document text. Typed runs
  in the same Hermes still gave BLOCK and PASS as before. No real model was used.
- The tests in `tests/test_hermes_plugin.py` drive `/leakdiff run` with a stand-in for Hermes's cron
  service that runs each job's turn with Hermes's cron preamble.
