# First-labels tutorial (9 December 2026)

`docs/tutorial-first-labels.md` walks a new user through writing labels, recording two runs and reading the report, in about 20 minutes. The website shows the same text at `tutorial.html`.

## The example

`examples/first-labels/` holds three made-up documents, text labels, position labels and a small recorder that stands in for a real pipeline. The candidate change adds a shared inbox to the index. The role filter works, but one email repeats a tenant's name and phone number. Text labels block the change; position labels pass it. That difference is the main lesson.

## Found while writing it

Text labels are matched against each item's own text. A recorder that passes only a document and offsets, with no text, gets no text matches at all, silently. The tutorial says so in bold, and the example passes the text. A later change could make `stage_record` fall back to the corpus text for span items, or report text labels that could never match; that is a behaviour change and is left for a separate issue.

## Kept honest by tests

- `tests/test_tutorial_first_labels.py` runs the tutorial: the labels shown are the labels file, the recorder snippets are in the script, every output line shown is printed by the command, text labels block with `R01` at the model input for Q1 and Q2, position labels pass, and no value reaches any run or report.
- `tools/build_site_docs.py` builds `site/tutorial.html` from the Markdown, standard library only. `tests/test_site.py` rebuilds it and fails if the committed page differs, checks every page loads nothing from another site, and checks links between pages resolve.
