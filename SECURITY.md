# Security

LeakDiff exists to stop private records reaching people who shouldn't see them, so a flaw in it can matter as much as the leaks it looks for. Please report security problems privately.

## How to report

Use **Report a vulnerability** on the repository's **Security** tab. Please don't open a public issue, pull request or discussion for a security problem.

Include:

- what you found, and why it matters;
- the LeakDiff version or commit, your operating system and Python version;
- the smallest steps or files that show it, using made-up data only.

Never send real personal data, real keys or a real labels file. If the problem needs a labels file, make one up.

## What counts

- A run file, report, log or error message that contains a record value, retrieved text, a question or a source path. LeakDiff promises these stay out.
- `compare` passing (exit 0) when a forbidden record newly reaches an observed stage, or when the inputs should have made it incomplete (exit 2).
- A setting, identifier or input that gets a secret, URL or free text into a run or report despite the allowlists.
- Anything that makes LeakDiff read, write or send data outside the files it was given.

A wrong result that doesn't involve private data, such as a crash on a malformed file, is a normal bug: please open an issue for it.

## What happens next

LeakDiff has a single maintainer. I aim to reply within a week, agree a fix and a date with you, and credit you in the changelog if you'd like. Fixes go into the latest version only.
