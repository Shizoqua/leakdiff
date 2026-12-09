# Publishing to PyPI

## What changed

- Version 0.1.1. The package code is the same as 0.1.0; the version moves on because the README, website and look changed after the v0.1.0 tag, and a PyPI release should match a tag exactly.
- `.github/workflows/publish.yml` runs when a GitHub release is published. It checks that the release tag is `v` plus the package version, builds the wheel and source package, runs `twine check --strict`, installs each one in a clean environment and runs `leakdiff demo`, then uploads to PyPI.
- The upload uses PyPI trusted publishing. PyPI checks that the upload comes from this repository, this workflow and the `pypi` environment, so no token or password is stored in GitHub or anywhere else.
- The README installs with `pip install leakdiff`. Its images and links are full GitHub addresses, so the same page reads correctly on PyPI, where relative paths do not resolve. A test checks that each address points at a file in the repository.
- The example CI workflow installs `leakdiff==0.1.1` from PyPI instead of a pinned commit.

## Decisions

- One job builds and publishes, so the upload does not depend on passing files between jobs.
- The website and tutorial still show installing from a clone. They change in a later pull request, together with keeping the `gh-pages` branch up to date.

## How to publish a release

1. On pypi.org, add a pending trusted publisher: project `leakdiff`, owner `Shizoqua`, repository `leakdiff`, workflow `publish.yml`, environment `pypi`.
2. Merge this change.
3. On GitHub, draft a new release with the tag `v0.1.1` on `main`, and publish it.
4. The workflow uploads the package. Check https://pypi.org/project/leakdiff/.

## Checks

- Built locally: both files pass `twine check --strict`; each installs in a clean environment, prints `leakdiff 0.1.1` and runs the demo to `Result: BLOCK`.
