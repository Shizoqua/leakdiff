# Results that must not change

Run files recorded with LeakDiff 0.2.0 from the quickstart and first-labels examples, and the digest of every comparison between them as 0.2.0 reported it: the JSON report without its version number, and the Markdown report. `tests/test_regression_0_2_0.py` compares each pair again and checks that nothing changed.

The quickstart runs read 1 to 6 documents per question, with and without a skipped question. The committed runs in `examples/quickstart/` are part of the set too. Each pair is compared twice: with the default settings, and with `--unnecessary-margin 1 --fail-on-review`.

All data is made up. If a change to LeakDiff is meant to change one of these results, record it in [docs/DECISIONS.md](../../docs/DECISIONS.md) and regenerate the digests with the released version it replaces.
