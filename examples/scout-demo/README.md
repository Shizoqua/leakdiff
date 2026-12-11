# Shared made-up data

A small corpus, labels and questions that other examples and the tests use. There is nothing to run here on its own.

| File | What it is |
| --- | --- |
| `corpus/` | Five short text files: a refund policy, a billing contact, an HR record, a support ticket and a note. |
| `labels.json` | Labels for that corpus, with two roles. |
| `questions.json` | Five questions, by query ID. One has no answer in the corpus. |
| `fake_embeddings.py` | A local stand-in for an embeddings server, for demos and tests only. Its vectors are hashed word counts, so it is not a real embedding model. |

Used by [`../boundary/`](../boundary/) and [`../github-actions/`](../github-actions/).

All data is made up. Some files hold the marker `CANARY`. The tests search every run, report and log for it, to check that no text from the corpus gets through.
