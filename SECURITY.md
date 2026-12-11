# Security

LeakDiff checks whether a change exposes private records to people who shouldn't see them, so a flaw in it can matter as much as the exposure it looks for. Please report security problems privately.

## How to report

Use **Report a vulnerability** on the repository's **Security** tab. Please don't open a public issue, pull request or discussion for a security problem.

Include:

- what you found, and why it matters;
- the LeakDiff version or commit, your operating system and Python version;
- the smallest steps or files that show it, using made-up data only.

Never send real personal data, real keys or a real labels file. If the problem needs a labels file, make one up.

## What counts

- A run file, report, log or error message that contains a record value, retrieved text, a question or a source path. LeakDiff is built to keep these out, and a case where it doesn't is a security problem.
- `compare` passing (exit 0) when, under the labels, a forbidden record newly reaches an observed stage, or when the inputs should have made it incomplete (exit 2).
- A setting, identifier or input that gets a secret, URL or free text into a run or report despite the allowlists.
- Anything that makes LeakDiff read, write or send data outside the files it was given.

A wrong result that doesn't involve private data, such as a crash on a malformed file, is a normal bug: please open an issue for it.

## Known limits, not vulnerabilities

These are documented in [docs/privacy.md](docs/privacy.md):

- Runs and reports hold hashes of text. A hash of a short or common text can be guessed.
- Source IDs are not secrets. Anyone with a run or report can test a guessed file name.
- Labels with `text` matches hold the values themselves, and raw captures hold everything. Keep both private.
- The comparison trusts what the run files say. In CI, the runs must be made by trusted code, not supplied by the pull request.

Review a run file or a report before you share it.

## What happens next

LeakDiff has a single maintainer. I aim to reply within a week, agree a fix and a date with you, and credit you in the changelog if you'd like. Fixes go into the latest version only.
