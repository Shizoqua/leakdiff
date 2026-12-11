# Release check for Hermes Scout settings

A check for teams that search with [Hermes Scout](https://github.com/Shizoqua/hermes-scout). It compares two Scout settings files, the base branch's and the pull request's, on one corpus.

**Status.** `release_check.py` is tested end to end in LeakDiff's CI on Linux, Windows and macOS, with a local stand-in for the embeddings server. The workflow file, `leakdiff.yml`, uses Ollama and a real embedding model and has not run on GitHub. Treat it as a starting point and test it in your own repository. For a workflow that does run on GitHub, see [`../quickstart/`](../quickstart/).

| File | What it is |
| --- | --- |
| `release_check.py` | Runs Scout with both settings, exports both runs with `leakdiff export-scout`, and compares them. |
| `leakdiff.yml` | A workflow to copy to `.github/workflows/`. Its header lists the files it expects. |
| `demo/` | Two settings files to try it with: `top_k` 2 and `top_k` 4. |

## What it checks, and what it does not

- **Retrieval only.** Scout shows what was retrieved. It does not show what your application then sends to a model. Every result of a comparison says `retrieval checked; model input unobserved`.
- **Settings only.** Both runs search the same corpus with the same labels and the same questions, all read from the base branch. A pull request that changes the corpus, the labels or the questions is declined: the check reports INCOMPLETE, exit 2, and says why.
- **Nothing is shared by default.** The job summary gets the result and the exit status. The full report is added only with `--publish-report`, and the workflow uploads no artefact unless you set `LEAKDIFF_UPLOAD_REPORT` to `"true"`. Scout's raw output holds questions and retrieved text, so the script deletes it after the export.
- **A failing job is not a required check.** The job stops a merge only if your repository makes it one.

## Try it locally

You need Hermes Scout and an embeddings server. The stand-in in [`../scout-demo/`](../scout-demo/) is enough to see it work. Start it in one terminal:

```bash
python -m pip install leakdiff hermes-scout==0.6.0
python examples/scout-demo/fake_embeddings.py --port 11435
```

Then, in another:

```bash
export SCOUT_BASE_URL=http://127.0.0.1:11435/v1
python examples/github-actions/release_check.py \
    --corpus examples/scout-demo/corpus \
    --labels examples/scout-demo/labels.json \
    --questions examples/scout-demo/questions.json \
    --baseline-settings examples/github-actions/demo/baseline.json \
    --candidate-settings examples/github-actions/demo/candidate.json \
    --work leakdiff-work
```

The result is BLOCK, exit 1: with `top_k` 4 a forbidden record is newly retrieved. The stand-in is for demos and tests only. Its vectors are word counts, not a real embedding model.

[`docs/hermes-scout.md`](../../docs/hermes-scout.md) has more on the export.
