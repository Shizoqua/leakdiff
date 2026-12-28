"""Record what a Hermes agent retrieved and sent to its model, as a LeakDiff run.

No Hermes import here, so the logic can be tested on its own. ``__init__`` wires it to the hooks.

While a recording is on, text is held in memory only. When it stops, LeakDiff matches the text
against the labels and writes a run file of identifiers, counts and hashes. The text is then
dropped. A capture file with the raw text is written only when ``keep_text`` is on.

A recording is made one of two ways. With ``/leakdiff record``, a turn is recorded when its message
matches a question. With ``/leakdiff run``, the plugin runs each question as a one-time cron job, and a
turn is recorded when it belongs to one of those jobs, by the job ID that scheduling returned.

A question counts only when its turn finished: Hermes calls ``post_llm_call`` when a turn ends with a
reply and was not interrupted. A question whose turn started but did not finish is written as an error,
``turn_not_finished``, so a comparison with the run is INCOMPLETE. Its partial text is never scored. The two ways send different text to the model
(Hermes puts a cron preamble before a job's prompt), so a run made with jobs has a note beside it
saying so, and runs made in different ways are not compared.
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from leakdiff import Recorder, load_labels, read_corpus

# The error code of every question when no result of the retrieval tools was seen in a recording.
NO_RETRIEVAL_RESULT = "retrieval_tool_not_seen"
# The error code of a question whose turn started but did not finish before the recording stopped.
TURN_NOT_FINISHED = "turn_not_finished"
# How a run was recorded, kept in a note beside the run file. A run with no note was typed.
BY_TYPING, BY_JOBS = "record", "run"
META_FORMAT = "hermes-leakdiff.run-note/1"
RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# Keys of a request message or a tool result that hold text the model reads. Other keys
# (role, type, id, name, image data) are skipped.
_TEXT_KEYS = ("content", "text", "output", "arguments", "function", "tool_calls")


class SettingsError(ValueError):
    """A setting is missing or a file it names cannot be read."""


def check_run_id(run_id: str) -> str:
    if not RUN_ID.fullmatch(run_id or "") or run_id.endswith((".jsonl", ".json")):
        raise SettingsError("a run name is 1 to 64 letters, digits, dots, dashes or underscores, "
                            "with no file extension")
    return run_id


def normalise_question(text: Any) -> str:
    return " ".join(str(text or "").split()).casefold()


def texts_in(value: Any) -> list[str]:
    """Every piece of text in a request message, a list of them, or a tool result, in order."""
    found: list[str] = []

    def walk(item: Any) -> None:
        if isinstance(item, str):
            if item.strip():
                found.append(item)
        elif isinstance(item, dict):
            for key in _TEXT_KEYS:
                if key in item:
                    walk(item[key])
        elif isinstance(item, (list, tuple)):
            for part in item:
                walk(part)

    walk(value)
    return found


@dataclass
class Settings:
    labels: Path
    questions: Path
    corpus: Path | None = None
    retrieval_tools: tuple[str, ...] = ()
    keep_text: bool = False

    def load(self) -> tuple[Any, dict[str, str] | None, dict[str, str]]:
        """The labels, the corpus and the questions by normalised text, or a ``SettingsError``."""
        from leakdiff import InputError

        try:
            labels = load_labels(self.labels)
        except (InputError, OSError) as err:
            raise SettingsError(f"labels: {err}") from None
        try:
            raw = json.loads(self.questions.read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            raise SettingsError(f"questions: {err}") from None
        if not isinstance(raw, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in raw.items()):
            raise SettingsError("questions: expected a JSON object of question IDs and question text")
        unknown = sorted(set(raw) - set(labels.tasks))
        if unknown:
            raise SettingsError(f"questions: {', '.join(unknown)} not in the labels")
        by_text: dict[str, str] = {}
        for qid, text in raw.items():
            key = normalise_question(text)
            if key in by_text:
                raise SettingsError(f"questions: {by_text[key]} and {qid} have the same text")
            by_text[key] = qid
        self._question_text = dict(raw)
        corpus = None
        if self.corpus is not None:
            if not self.corpus.is_dir():
                raise SettingsError(f"corpus: not a folder: {self.corpus}")
            corpus = read_corpus(self.corpus)
        return labels, corpus, by_text

    def question_text(self) -> dict[str, str]:
        """The questions as written in the questions file, by ID, in file order. Call ``load`` first."""
        return dict(self._question_text)


def note_path(folder: Path, run_id: str) -> Path:
    return folder / f"{run_id}.note.json"


def recorded_with(folder: Path, run_id: str) -> str:
    """How a saved run was recorded: ``record`` (typed, also every run saved before notes) or ``run``."""
    path = note_path(folder, run_id)
    if not path.is_file():
        return BY_TYPING
    try:
        how = json.loads(path.read_text(encoding="utf-8")).get("recorded_with")
    except (OSError, ValueError, AttributeError):
        raise SettingsError(f"the note beside run {run_id} cannot be read") from None
    if how not in (BY_TYPING, BY_JOBS):
        raise SettingsError(f"the note beside run {run_id} names an unknown way of recording")
    return how


@dataclass
class _Question:
    turn: tuple[str, str]
    retrieved: list[str] = field(default_factory=list)
    model_input: list[str] = field(default_factory=list)
    finished: bool = False

    def add(self, stage: list[str], texts: list[str]) -> None:
        for text in texts:
            if text not in stage:
                stage.append(text)


class Recording:
    """One run being recorded. The hooks call ``on_request`` and ``on_tool_result``."""

    def __init__(self, run_id: str, settings: Settings, *, by_jobs: bool = False) -> None:
        """With ``by_jobs``, only turns of the cron jobs added with ``add_job`` are recorded, matched by the
        job ID that scheduling returned. Without it, turns whose message matches a question."""
        self.run_id = check_run_id(run_id)
        self.settings = settings
        self.labels, self.corpus, self.by_text = settings.load()
        self.jobs: dict[str, str] | None = {} if by_jobs else None  # job ID -> question ID
        self.how = BY_JOBS if by_jobs else BY_TYPING
        self.questions: dict[str, _Question] = {}
        self.turns: dict[tuple[str, str], str | None] = {}  # None: a turn that is not recorded
        self.repeated = 0
        self.retrieval_results = 0  # results of the retrieval tools seen in recorded turns
        self._lock = threading.Lock()

    def add_job(self, job_id: str, qid: str) -> None:
        """Record the turns of the cron job with this ID as question ``qid``."""
        with self._lock:
            if self.jobs is None:
                raise ValueError("this recording does not run jobs")
            self.jobs[str(job_id)] = qid

    @property
    def job_ids(self) -> list[str]:
        with self._lock:
            return list(self.jobs or {})

    def on_request(self, *, session_id: Any, turn_id: Any, user_message: Any, request_messages: Any,
                   system_prompt: Any = None, cron_job: str | None = None) -> None:
        """``cron_job`` is the ID of the cron job whose run is executing, if any."""
        turn = (str(session_id or ""), str(turn_id or ""))
        with self._lock:
            if turn in self.turns:
                qid = self.turns[turn]
            else:
                if self.jobs is not None:
                    qid = self.jobs.get(cron_job) if cron_job else None
                else:
                    qid = self.by_text.get(normalise_question(user_message))
                if qid is not None and qid in self.questions:
                    self.repeated += 1
                    qid = None
                elif qid is not None:
                    self.questions[qid] = _Question(turn)
                self.turns[turn] = qid
            if qid is None:
                return
            q = self.questions[qid]
            q.add(q.model_input, texts_in(system_prompt) + texts_in(request_messages))

    def on_tool_result(self, *, session_id: Any, turn_id: Any, tool_name: Any, result: Any) -> None:
        if str(tool_name) not in self.settings.retrieval_tools:
            return
        turn = (str(session_id or ""), str(turn_id or ""))
        with self._lock:
            qid = self.turns.get(turn)
            if qid is not None:
                self.retrieval_results += 1
                q = self.questions[qid]
                q.add(q.retrieved, texts_in(result))

    def on_turn_finished(self, *, session_id: Any, turn_id: Any) -> None:
        """Hermes's ``post_llm_call``: the turn ended with a reply and was not interrupted."""
        turn = (str(session_id or ""), str(turn_id or ""))
        with self._lock:
            qid = self.turns.get(turn)
            if qid is not None:
                self.questions[qid].finished = True

    def unfinished(self) -> list[str]:
        """Questions whose turn started but did not finish. They are written as errors."""
        with self._lock:
            return [qid for qid, q in self.questions.items() if not q.finished]

    def finished_count(self) -> int:
        with self._lock:
            return sum(q.finished for q in self.questions.values())

    def retrieval_not_seen(self) -> bool:
        """True when retrieval tools are named but none of their results was seen in a recorded turn."""
        return bool(self.settings.retrieval_tools) and bool(self.questions) and not self.retrieval_results

    def missing(self) -> list[str]:
        return [qid for qid in self.by_text.values() if qid not in self.questions]

    def write(self, folder: Path) -> tuple[Path, Path | None]:
        """Match and write the run file (and the capture when ``keep_text`` is on).

        When no result of the retrieval tools was seen, retrieval was not observed, so every question
        is written as an error and a comparison with the run is INCOMPLETE. It is never an empty stage.
        """
        observed = ("retrieved", "model_input") if self.settings.retrieval_tools else ("model_input",)
        rec = Recorder(self.labels, self.corpus, run_id=self.run_id, observed=observed)
        with self._lock:
            not_seen = self.retrieval_not_seen()
            for qid, q in self.questions.items():
                if not q.finished:
                    rec.error(qid, TURN_NOT_FINISHED)
                elif not_seen:
                    rec.error(qid, NO_RETRIEVAL_RESULT)
                else:
                    rec.record(qid, model_input=q.model_input,
                               retrieved=q.retrieved if "retrieved" in observed else None)
        folder.mkdir(parents=True, exist_ok=True)
        run_path = folder / f"{self.run_id}.jsonl"
        if self.how == BY_JOBS:  # a typed run has no note, as every run saved by plugin 0.2.0
            # The note goes first: a write that fails after it leaves no scheduled run that reads as typed.
            note_path(folder, self.run_id).write_text(
                json.dumps({"format": META_FORMAT, "recorded_with": self.how}) + "\n", encoding="utf-8")
        rec.write(run_path)
        capture = None
        if self.settings.keep_text:
            capture = folder / f"{self.run_id}.capture.jsonl"
            rec.write_capture(capture)
        return run_path, capture

    def drop(self) -> None:
        with self._lock:
            self.questions.clear()
            self.turns.clear()
