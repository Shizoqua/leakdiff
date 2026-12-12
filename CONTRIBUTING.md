# Contributing

Thank you for helping. LeakDiff is small and careful, and contributions are welcome in the same spirit.

## Before you start

- **Open an issue first** for anything beyond a typo, so we can agree the change before you write it.
- **Security problems** go through [SECURITY.md](SECURITY.md), never a public issue.

## Rules for every change

- **Made-up data only.** Tests, examples and issues use synthetic records, never real personal data, real keys or real company material. Labels with `text` matches contain values, so never commit a real one.
- **One focused change per pull request**, with `Closes #N` for its issue.
- **A test for every fix:** one that fails before the change and passes after it.
- **Keep values out.** Runs, reports, logs and error messages hold no record values, retrieved text, questions or source paths. A change must not add one.
- **Keep results stable.** A change to what `leakdiff compare` returns for a valid input needs the maintainer's agreement, a regression test and an entry in [docs/DECISIONS.md](docs/DECISIONS.md).
- **Update the docs** that the change affects, and the [changelog](CHANGELOG.md).

## Set up

Get the code and make a virtual environment:

```bash
git clone https://github.com/Shizoqua/leakdiff.git
cd leakdiff
python -m venv .venv
```

Activate it. On macOS and Linux:

```bash
. .venv/bin/activate
```

On Windows (PowerShell):

```powershell
.venv\Scripts\Activate.ps1
```

Then install LeakDiff from the folder, with the two tools the checks need:

```bash
python -m pip install -e . pytest ruff
```

## Checks

```bash
ruff check src tests tools
python -m pytest -q
```

The Tests workflow runs the same checks on Linux, Windows and macOS for every pull request, and a pull request is merged only when they pass.

Some tests are skipped on purpose. The Hermes Scout tests need `hermes-scout` installed. One test replays private development material and runs only when `LEAKDIFF_STAGEC_DIR` names that folder, which is not in this repository.

## Generated files

Several public files are built from the demo, and tests fail if they drift. After a change to the demo or to the pages, rebuild them:

```bash
python tools/build_quickstart.py
```

```bash
python tools/sync_demo_text.py
```

```bash
leakdiff demo > demo-output.txt
python tools/make_demo_svg.py demo-output.txt docs/assets
```

```bash
python tools/build_site_docs.py
```

| Command | What it writes |
|---|---|
| `tools/build_quickstart.py` | `examples/quickstart/`: the corpus, labels, questions, settings and run files |
| `tools/sync_demo_text.py` | the output excerpt in `README.md` and `site/index.html` |
| `tools/make_demo_svg.py` | the terminal recording in `docs/assets/` |
| `tools/build_site_docs.py` | `site/tutorial.html` from `docs/tutorial-first-labels.md` |
| `tools/make_banner_svg.py` | the README banner. It needs `fonttools`, `brotli` and `uharfbuzz`, which are build tools only |

`tools/check_demo.py` writes nothing. It runs the demo and every compare command the demo prints, with whichever Python you start it with, and checks each result. CI runs it on every built package.

Delete `demo-output.txt` and the `leakdiff-demo` folder afterwards.

## Releasing

For the maintainer.

1. Set the version in `src/leakdiff/__init__.py`, `tests/test_version.py` and `CITATION.cff`, and in the `leakdiff==` pins in the README, the website and the example workflows. A test fails if they differ.
2. Move the changelog's entries under the new version, with the date.
3. Rebuild the generated files, run the checks, and merge the pull request.
4. On GitHub, publish a release with the tag `v` plus the version, on `main`.
5. The Publish workflow checks the tag, runs the tests, builds the wheel and the source package, installs each in a clean environment, runs the demo, and uploads to PyPI. It uses PyPI trusted publishing, so no token is stored anywhere.
6. Install the release from PyPI in a clean environment and run `leakdiff demo`.

### Releasing leakdiff-haystack

The Haystack component in `integrations/haystack/` is a separate package with its own version.

1. Set the version in `integrations/haystack/src/leakdiff_haystack/__init__.py`, and merge the pull request.
2. On GitHub, open Actions, then Publish leakdiff-haystack. Choose Run workflow on `main` and type the version.
3. The workflow checks the version, runs the tests against `leakdiff` from PyPI, builds the wheel and the source package, runs the tests again with each installed in a clean environment, and uploads to PyPI with trusted publishing.
4. Install it from PyPI in a clean environment and import `LeakDiffRecorder`.

The first time only, PyPI needs a pending publisher for the project `leakdiff-haystack`: owner `Shizoqua`, repository `leakdiff`, workflow `publish-haystack.yml` and environment `pypi-haystack`.

## Licence

By contributing, you agree that your contribution is licensed under the [MIT licence](LICENSE).
