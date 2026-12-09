# Project housekeeping (9 December 2026)

Small changes that make the repository easier to use, cite and maintain. None changes how LeakDiff matches or reports.

- **README badges:** test status, licence, Python version, website.
- **Issue templates:** a bug report and a pilot feedback form. Both remind people to use made-up data only. A link sends security problems to the private report form.
- **Pull request template:** the checks from CONTRIBUTING.md, including the privacy promise.
- **Code of conduct:** short and in plain English.
- **CITATION.cff:** so GitHub shows a "Cite this repository" button. A test fails if its version drifts from the package version.
- **pyproject.toml:** keywords, classifiers and project links, ready for a PyPI page. No licence classifier, since the licence is given as an SPDX expression.
- **CI actions pinned to a commit**, with the release in a comment, and a test that fails if any workflow uses an unpinned action. Dependabot proposes updates monthly.
- **Coverage:** measured once per run, on Linux with Python 3.14, and shown on the run's summary page. There is no minimum yet.
