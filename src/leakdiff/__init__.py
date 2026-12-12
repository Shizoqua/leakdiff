"""LeakDiff: a release check for AI data exposure.

It compares a baseline run with a candidate run, query by query, and reports forbidden data,
unnecessary data and lost evidence by identifier only.
"""

__version__ = "0.4.0"

RUN_FORMAT = "leakdiff.run/1"
LABELS_FORMAT = "leakdiff.labels/1"
REPORT_FORMAT = "leakdiff.report/1"
STAGES = ("retrieved", "model_input")

# The Python interface. Imported last: these modules read the constants above.
from .adapters.scout import read_corpus  # noqa: E402
from .api import compare_files  # noqa: E402
from .errors import InputError  # noqa: E402
from .labels import load_labels  # noqa: E402
from .occurrence import Segment  # noqa: E402
from .recorder import Recorder, read_capture  # noqa: E402
from .report import headline, to_markdown  # noqa: E402
from .traces import read_trace  # noqa: E402

__all__ = ["InputError", "Recorder", "Segment", "compare_files", "headline", "load_labels", "read_capture",
           "read_corpus", "read_trace", "to_markdown", "__version__"]
