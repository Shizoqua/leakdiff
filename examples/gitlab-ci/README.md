# GitLab CI example

Use the existing [quickstart check](../quickstart/) in a GitLab merge request pipeline. All data in the quickstart is made up. No model is called.

**Status.** This configuration has not run on GitLab. The check it calls, `examples/quickstart/ci_check.py`, runs in this repository's tests, and on GitHub for pull requests that change the quickstart. Treat the GitLab file as a starting point and test it in your own project.

## Set up

Import this repository into a GitLab project with a Docker runner. Copy [the example configuration](.gitlab-ci.yml) to `.gitlab-ci.yml` at the root of that project. Commit it to the target branch first, along with the quickstart files. The job installs LeakDiff from the target branch. The runner needs network access to install Git and Python build tools.

This example is for merge requests within one project, not from forks. Use an isolated runner with no sensitive CI variables, privileged containers or access to production systems. GitLab provides a job token: restrict its permissions as far as your project allows. Do not run unreviewed fork code in a parent project's pipeline.

## Try it

Create separate branches from the target branch and edit `examples/quickstart/settings.json` in each. Open a merge request for each change.

| Candidate setting | Expected result | Exit status |
| --- | --- | --- |
| `top_k` 3 | PASS | 0 |
| `top_k` 4 | BLOCK | 1 |
| `top_k` 1 | BLOCK | 1 |

To try INCOMPLETE, change the questions file in a separate merge request. The check cannot compare a pipeline change against a changed set of questions and exits 2.

The job prints the result and reasons. A non-zero status fails the job. Configure GitLab to require a successful pipeline before merging if you want the check to be required.

## What the job trusts

The job fetches the current target branch from the same project and checks out the fetched commit separately. The baseline, labels, questions, corpus, comparison policy and LeakDiff installation come from that checkout. The candidate recorder and settings come from the merge request checkout. The existing quickstart check refuses changed trusted inputs and requires both stages to be observed.

The target branch can advance between pipelines. Run a new pipeline if the target changes. Protect the target branch and review changes to the CI configuration itself: the merge request can change its own job, and its recorder runs code on the runner. This example detects regressions, not deliberate tampering.

No report or run file is published as an artefact. For real data, review [Privacy of runs and reports](../../docs/privacy.md) before sharing files.

For GitLab pipeline settings, see [merge request pipelines](https://docs.gitlab.com/ci/pipelines/merge_request_pipelines/).
