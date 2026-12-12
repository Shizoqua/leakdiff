"""LeakDiff for Hermes Agent: record what the agent retrieved and sent to its model, and compare runs.

Hermes wiring only. The recording logic is in ``recording`` and the comparison is LeakDiff's own.
The hooks only observe: they never change a request or a tool result, and they never block.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

__version__ = "0.2.0"

PLUGIN_ID = "leakdiff"
NEEDS = "leakdiff>=0.3,<0.5"
DEFAULTS: dict[str, Any] = {
    "labels": "leakdiff/labels.json",
    "questions": "leakdiff/questions.json",
    "corpus": "",
    "retrieval_tools": "",
    "keep_text": False,
}
_SKILL_MD = Path(__file__).parent / "skills" / "leakdiff" / "SKILL.md"
_STATE: dict[str, Any] = {"recording": None}
_STATE_LOCK = threading.Lock()

COMMAND_HELP = """/leakdiff record <name>: start recording a run of the questions in the questions file
/leakdiff stop: stop, match against the labels and write the run file
/leakdiff compare <baseline> <candidate>: compare two saved runs
/leakdiff status: the recording and the saved runs
/leakdiff doctor: check LeakDiff and the settings
/leakdiff clear <name|all>: stop any recording without saving and delete saved runs"""


def _leakdiff_problem() -> str | None:
    """Why the LeakDiff package cannot be used, or None."""
    try:
        import leakdiff
    except ImportError:
        return f"the LeakDiff package is not installed for this Python. Install it with: pip install '{NEEDS}'"
    if not hasattr(leakdiff, "Recorder"):
        return f"LeakDiff {leakdiff.__version__} is too old for this plugin. Install: pip install '{NEEDS}'"
    return None


def _setting(ctx: Any, key: str) -> Any:
    default = DEFAULTS[key]
    value = ctx.get_config(key, default=default)
    if isinstance(default, bool):
        if isinstance(value, str):
            return value.strip().lower() not in ("false", "no", "off", "0", "")
        return default if value is None else bool(value)
    return str(value if value is not None else "").strip()


def _resolve(raw: str) -> Path:
    from agent.runtime_cwd import resolve_agent_cwd

    path = Path(raw).expanduser()
    return (path if path.is_absolute() else Path(resolve_agent_cwd()) / path).resolve()


def _settings(ctx: Any):
    from .recording import Settings

    corpus = _setting(ctx, "corpus")
    tools = tuple(t.strip() for t in _setting(ctx, "retrieval_tools").split(",") if t.strip())
    return Settings(labels=_resolve(_setting(ctx, "labels")), questions=_resolve(_setting(ctx, "questions")),
                    corpus=_resolve(corpus) if corpus else None, retrieval_tools=tools,
                    keep_text=_setting(ctx, "keep_text"))


def _runs_dir() -> Path:
    from plugins.plugin_storage import plugin_data_dir

    return Path(plugin_data_dir(PLUGIN_ID)) / "runs"


# --- hooks: observe only, never raise -------------------------------------------------------------

def _on_request(**kwargs: Any) -> None:
    recording = _STATE["recording"]
    if recording is None:
        return
    try:
        recording.on_request(session_id=kwargs.get("session_id"), turn_id=kwargs.get("turn_id"),
                             user_message=kwargs.get("user_message"),
                             request_messages=kwargs.get("request_messages"),
                             system_prompt=kwargs.get("system_prompt"))
    except Exception:
        logger.debug("leakdiff: request not recorded", exc_info=True)


def _on_tool_result(**kwargs: Any) -> None:
    recording = _STATE["recording"]
    if recording is None:
        return
    try:
        recording.on_tool_result(session_id=kwargs.get("session_id"), turn_id=kwargs.get("turn_id"),
                                 tool_name=kwargs.get("tool_name"), result=kwargs.get("result"))
    except Exception:
        logger.debug("leakdiff: tool result not recorded", exc_info=True)


# --- the work behind the command and the tool ------------------------------------------------------

def _run_path(name: str) -> Path:
    from .recording import check_run_id

    path = _runs_dir() / f"{check_run_id(name)}.jsonl"
    if not path.is_file():
        raise FileNotFoundError(f"no saved run named {name}. /leakdiff status lists them")
    return path


def compare_runs(ctx: Any, baseline: str, candidate: str) -> dict[str, Any]:
    from leakdiff import compare_files

    settings = _settings(ctx)
    return compare_files(_run_path(baseline), _run_path(candidate), settings.labels)


def _record(ctx: Any, name: str) -> str:
    from .recording import Recording

    with _STATE_LOCK:
        if _STATE["recording"] is not None:
            return f"Already recording {_STATE['recording'].run_id}. Use /leakdiff stop first."
        recording = Recording(name, _settings(ctx))
        if (_runs_dir() / f"{recording.run_id}.jsonl").exists():
            return f"A run named {recording.run_id} is saved already. Pick another name or clear it."
        _STATE["recording"] = recording
    tools = ", ".join(recording.settings.retrieval_tools) or "none set, so retrieval is not observed"
    return (f"Recording {recording.run_id}. Ask the {len(recording.by_text)} questions from the questions "
            f"file, then /leakdiff stop. Retrieval tools: {tools}.")


def _stop() -> str:
    with _STATE_LOCK:
        recording = _STATE["recording"]
        if recording is None:
            return "Not recording."
        seen, missing, not_seen = len(recording.questions), recording.missing(), recording.retrieval_not_seen()
        try:
            run_path, capture = recording.write(_runs_dir())
        finally:
            recording.drop()
            _STATE["recording"] = None
    lines = [f"Wrote run {recording.run_id}: {seen} of {len(recording.by_text)} questions."]
    if missing:
        lines.append(f"Not asked: {', '.join(missing)}. A comparison with this run will be INCOMPLETE.")
    if recording.repeated:
        lines.append(f"{recording.repeated} repeated question(s) were left out; the first answer counts.")
    if not_seen:
        lines.append(f"No result from {', '.join(recording.settings.retrieval_tools)} was seen, so retrieval was "
                     "not observed and a comparison with this run will be INCOMPLETE. If the agent searches with "
                     "another tool, add its name to retrieval_tools. To record the model input only, leave "
                     "retrieval_tools empty.")
    if capture:
        lines.append(f"Raw text kept in {capture}. It is private: delete it once you no longer need it.")
    return "\n".join(lines)


def _status() -> str:
    recording = _STATE["recording"]
    lines = [f"Recording {recording.run_id}: {len(recording.questions)} of {len(recording.by_text)} questions "
             "seen." if recording else "Not recording."]
    folder = _runs_dir()
    runs = sorted(p.name[:-6] for p in folder.glob("*.jsonl") if not p.name.endswith(".capture.jsonl")) \
        if folder.is_dir() else []
    lines.append(f"Saved runs: {', '.join(runs)}" if runs else "No saved runs.")
    captures = sorted(folder.glob("*.capture.jsonl")) if folder.is_dir() else []
    if captures:
        lines.append(f"Raw text captures: {len(captures)}. /leakdiff clear <name> deletes them with the run.")
    return "\n".join(lines)


def _doctor(ctx: Any) -> str:
    import leakdiff

    lines = [f"LeakDiff {leakdiff.__version__}: ok"]
    settings = _settings(ctx)
    labels, corpus, by_text = settings.load()
    lines.append(f"Labels: {settings.labels} ({len(labels.tasks)} questions, {len(labels.roles)} roles)")
    lines.append(f"Questions: {settings.questions} ({len(by_text)})")
    if corpus is None:
        lines.append("Corpus: not set. Position labels cannot be looked for in text, so they give INCOMPLETE.")
    else:
        lines.append(f"Corpus: {settings.corpus} ({len(corpus)} files)")
    lines.append(f"Retrieval tools: {', '.join(settings.retrieval_tools) or 'not set; retrieval is unobserved'}")
    lines.append(f"Raw text kept: {'yes' if settings.keep_text else 'no'}")
    return "\n".join(lines)


def _clear(name: str) -> str:
    from .recording import check_run_id

    with _STATE_LOCK:
        dropped = _STATE["recording"]
        if dropped is not None:
            dropped.drop()
            _STATE["recording"] = None
    folder = _runs_dir()
    if name == "all":
        targets = sorted(folder.glob("*.jsonl")) if folder.is_dir() else []
    else:
        check_run_id(name)
        targets = [p for p in (folder / f"{name}.jsonl", folder / f"{name}.capture.jsonl") if p.is_file()]
    for path in targets:
        path.unlink()
    lines = [f"Stopped recording {dropped.run_id} without saving."] if dropped else []
    lines.append(f"Deleted {len(targets)} file(s).")
    return "\n".join(lines)


def _command(ctx: Any, raw_args: str) -> str:
    """``/leakdiff``: record, compare and upkeep, without asking the model."""
    words = (raw_args or "").split()
    action, rest = (words[0].lower() if words else ""), words[1:]
    if problem := _leakdiff_problem():
        return f"LeakDiff plugin: {problem}"
    from leakdiff import InputError, headline

    from .recording import SettingsError

    try:
        if action == "record" and len(rest) == 1:
            return _record(ctx, rest[0])
        if action == "stop" and not rest:
            return _stop()
        if action == "compare" and len(rest) == 2:
            report = compare_runs(ctx, rest[0], rest[1])
            return f"{headline(report)}\nExit code {report['exit_code']}. Details: the leakdiff_compare tool."
        if action == "status" and not rest:
            return _status()
        if action == "doctor" and not rest:
            return _doctor(ctx)
        if action == "clear" and len(rest) == 1:
            return _clear(rest[0])
    except (SettingsError, InputError, OSError, ValueError) as err:
        return f"LeakDiff plugin: {err}"
    return COMMAND_HELP


TOOL_SCHEMA: dict[str, Any] = {
    "name": "leakdiff_compare",
    "description": (
        "Compare two runs saved by /leakdiff record and stop, a baseline and a candidate, with LeakDiff. "
        "Returns the LeakDiff report: PASS, BLOCK or INCOMPLETE, the exit code, and the findings by "
        "question, record and stage. The report holds IDs, counts and hashes, never record values or "
        "retrieved text. Use it when the user asks whether a change exposed records a role must not see, "
        "or lost the evidence a question needs."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "baseline": {"type": "string", "description": "Name of the saved baseline run"},
            "candidate": {"type": "string", "description": "Name of the saved candidate run"},
        },
        "required": ["baseline", "candidate"],
    },
}


def _tool(ctx: Any):
    def handler(args: dict[str, Any], **_kwargs: Any) -> str:
        if problem := _leakdiff_problem():
            return json.dumps({"error": problem})
        from leakdiff import InputError, headline

        from .recording import SettingsError

        args = args or {}
        try:
            report = compare_runs(ctx, str(args.get("baseline", "")), str(args.get("candidate", "")))
        except (SettingsError, InputError, OSError, ValueError) as err:
            return json.dumps({"error": str(err)})
        return json.dumps({"headline": headline(report), "report": report}, ensure_ascii=False)

    return handler


def _register_skill(ctx: Any) -> None:
    if not hasattr(ctx, "register_skill") or not _SKILL_MD.is_file():
        return
    try:
        ctx.register_skill("leakdiff", _SKILL_MD, description="When and how to check a change with LeakDiff")
    except Exception:  # a skill must never take the rest down
        logger.debug("leakdiff skill not registered", exc_info=True)


def register(ctx: Any) -> None:
    ctx.register_hook("pre_api_request", _on_request)
    ctx.register_hook("post_tool_call", _on_tool_result)
    ctx.register_tool(name="leakdiff_compare", toolset="leakdiff", schema=TOOL_SCHEMA, handler=_tool(ctx),
                      description="Compare two recorded runs with LeakDiff", emoji="🔍")
    if hasattr(ctx, "register_command"):
        ctx.register_command("leakdiff", handler=lambda raw_args="": _command(ctx, raw_args),
                             description="Record runs and compare them with LeakDiff",
                             args_hint="[record <name>|stop|compare <baseline> <candidate>|status|doctor|clear]")
    _register_skill(ctx)
