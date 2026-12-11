"""Phrases and figures that public text must not use. One list, shared by the tests.

The demo calls no model and grades no answers, LeakDiff is a check before release and stops nothing
at run time, and no accuracy figure is published until its data, runner and results are public.
The entries are lower case and are matched without regard to case.
"""
from __future__ import annotations

# Claims about answers. Nothing here generates or grades one.
ANSWER_CLAIMS = [
    "still answered", "answers every", "answer test", "answers are still", "answers look fine",
    "answers three questions", "answers 3 questions", "is now answered", "answer-based check would pass",
]

# LeakDiff does not stop a record at run time, and no model is called in the demo.
RUNTIME_CLAIMS = ["the gate", "gate that stops", "stops the forbidden", "reached the model on"]

# Absolute privacy assurances.
PRIVACY_CLAIMS = [
    "safe to post", "ride along", "nothing leaves your machine", "leakdiff promises", "must be safe to share",
    "holding the labels can recompute",
]

# Figures from development material that has no public source.
FIGURES = ["4,532", "12 of 12", "288 of 288", "80 of 288", "55 missed", "measured so far"]

NOT_CLAIMED = ANSWER_CLAIMS + RUNTIME_CLAIMS + PRIVACY_CLAIMS
