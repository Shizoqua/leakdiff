Closes #

## What changed

-

## How it was checked

- [ ] `ruff check src tests tools`
- [ ] `python -m pytest -q`
- [ ] A test that fails before this change and passes after it (for a fix)
- [ ] Docs and the changelog updated where this changes behaviour
- [ ] Generated files rebuilt, if the demo or a page changed (see CONTRIBUTING.md)

## Privacy

- [ ] Runs, reports, logs and error messages still hold no record values, retrieved text, questions or source paths
- [ ] No result of `leakdiff compare` changes for a valid input, or the change is agreed and recorded in `docs/DECISIONS.md`
- [ ] Tests and examples use made-up data only
