# Project housekeeping (9 December 2026)

Small changes that make the repository easier to use, cite and maintain. None changes how LeakDiff matches or reports.

- **README badges:** test status, licence, Python version, website.
- **Issue templates:** a bug report and a pilot feedback form. Both remind people to use made-up data only. A link sends security problems to the private report form.
- **Pull request template:** the checks from CONTRIBUTING.md, including the privacy promise.
- **Code of conduct:** short and in plain English.
- **CITATION.cff:** so GitHub shows a "Cite this repository" button. A test fails if its version drifts from the package version.
- **pyproject.toml:** keywords, classifiers and project links, ready for a PyPI page. No licence classifier, since the licence is given as an SPDX expression.
- **CI actions pinned to a commit**, with the release in a comment, and a test that fails if any workflow uses an unpinned action.
- **Coverage:** measured once per run, on Linux with Python 3.14, and shown on the run's summary page. There is no minimum yet.

## Update (9 December 2026): no Dependabot pull requests

Dependabot opened a pull request within minutes of being switched on (#27). Its commits would carry `dependabot[bot]` as author, and every commit in this repository is made by the maintainer. So the version-update file was removed and #27 was closed. The same update was made by hand: `actions/checkout` 4.4.0 to 7.0.1 and `actions/setup-python` 5.6.0 to 7.1.0, each pinned to the commit of its official release tag (checked against the tags, and the same as #27 proposed). GitHub's security alerts for actions are separate from this file and are not affected.

To update actions later: look up the newest release tag of each action, pin the workflow to that tag's commit with the release in a comment, run the tests, and open a pull request as usual.
