---
name: leakdiff
description: "When and how to check a change to the agent with LeakDiff: record a baseline and a candidate run, then compare them."
version: 1.0.0
tags: [privacy, testing, retrieval, release-check]
---

# Checking a change with LeakDiff

LeakDiff compares two runs of the same questions: a baseline before a change and a candidate after
it. It reports PASS, BLOCK or INCOMPLETE. BLOCK means a record that a role must not see reached the
model, or a question lost the evidence it needs. INCOMPLETE means the runs cannot show that the change
is safe, for example a question was not asked.

## When to use

- The user is about to change a prompt, a model, a retrieval setting or a tool, and asks whether the
  change is safe for private records.
- The user asks to compare two recorded runs.

## How it works

1. The user sets the labels file and the questions file in the plugin settings, and the names of the
   retrieval tools to watch.
2. `/leakdiff record baseline`, then the user asks each question from the questions file, then
   `/leakdiff stop`.
3. The user makes the change, then records `candidate` the same way.
4. Call `leakdiff_compare` with `baseline` and `candidate`, or the user runs
   `/leakdiff compare baseline candidate`.

On Hermes Agent 1.1.0 or newer, `/leakdiff run baseline` asks the questions for the user, each as a
scheduled job in a new session. When `/leakdiff status` shows them all finished, `/leakdiff stop`. Compare such a run only with another made with
`/leakdiff run`.

## Reading the result

- Report the headline as given. Do not call INCOMPLETE a pass. When a note says what LeakDiff alone
  said, report the INCOMPLETE headline, not the note.
- For BLOCK, name the question, the record and the stage from the findings. The report holds IDs,
  never record values. Do not try to look the values up.
- Only the questions in the questions file are checked. Say so if the user asks about anything wider.
