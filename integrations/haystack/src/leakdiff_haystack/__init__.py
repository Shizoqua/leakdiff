"""LeakDiff for Haystack: record what a pipeline retrieved and sent to the model, as a LeakDiff run."""

__version__ = "0.1.0"

from .recorder import LeakDiffRecorder  # noqa: E402

__all__ = ["LeakDiffRecorder", "__version__"]
