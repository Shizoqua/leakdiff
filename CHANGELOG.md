# Changelog

All notable changes to LeakDiff are listed here. Versions follow [Semantic Versioning](https://semver.org/); while the version starts with 0, a minor release may change formats or results.

## Unreleased

- The website demo is simpler: two panels joined by one arrow. The first shows what the support assistant reads before and after the change, and the rule that the support role must never see R02. The second shows the usual answer test passing while LeakDiff blocks. It plays while it is on screen, pauses when it is not, and has Pause and Replay buttons.
- The records in the website's moving background travel more slowly, and the forbidden one is drawn in the same red as in the demo.
- The README banner moves. Records travel to a gate that stops four forbidden ones in turn. It is built by `tools/make_banner_svg.py`, and people who have asked for less motion see a still picture.
- The downloads badge is removed from the README.

## 0.1.1 (9 December 2026)

The first release on PyPI: `pip install leakdiff`. The package code is the same as 0.1.0; this release adds the project's documentation, website and look, and the publishing workflow.

- `leakdiff` is published on PyPI by a workflow that runs when a GitHub release is published. It uses PyPI trusted publishing, so no upload token is stored anywhere.
- The README opens with an animated recording of `leakdiff demo`, built from the command's real output and checked by a test (#21).
- A project website at https://shizoqua.github.io/leakdiff/, published from `site/` with GitHub Pages. It loads nothing from other sites (#23).
- A tutorial, "Write your first labels", in `docs/` and on the website, with a worked example in `examples/first-labels/`. A test runs it as written.
- A new look: a logo (a D with one piece slipped out), a banner at the top of the README, and a rebuilt website with a moving background that shows records travelling to the model and the forbidden one being stopped. The site has a phone layout and a still version for people who have asked for less motion. Brand files and colours are in `docs/assets/brand/`.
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
- `leakdiff demo` runs a small made-up example that LeakDiff blocks.
- Formats: `leakdiff.run/1` (JSON Lines) and `leakdiff.labels/1` (JSON). A `text` match can add `"loose": true` to ignore spacing and punctuation (#11).
- No runtime dependencies. Python 3.10 or later. Tested on Linux, Windows and macOS with Python 3.10 and 3.14 on every pull request and every push to `main` (#13).

### Fixed during development

- The Stage C replay exits 2, not 1 with a traceback, on wrong JSON types in rows or the manifest (#1).
- Malformed `evidence` or `roles` sections in labels exit 2 with a clear message (#3).
- Reports no longer crash when printed through a Windows pipe, and the tests load on Windows (#7).
- The release check test builds its environment for Windows too (#9), and finds `hermes-scout` in a Windows `Scripts` folder (#15).

### Added for the release

- The GitHub Actions example's `release_check.py` is tested end to end in CI on Linux, Windows and macOS (#15).
- `SECURITY.md`, `CONTRIBUTING.md` and `docs/DECISIONS.md`.
- The Stage C replay page says its numbers come from a private development study (#17).

### Known limits

- A forbidden record whose fields arrive without a complete disclosure set (a name alone, say) doesn't block.
- A `text` match doesn't catch a value that is rewritten (`£52.9k` for `£52,900`) or reordered (a surname first), even with `loose`.
- Only stages observed in both runs are compared. With Hermes Scout alone, only the retrieved stage is observed.
- The example workflow file itself, with Ollama and a real embedding model, hasn't run on GitHub.
- No outside user has run the tool yet.
