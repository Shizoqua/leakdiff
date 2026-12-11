# Hermes Scout

If you search with [Hermes Scout](https://github.com/Shizoqua/hermes-scout), LeakDiff can turn its saved search results into a run file.

Scout shows what was retrieved. It does not show what your application then sent to a model. So a run made this way observes the `retrieved` stage and records `model_input` as unobserved, and a report from two such runs says `retrieved only; model input unobserved` in its headline.

## Export a run

Save one `hermes-scout search --json` output for each question, as `<query_id>.json` in one folder. Then:

```bash
leakdiff export-scout --scout-dir scout-out --corpus corpus --labels labels.json \
    --out candidate.jsonl --run-id candidate --system top_k=5 --system ranking=hybrid
```

Each result is tied to the corpus before anything is credited from it. Its text must appear inside the line range Scout reports, either exactly or as the same words in the same order. Whitespace and line endings may differ. Word boundaries may not. Only the first and last words may be cut short by the edge of a chunk. A result that cannot be tied this way is stored as `unverified`, earns no credit and makes the comparison incomplete.

Scout's raw output holds your questions and the retrieved text. Keep it private and delete it after the export.

## The example for CI

[`examples/github-actions/`](../examples/github-actions/) compares two Scout settings files, the base branch's and the pull request's, over the same corpus.

- `release_check.py` runs Scout for both settings, exports both runs and compares them. The Tests workflow runs it end to end with a local stand-in for the embeddings server, on Linux, Windows and macOS.
- `leakdiff.yml` is a workflow you can copy. It uses Ollama and a real embedding model. **It has not been run on GitHub in this repository**, so treat it as a starting point and test it in yours.

The example declines a pull request that changes the corpus, the labels or the questions: it reports INCOMPLETE and says why. It compares retrieval settings, and a changed corpus or changed labels are outside what it compares. The corpus, the labels, the questions and the check itself are read from the base branch.

Every result of a comparison says `retrieval checked; model input unobserved`. The job summary gets the result and the exit status. The full report is added only with `--publish-report`, and the workflow uploads nothing unless you switch that on.

For a check that needs no retriever product and does run in this repository, see [`examples/quickstart/`](../examples/quickstart/).
