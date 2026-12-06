"""need2know: a release check for AI data exposure.

It compares a baseline run with a candidate run, query by query, and reports forbidden data,
unnecessary data and lost evidence by identifier only.
"""

__version__ = "0.1.0.dev0"

RUN_FORMAT = "need2know.run/1"
LABELS_FORMAT = "need2know.labels/1"
REPORT_FORMAT = "need2know.report/1"
STAGES = ("retrieved", "model_input")
