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

__version__ = "0.3.2"

PLUGIN_ID = "leakdiff"
NEEDS = "leakdiff>=0.3,<0.5"
DEFAULTS: dict[str, Any] = {
    "labels": "leakdiff/labels.json",
    "questions": "leakdiff/questions.json",
    "corpus": "",
    "retrieval_tools": "",
    "keep_text": False,
    "require_stages": "",
}
STAGES = ("retrieved", "model_input")
STAGE_NAMES = {"retrieved": "retrieved", "model_input": "model input"}
JOB_DELAY_SECONDS = 5  # the jobs of /leakdiff run are due this long after the command
_SKILL_MD = Path(__file__).parent / "skills" / "leakdiff" / "SKILL.md"
_STATE: dict[str, Any] = {"recording": None, "ctx": None}
_STATE_LOCK = threading.Lock()

COMMAND_HELP = """/leakdiff record <name>: start recording a run of the questions in the questions file
/leakdiff run <name>: record a run by asking each question in a new session, as a scheduled job (Hermes 1.1.0+)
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


def _required_stages(ctx: Any) -> tuple[str, ...]:
    """The stages both runs must observe. Empty: none, as in 0.2.0."""
    from .recording import SettingsError

    raw = _setting(ctx, "require_stages").lower().replace(" ", "")
    if raw in ("", "none"):
        return ()
    stages = ("retrieved", "model_input") if raw == "both" else tuple(s for s in raw.split(",") if s)
    if not stages or any(s not in STAGES for s in stages):
        raise SettingsError("require_stages must be empty, none, both, or retrieved and model_input "
                            "separated by commas")
    return stages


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

def _cron_job_id() -> str | None:
    """The ID of the cron job whose run is executing now, or None (Hermes 1.1.0 and newer)."""
    current = getattr(_STATE["ctx"], "current_cron_execution", None)
    execution = current() if callable(current) else None
    job_id = getattr(execution, "job_id", None)
    return job_id if isinstance(job_id, str) and job_id else None


def _on_request(**kwargs: Any) -> None:
    recording = _STATE["recording"]
    if recording is None:
        return
    try:
        recording.on_request(session_id=kwargs.get("session_id"), turn_id=kwargs.get("turn_id"),
                             user_message=kwargs.get("user_message"),
                             request_messages=kwargs.get("request_messages"),
                             system_prompt=kwargs.get("system_prompt"),
                             cron_job=_cron_job_id() if recording.jobs is not None else None)
    except Exception:
        logger.debug("leakdiff: request not recorded", exc_info=True)


def _on_turn_finished(**kwargs: Any) -> None:
    """``post_llm_call``: Hermes calls it once a turn ends with a reply and was not interrupted."""
    recording = _STATE["recording"]
    if recording is None:
        return
    try:
        recording.on_turn_finished(session_id=kwargs.get("session_id"), turn_id=kwargs.get("turn_id"))
    except Exception:
        logger.debug("leakdiff: finished turn not noted", exc_info=True)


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

    from .recording import BY_JOBS, SettingsError, recorded_with

    settings = _settings(ctx)
    required = _required_stages(ctx)
    paths = _run_path(baseline), _run_path(candidate)
    ways = recorded_with(_runs_dir(), baseline), recorded_with(_runs_dir(), candidate)
    if ways[0] != ways[1]:
        made = ["/leakdiff run" if how == BY_JOBS else "/leakdiff record" for how in ways]
        raise SettingsError(f"{baseline} was recorded with {made[0]} and {candidate} with {made[1]}. "
                            "Hermes sends different text to the model in a scheduled job, so they can't be compared. "
                            "Record both runs the same way.")
    return compare_files(*paths, settings.labels), required


def missing_stages(report: dict[str, Any], required: tuple[str, ...]) -> list[str]:
    """Required stages that were not compared in both runs. They make a PASS or a BLOCK INCOMPLETE."""
    return [s for s in required if s not in report.get("stages_compared", [])]


def result_lines(report: dict[str, Any], required: tuple[str, ...]) -> tuple[str, int, str | None]:
    """The result, the exit code and, when required coverage is missing, why it is INCOMPLETE."""
    from leakdiff import headline

    missing = missing_stages(report, required)
    if missing and report["outcome"] != "incomplete":
        names = " and ".join(STAGE_NAMES[s] for s in missing)
        return (f"INCOMPLETE: required coverage is missing. The {names} stage was not observed in both runs.",
                2, f"LeakDiff alone said: {headline(report)}")
    return headline(report), report["exit_code"], None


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


def _job_name(run_id: str, qid: str) -> str:
    return f"leakdiff-{run_id}-{qid}"


def _leftovers_path() -> Path:
    return _runs_dir().parent / "jobs-to-remove.json"


def _leftover_jobs() -> list[str]:
    """IDs of this plugin's cron jobs that an earlier removal could not remove."""
    try:
        ids = json.loads(_leftovers_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(i) for i in ids] if isinstance(ids, list) else []


def _keep_leftovers(ids: list[str]) -> None:
    path = _leftovers_path()
    if ids:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(sorted(set(ids))) + "\n", encoding="utf-8")
    elif path.exists():
        path.unlink()


def _remove_jobs(ctx: Any, job_ids: list[str]) -> tuple[int, list[str]]:
    """Remove these cron jobs of this plugin. Returns how many had not run yet, and the IDs that could not
    be removed. Those IDs are kept, so the next /leakdiff stop, clear or run tries again."""
    cron = getattr(ctx, "cron", None)
    not_run, failed = 0, []
    for job_id in dict.fromkeys([*job_ids, *_leftover_jobs()]):
        if cron is None:
            failed.append(job_id)
            continue
        try:
            job = cron.get(job_id)
            if job is None:  # already gone: nothing to remove
                continue
            if job.get("state") not in ("completed", "error"):
                not_run += 1
            cron.remove(job_id)
        except Exception:
            logger.debug("leakdiff: cron job %s not removed", job_id, exc_info=True)
            failed.append(job_id)
    _keep_leftovers(failed)
    return not_run, failed


def _removal_lines(not_run: int, failed: list[str]) -> list[str]:
    lines = [f"Removed {not_run} scheduled job(s) that had not run yet."] if not_run else []
    if failed:
        lines.append(f"Could not remove {len(failed)} scheduled job(s): {', '.join(failed)}. Their IDs are kept, "
                     "and /leakdiff clear, stop or run tries again. You can also remove them with hermes cron.")
    return lines


def _run(ctx: Any, name: str) -> str:
    """Record a run by asking each question as a one-time cron job, each in a new session."""
    from datetime import datetime, timedelta, timezone

    from .recording import Recording, check_run_id

    cron = getattr(ctx, "cron", None)
    if cron is None:
        return ("/leakdiff run needs Hermes Agent 1.1.0 or newer, whose plugins can schedule jobs. "
                "Use /leakdiff record and ask the questions yourself.")
    check_run_id(name)
    settings = _settings(ctx)
    settings.load()
    questions = settings.question_text()
    with _STATE_LOCK:
        if _STATE["recording"] is not None:
            return f"Already recording {_STATE['recording'].run_id}. Use /leakdiff stop first."
        if (_runs_dir() / f"{name}.jsonl").exists():
            return f"A run named {name} is saved already. Pick another name or clear it."
        recording = Recording(name, settings, by_jobs=True)
        _STATE["recording"] = recording
    lines = _removal_lines(*_remove_jobs(ctx, []))  # jobs an earlier removal left behind
    # Jobs are created paused and bound to the recording by the ID scheduling returns, then started.
    # So no job can run before the recording knows it, and a job of another name or owner never counts.
    when = (datetime.now(timezone.utc) + timedelta(seconds=JOB_DELAY_SECONDS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        for qid, question in questions.items():
            job = cron.create(when, question, name=_job_name(name, qid), deliver="local", repeat=1,
                              paused=True, paused_reason="leakdiff: binding the job to the recording")
            recording.add_job(str(job["id"]), qid)
        for job_id in recording.job_ids:
            cron.resume(job_id)
    except Exception as err:
        not_run, failed = _remove_jobs(ctx, recording.job_ids)
        with _STATE_LOCK:
            recording.drop()
            _STATE["recording"] = None
        return "\n".join([f"LeakDiff plugin: the jobs could not be scheduled, so nothing is recorded: {err}",
                          *_removal_lines(0, failed)])
    return "\n".join([*lines,
        f"Recording {name} with scheduled jobs: {len(questions)} questions, each asked once in a new session. "
        "Hermes's scheduler runs them about a minute from now, while Hermes's gateway is running. "
        "/leakdiff status shows how many have finished. When all have, /leakdiff stop. A question that has "
        "not finished by then is saved as an error, and a comparison with the run is INCOMPLETE. "
        "Compare this run only with another run made with /leakdiff run."])


def _stop(ctx: Any = None) -> str:
    with _STATE_LOCK:
        recording = _STATE["recording"]
        if recording is None:
            return "Not recording."
        seen, missing, not_seen = len(recording.questions), recording.missing(), recording.retrieval_not_seen()
        unfinished = recording.unfinished()
        try:
            run_path, capture = recording.write(_runs_dir())
        except Exception as err:
            # Keep the recording, with its job IDs, so nothing is lost: /leakdiff stop can be run again
            # once the problem is fixed, and /leakdiff clear still finds and removes the jobs.
            logger.debug("leakdiff: run file not written", exc_info=True)
            return (f"LeakDiff plugin: the run file could not be written, so nothing was saved: {err}. "
                    f"The recording of {recording.run_id} is still on, with its scheduled jobs. Fix the problem "
                    "and run /leakdiff stop again, or /leakdiff clear to drop it and remove its jobs.")
        recording.drop()
        _STATE["recording"] = None
    removal = _remove_jobs(ctx, recording.job_ids) if recording.jobs is not None else (0, [])
    lines = [f"Wrote run {recording.run_id}: {seen - len(unfinished)} of {len(recording.by_text)} questions "
             "finished."]
    lines += _removal_lines(*removal)
    if unfinished:
        lines.append(f"Started but not finished: {', '.join(unfinished)}. They are saved as errors, so a "
                     "comparison with this run will be INCOMPLETE.")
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


def _status(ctx: Any = None) -> str:
    recording = _STATE["recording"]
    lines = [f"Recording {recording.run_id}: {recording.finished_count()} of {len(recording.by_text)} questions "
             f"finished, {len(recording.questions)} started." if recording else "Not recording."]
    if recording is not None and recording.job_ids and getattr(ctx, "cron", None) is not None:
        states: dict[str, int] = {}
        for job_id in recording.job_ids:
            try:
                job = ctx.cron.get(job_id)
            except Exception:
                job = None
            state = str(job.get("state")) if job else "gone"
            states[state] = states.get(state, 0) + 1
        lines.append("Scheduled jobs: " + ", ".join(f"{n} {s}" for s, n in sorted(states.items())) + ".")
    folder = _runs_dir()
    runs = sorted(p.name[:-6] for p in folder.glob("*.jsonl") if not p.name.endswith(".capture.jsonl")) \
        if folder.is_dir() else []
    lines.append(f"Saved runs: {', '.join(runs)}" if runs else "No saved runs.")
    captures = sorted(folder.glob("*.capture.jsonl")) if folder.is_dir() else []
    if captures:
        lines.append(f"Raw text captures: {len(captures)}. /leakdiff clear <name> deletes them with the run.")
    leftovers = _leftover_jobs()
    if leftovers:
        lines.append(f"Scheduled jobs not yet removed: {', '.join(leftovers)}. /leakdiff clear tries again.")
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
    required = _required_stages(ctx)
    lines.append(f"Required stages: {', '.join(STAGE_NAMES[s] for s in required) if required else 'none'}")
    lines.append("/leakdiff run: " + ("available" if getattr(ctx, "cron", None) is not None else
                                      "needs Hermes Agent 1.1.0 or newer"))
    return "\n".join(lines)


def _clear(name: str, ctx: Any = None) -> str:
    from .recording import check_run_id, note_path

    if name != "all":
        check_run_id(name)
    with _STATE_LOCK:
        dropped = _STATE["recording"]
        if dropped is not None:
            dropped.drop()
            _STATE["recording"] = None
    removal = _remove_jobs(ctx, dropped.job_ids if dropped is not None else [])
    folder = _runs_dir()
    if name == "all":
        targets = sorted([*folder.glob("*.jsonl"), *folder.glob("*.note.json")]) if folder.is_dir() else []
    else:
        targets = [p for p in (folder / f"{name}.jsonl", folder / f"{name}.capture.jsonl", note_path(folder, name))
                   if p.is_file()]
    for path in targets:
        path.unlink()
    lines = [f"Stopped recording {dropped.run_id} without saving."] if dropped else []
    lines += _removal_lines(*removal)
    lines.append(f"Deleted {len(targets)} file(s).")
    return "\n".join(lines)


def _command(ctx: Any, raw_args: str) -> str:
    """``/leakdiff``: record, compare and upkeep, without asking the model."""
    words = (raw_args or "").split()
    action, rest = (words[0].lower() if words else ""), words[1:]
    if problem := _leakdiff_problem():
        return f"LeakDiff plugin: {problem}"
    from leakdiff import InputError

    from .recording import SettingsError

    try:
        if action == "record" and len(rest) == 1:
            return _record(ctx, rest[0])
        if action == "run" and len(rest) == 1:
            return _run(ctx, rest[0])
        if action == "stop" and not rest:
            return _stop(ctx)
        if action == "compare" and len(rest) == 2:
            report, required = compare_runs(ctx, rest[0], rest[1])
            result, code, note = result_lines(report, required)
            return "\n".join([result, *([note] if note else []),
                              f"Exit code {code}. Details: the leakdiff_compare tool."])
        if action == "status" and not rest:
            return _status(ctx)
        if action == "doctor" and not rest:
            return _doctor(ctx)
        if action == "clear" and len(rest) == 1:
            return _clear(rest[0], ctx)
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
        from leakdiff import InputError

        from .recording import SettingsError

        args = args or {}
        try:
            report, required = compare_runs(ctx, str(args.get("baseline", "")), str(args.get("candidate", "")))
        except (SettingsError, InputError, OSError, ValueError) as err:
            return json.dumps({"error": str(err)})
        result, code, note = result_lines(report, required)
        reply = {"headline": result, "exit_code": code, "report": report}
        if note:
            reply["note"] = note
        return json.dumps(reply, ensure_ascii=False)

    return handler


def _register_skill(ctx: Any) -> None:
    if not hasattr(ctx, "register_skill") or not _SKILL_MD.is_file():
        return
    try:
        ctx.register_skill("leakdiff", _SKILL_MD, description="When and how to check a change with LeakDiff")
    except Exception:  # a skill must never take the rest down
        logger.debug("leakdiff skill not registered", exc_info=True)


def register(ctx: Any) -> None:
    _STATE["ctx"] = ctx
    ctx.register_hook("pre_api_request", _on_request)
    ctx.register_hook("post_tool_call", _on_tool_result)
    ctx.register_hook("post_llm_call", _on_turn_finished)
    ctx.register_tool(name="leakdiff_compare", toolset="leakdiff", schema=TOOL_SCHEMA, handler=_tool(ctx),
                      description="Compare two recorded runs with LeakDiff", emoji="🔍")
    if hasattr(ctx, "register_command"):
        ctx.register_command("leakdiff", handler=lambda raw_args="": _command(ctx, raw_args),
                             description="Record runs and compare them with LeakDiff",
                             args_hint="[record <name>|run <name>|stop|compare <baseline> <candidate>|status|doctor|clear]")
    _register_skill(ctx)
