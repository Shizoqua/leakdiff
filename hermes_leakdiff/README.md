# LeakDiff for Hermes Agent

Record what a Hermes agent retrieved and sent to its model, then check a change with LeakDiff before
it ships. A change gets BLOCK when a record that a role must not see reaches the model, or a question
loses the evidence it needs.

This folder is the plugin. It needs the `leakdiff` package, version 0.3, installed into the Python
that runs Hermes. Hermes does not install it. LeakDiff 0.3.0 is not on PyPI yet. Until it is, install
LeakDiff from this repository:

```bash
pip install "leakdiff @ git+https://github.com/Shizoqua/leakdiff"
```

The plugin needs Hermes Agent 0.22.0 or newer.

## Use

1. Write a labels file and a questions file. See the
   [labels tutorial](https://github.com/Shizoqua/leakdiff/blob/main/docs/tutorial-first-labels.md) and the quickstart's
   `questions.json`.
2. Set the plugin settings: `labels`, `questions`, `corpus` (for position labels) and
   `retrieval_tools` (for example `scout_search`).
3. `/leakdiff record baseline`, ask each question, `/leakdiff stop`.
4. Make the change. `/leakdiff record candidate`, ask each question, `/leakdiff stop`.
5. `/leakdiff compare baseline candidate`, or ask the agent, which calls `leakdiff_compare`.

`/leakdiff doctor` checks the package and the settings. `/leakdiff status` lists saved runs.
`/leakdiff clear <name|all>` deletes them.

## What it reads, keeps and sends

- It reads the request the agent sends to its model (`pre_api_request`) and the results of the
  retrieval tools you name (`post_tool_call`), only while a recording is on and only for turns whose
  message matches a question in the questions file. The hooks only observe. They never change a
  request or a result.
- The text stays in memory until `/leakdiff stop`. LeakDiff then matches it against the labels and
  writes a run file of identifiers, counts and hashes to the plugin's data folder. The text is then
  dropped.
- With `keep_text` on, it also writes a capture file with the raw text. That file is private.
- It sends nothing over the network.
