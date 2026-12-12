# Conformance set

Small made-up files for each LeakDiff input format, with two answers for each in [`cases.json`](cases.json): what LeakDiff does with the file, and whether its schema in [`../schemas/`](../schemas/) accepts it.

- `labels/`: labels files. `labels/valid.json` is also the labels for the run and capture files.
- `run/`: run files, checked as `leakdiff validate` checks them.
- `capture/`: captures, read as `leakdiff import-capture` reads them, with the corpus in `corpus/`.

Each invalid file is a valid one with one change. A file named `known-difference-...` is one LeakDiff accepts and the schema refuses. [docs/schemas.md](../docs/schemas.md) explains each.

Do not edit these files by hand. Change `tools/make_conformance.py` and run it:

```bash
python tools/make_conformance.py
```
