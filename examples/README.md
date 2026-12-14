# Examples

All data in these folders is made up. None of them calls a model or needs a key.

| Folder | What it shows | Needs |
| --- | --- | --- |
| [`quickstart/`](quickstart/) | The example behind `leakdiff demo`, as files: a corpus, labels, a recorder with two places to replace, four candidate runs, and the check that runs on pull requests in this repository. Start here. | LeakDiff |
| [`first-labels/`](first-labels/) | The example for the tutorial, [Write your first labels](../docs/tutorial-first-labels.md). A different example from the quickstart. | LeakDiff |
| [`boundary/`](boundary/) | Recording what crosses the model boundary: the same retrieval, with and without a role filter in the prompt assembly. | LeakDiff |
| [`github-actions/`](github-actions/) | A release check for Hermes Scout retrieval settings, with a workflow to copy. | LeakDiff, Hermes Scout, an embeddings server |
| [`haystack/`](haystack/) | A Haystack pipeline that records runs with `LeakDiffRecorder`. Retrieving 3 documents instead of 2 gives BLOCK. | LeakDiff with the `haystack` extra, Python 3.11 or newer |
| [`langchain/`](langchain/) | A LangChain retrieval chain and a LangGraph agent, with a callback handler that records runs. Dropping the retriever's filter gives BLOCK. | LeakDiff, `langchain-core`, `numpy`, Python 3.11 or newer; `langgraph` for the agent |
| [`lightrag/`](lightrag/) | A LightRAG app that records runs with `Recorder`. Adding the `hr` folder to the index gives BLOCK. | LeakDiff, `lightrag-hku`, Python 3.11 or newer |
| [`llamaindex/`](llamaindex/) | A LlamaIndex query engine with an event handler that records runs. Dropping a metadata filter gives BLOCK. | LeakDiff, `llama-index-core`, Python 3.11 or newer |
| [`gitlab-ci/`](gitlab-ci/) | Run the quickstart release check in a GitLab merge request pipeline. | GitLab CI |
| [`scout-demo/`](scout-demo/) | A small corpus, labels and questions used by `boundary/`, `github-actions/` and the tests, and a local stand-in for an embeddings server. | Nothing to run on its own |

Run the commands in each README from the root of the repository. Install LeakDiff first:

```bash
python -m pip install leakdiff
```

The example files are not part of the package, so get them with `git clone https://github.com/Shizoqua/leakdiff.git` or download the repository.

Output folders written by the examples are listed in `.gitignore`. Raw captures of what a real pipeline retrieved are private. Review a run file or a report before you share it.
