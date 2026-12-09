# Contributing

Thank you for helping. LeakDiff is small and careful, and contributions are welcome in the same spirit.

## Before you start

- **Open an issue first** for anything beyond a typo, so we can agree the change before you write it.
- **Security problems** go through [SECURITY.md](SECURITY.md), never a public issue.

## Rules for every change

- **Made-up data only.** Tests, examples and issues use synthetic records, never real personal data, real keys or real company material. Labels with `text` matches contain values, so never commit a real one.
- **One focused change per pull request**, with `Closes #N` for its issue.
- **A test for every fix:** one that fails before the change and passes after it.
- **Keep the privacy promise.** Runs, reports, logs and error messages must never contain record values, retrieved text, questions or source paths.
- **Record it.** Add a short entry to `docs/dev-notes/` for a fix or feature, and update the docs it affects.

## Checks

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e . pytest ruff
ruff check src tests
python -m pytest -q
```

The Tests workflow runs the same checks on Linux, Windows and macOS for every pull request, and a pull request is merged only when they pass.

## Licence

By contributing, you agree that your contribution is licensed under the [MIT licence](LICENSE).
