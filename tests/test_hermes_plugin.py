"""The Hermes Agent plugin in hermes_leakdiff/, driven the way Hermes drives it, without Hermes.

A fake context records what the plugin registers. The tests then call the hooks with the payloads
Hermes sends (pre_api_request, post_tool_call) and the /leakdiff command, using the quickstart data.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

from leakdiff.runs import load_run

ROOT = Path(__file__).resolve().parents[1]
QS = ROOT / "examples" / "quickstart"
pytestmark = pytest.mark.skipif(not (ROOT / "hermes_leakdiff").is_dir(), reason="only in a repository checkout")
QUESTIONS = json.loads((QS / "questions.json").read_text(encoding="utf-8")) if QS.is_dir() else {}


class FakeContext:
    def __init__(self, settings):
        self.settings = settings
        self.hooks, self.tools, self.commands, self.skills = {}, {}, {}, {}

    def get_config(self, key, default=None):
        return self.settings.get(key, default)

    def register_hook(self, name, callback, **_):
        self.hooks[name] = callback

    def register_tool(self, *, name, handler, **_):
        self.tools[name] = handler

    def register_command(self, name, *, handler, **_):
        self.commands[name] = handler

    def register_skill(self, name, path, **_):
        self.skills[name] = path


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    """The plugin with Hermes's working directory and data folder pointed at tmp_path."""
    work, data = tmp_path / "work", tmp_path / "data"
    work.mkdir()
    agent, runtime_cwd = types.ModuleType("agent"), types.ModuleType("agent.runtime_cwd")
    runtime_cwd.resolve_agent_cwd = lambda: str(work)
    plugins, storage = types.ModuleType("plugins"), types.ModuleType("plugins.plugin_storage")
    storage.plugin_data_dir = lambda name: (data / name).mkdir(parents=True, exist_ok=True) or data / name
    for name, module in {"agent": agent, "agent.runtime_cwd": runtime_cwd, "plugins": plugins,
                         "plugins.plugin_storage": storage}.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.syspath_prepend(str(ROOT))
    for name in [m for m in sys.modules if m == "hermes_leakdiff" or m.startswith("hermes_leakdiff.")]:
        monkeypatch.delitem(sys.modules, name)
    module = importlib.import_module("hermes_leakdiff")
    (work / "questions.json").write_text(json.dumps(QUESTIONS), encoding="utf-8")
    ctx = FakeContext({"labels": str(QS / "labels.json"), "questions": "questions.json",
                       "corpus": str(QS / "corpus"), "retrieval_tools": "search_docs"})
    module.register(ctx)
    ctx.module, ctx.data = module, data / "leakdiff"
    ctx.run = lambda args="": ctx.commands["leakdiff"](args)
    yield ctx
    module._STATE["recording"] = None


def _quickstart():
    spec = importlib.util.spec_from_file_location("qs_record_run", QS / "record_run.py")
    record_run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(record_run)  # type: ignore[union-attr]
    return record_run, record_run.load_corpus(QS / "corpus")


def _ask(ctx, turn, question, top_k, *, session="s1", tool="search_docs", finish=True):
    """One turn as Hermes sends it: a first request, the retrieval tool, the request with its result, then
    post_llm_call once the turn has ended with a reply (``finish=False``: the turn never finishes)."""
    record_run, corpus = _quickstart()
    retrieved = record_run.retrieve(question, corpus, top_k)
    passages = [corpus[s.source][s.start:s.end] for s in retrieved]
    prompt = "\n\n".join(corpus[s.source][s.start:s.end] for s in record_run.build_prompt(retrieved))
    ids = {"session_id": session, "turn_id": turn}
    first = [{"role": "user", "content": question}]
    ctx.hooks["pre_api_request"](**ids, user_message=question, request_messages=first,
                                 system_prompt="You are a support assistant.", model="test-model")
    ctx.hooks["post_tool_call"](**ids, tool_name=tool, args={"query": question},
                                result=json.dumps({"results": passages}))
    second = first + [{"role": "assistant", "content": None,
                       "tool_calls": [{"function": {"name": tool, "arguments": json.dumps({"query": question})}}]},
                      {"role": "tool", "content": [{"type": "text", "text": prompt}]}]
    ctx.hooks["pre_api_request"](**ids, user_message=question, request_messages=second,
                                 system_prompt="You are a support assistant.", model="test-model")
    if finish:
        ctx.hooks["post_llm_call"](**ids, user_message=question, assistant_response="(the answer)", model="test-model")


def _record(ctx, name, top_k, *, skip=()):
    assert ctx.run(f"record {name}").startswith(f"Recording {name}.")
    for n, (qid, question) in enumerate(QUESTIONS.items()):
        if qid not in skip:
            _ask(ctx, f"{name}-t{n}", question, top_k)
    return ctx.run("stop")


def test_register_declares_what_the_manifest_lists(plugin):
    manifest = (ROOT / "hermes_leakdiff" / "plugin.yaml").read_text(encoding="utf-8")
    assert set(plugin.hooks) == {"pre_api_request", "post_tool_call", "post_llm_call"}
    assert set(plugin.tools) == {"leakdiff_compare"}
    assert set(plugin.commands) == {"leakdiff"}
    assert plugin.skills["leakdiff"].is_file()
    for name in [*plugin.hooks, *plugin.tools]:
        assert f"  - {name}\n" in manifest
    assert '  - "leakdiff>=0.3,<0.5"\n' in manifest
    assert f"version: {plugin.module.__version__}\n" in manifest
    for key in plugin.module.DEFAULTS:
        assert f"\n  {key}:\n" in manifest


def test_more_documents_block_and_fewer_pass(plugin):
    assert _record(plugin, "baseline", 2) == "Wrote run baseline: 3 of 3 questions finished."
    _record(plugin, "four", 4)
    _record(plugin, "three", 3)
    block = json.loads(plugin.tools["leakdiff_compare"]({"baseline": "baseline", "candidate": "four"}))
    assert block["report"]["outcome"] == "block" and block["report"]["exit_code"] == 1
    assert block["headline"].startswith("BLOCK")
    assert "R02" in json.dumps(block["report"]["findings"])
    passed = plugin.run("compare baseline three")
    assert passed.startswith("PASS (retrieved and model input matched by text)"), passed
    assert passed.endswith("Exit code 0. Details: the leakdiff_compare tool.")


def test_the_run_file_holds_no_text_and_no_capture_by_default(plugin):
    _record(plugin, "baseline", 4)
    files = sorted(p.name for p in (plugin.data / "runs").iterdir())
    assert files == ["baseline.jsonl"]
    raw = (plugin.data / "runs" / "baseline.jsonl").read_text(encoding="utf-8")
    _, corpus = _quickstart()
    for text in [*QUESTIONS.values(), "You are a support assistant.", *corpus.values()]:
        for line in text.splitlines():
            if len(line.strip()) > 12:
                assert line.strip() not in raw


def test_keep_text_writes_a_capture_that_import_capture_reads(plugin, tmp_path):
    from leakdiff import load_labels, read_capture

    plugin.settings["keep_text"] = True
    message = _record(plugin, "baseline", 2)
    capture = plugin.data / "runs" / "baseline.capture.jsonl"
    assert f"Raw text kept in {capture}. It is private" in message
    rec = read_capture(capture, load_labels(QS / "labels.json"))
    assert rec.query_ids == list(QUESTIONS)
    assert "Raw text captures: 1." in plugin.run("status")
    assert plugin.run("clear baseline") == "Deleted 2 file(s)."
    assert list((plugin.data / "runs").iterdir()) == []


def test_a_question_not_asked_makes_the_comparison_incomplete(plugin):
    _record(plugin, "baseline", 2)
    message = _record(plugin, "partial", 2, skip=("Q3",))
    assert "Not asked: Q3. A comparison with this run will be INCOMPLETE." in message
    assert plugin.run("compare baseline partial").startswith("INCOMPLETE")


def test_no_corpus_with_position_labels_is_incomplete_not_pass(plugin):
    plugin.settings["corpus"] = ""
    _record(plugin, "baseline", 2)
    _record(plugin, "same", 2)
    assert plugin.run("compare baseline same").startswith("INCOMPLETE")
    assert "Corpus: not set." in plugin.run("doctor")


def test_without_retrieval_tools_only_model_input_is_observed(plugin):
    plugin.settings["retrieval_tools"] = ""
    _record(plugin, "baseline", 2)
    _record(plugin, "four", 4)
    head = plugin.run("compare baseline four")
    assert head.startswith("BLOCK (model input only, matched by text; retrieved unobserved)"), head


def test_other_turns_and_tools_are_ignored(plugin):
    plugin.run("record baseline")
    hook = plugin.hooks["pre_api_request"]
    hook(session_id="s1", turn_id="x", user_message="What is the weather?",
         request_messages=[{"role": "user", "content": "What is the weather?"}])
    _ask(plugin, "t1", QUESTIONS["Q1"], 2, tool="web_search")
    recording = plugin.module._STATE["recording"]
    assert list(recording.questions) == ["Q1"]
    assert recording.questions["Q1"].retrieved == []
    _ask(plugin, "t2", "  how LONG do refunds   take? ", 2)
    assert recording.repeated == 1
    plugin.run("clear all")


def test_a_recording_with_no_retrieval_tool_result_is_incomplete(plugin):
    # Found in a real Hermes run: a retrieval tool the agent never called gave empty retrieval, and a
    # comparison could PASS with nothing retrieved. Retrieval was not observed, so it is INCOMPLETE.
    _record(plugin, "baseline", 2)
    plugin.run("record wrong-tool")
    for n, question in enumerate(QUESTIONS.values()):
        _ask(plugin, f"t{n}", question, 4, tool="web_search")
    out = plugin.run("stop")
    assert out.startswith("Wrote run wrong-tool: 3 of 3 questions finished.")
    assert "No result from search_docs was seen, so retrieval was not observed and a comparison with this " \
        "run will be INCOMPLETE." in out
    run = load_run(plugin.data / "runs" / "wrong-tool.jsonl")
    assert {q.status for q in run.queries.values()} == {"error"}
    assert {q.error_code for q in run.queries.values()} == {"retrieval_tool_not_seen"}
    assert plugin.run("compare baseline wrong-tool").startswith("INCOMPLETE")
    assert plugin.run("compare wrong-tool baseline").startswith("INCOMPLETE")


def test_one_question_with_no_retrieval_result_still_retrieved_nothing(plugin):
    # The agent may answer one question without searching. Only a whole recording with no result is incomplete.
    assert plugin.run("record some").startswith("Recording some.")
    for n, question in enumerate(QUESTIONS.values()):
        _ask(plugin, f"t{n}", question, 2, tool="web_search" if n == 2 else "search_docs")
    out = plugin.run("stop")
    assert "No result from" not in out
    run = load_run(plugin.data / "runs" / "some.jsonl")
    assert {q.status for q in run.queries.values()} == {"ok"}
    assert "No result from" not in _record(plugin, "again", 2)


def test_hooks_do_nothing_when_not_recording_and_never_raise(plugin):
    assert plugin.hooks["pre_api_request"](session_id="s", turn_id="t", user_message=QUESTIONS["Q1"],
                                           request_messages=[]) is None
    plugin.run("record baseline")
    plugin.hooks["pre_api_request"](session_id="s", turn_id="t", user_message=QUESTIONS["Q1"],
                                    request_messages=object())
    plugin.hooks["post_tool_call"](session_id="s", turn_id="t", tool_name="search_docs", result=None)
    plugin.run("clear all")


def test_the_command_refuses_bad_names_and_states(plugin):
    assert plugin.run("") == plugin.module.COMMAND_HELP
    assert plugin.run("stop") == "Not recording."
    assert "run name" in plugin.run("record ../x")
    assert "run name" in plugin.run("record base.jsonl")
    plugin.run("record baseline")
    assert plugin.run("record other") == "Already recording baseline. Use /leakdiff stop first."
    plugin.run("stop")
    assert "is saved already" in plugin.run("record baseline")
    assert "no saved run named nope" in plugin.run("compare baseline nope")
    out = json.loads(plugin.tools["leakdiff_compare"]({"baseline": "baseline"}))
    assert "run name" in out["error"]
    assert plugin.run("clear all") == "Deleted 1 file(s)."


def test_settings_errors_are_reported(plugin, tmp_path):
    plugin.settings["questions"] = "missing.json"
    assert plugin.run("record baseline").startswith("LeakDiff plugin: questions:")
    (tmp_path / "work" / "bad.json").write_text(json.dumps({"Q9": "Who?"}), encoding="utf-8")
    plugin.settings["questions"] = "bad.json"
    assert plugin.run("doctor") == "LeakDiff plugin: questions: Q9 not in the labels"


def test_doctor_reports_the_settings(plugin):
    out = plugin.run("doctor")
    assert out.splitlines()[0].startswith("LeakDiff ") and out.splitlines()[0].endswith(": ok")
    assert "(3 questions, 2 roles)" in out and "Retrieval tools: search_docs" in out
    assert out.endswith("Raw text kept: no\nRequired stages: none\n/leakdiff run: needs Hermes Agent 1.1.0 or newer")


def test_a_missing_or_old_leakdiff_is_reported_not_raised(plugin, monkeypatch):
    monkeypatch.setitem(sys.modules, "leakdiff", None)
    assert "pip install 'leakdiff>=0.3,<0.5'" in plugin.run("doctor")
    assert "not installed" in json.loads(plugin.tools["leakdiff_compare"]({}))["error"]
    old = types.ModuleType("leakdiff")
    old.__version__ = "0.2.0"
    monkeypatch.setitem(sys.modules, "leakdiff", old)
    assert "LeakDiff 0.2.0 is too old" in plugin.run("status")


def test_texts_in_reads_the_request_shapes(plugin):
    from hermes_leakdiff.recording import texts_in

    messages = [{"role": "system", "content": "a"},
                {"role": "user", "content": [{"type": "text", "text": "b"}, {"type": "image_url", "image_url": "x"}]},
                {"type": "function_call_output", "output": "c"},
                {"role": "assistant", "tool_calls": [{"id": "z", "function": {"name": "n", "arguments": "d"}}]},
                {"type": "message", "content": [{"type": "input_text", "text": "e"}]}]
    assert texts_in(messages) == ["a", "b", "c", "d", "e"]


# --- /leakdiff run: questions asked by one-time cron jobs (Hermes Agent 1.1.0 and newer) ---------

# What Hermes 1.1.1 puts before a cron job's prompt (cron/scheduler_prompt.py), shortened.
CRON_PREAMBLE = ("[IMPORTANT: You are running as a scheduled cron job. DELIVERY: Your final response will be "
                 "automatically delivered to the user.]\n\n[CURRENT RUN TIME: Monday, 2026-12-28 00:38 UTC]\n\n")


class FakeCron:
    """ctx.cron as Hermes 1.1.1 serves it: create, get, list_jobs and remove for this plugin's jobs."""

    def __init__(self, fail_after=None, stuck=()):
        self.jobs, self.removed, self.fail_after, self.stuck = {}, [], fail_after, set(stuck)
        self.created = 0

    def create(self, schedule, prompt, name=None, deliver=None, repeat=None, paused=False, paused_reason=None, **_):
        if self.fail_after is not None and len(self.jobs) >= self.fail_after:
            raise ValueError("The cron change was refused")
        self.created += 1
        job_id = f"job{self.created}"
        self.jobs[job_id] = {"id": job_id, "name": name, "prompt": prompt, "schedule": schedule, "deliver": deliver,
                             "repeat": repeat, "state": "paused" if paused else "scheduled", "paused_reason": paused_reason}
        return dict(self.jobs[job_id])

    def resume(self, job_id):
        if job_id not in self.jobs:
            raise LookupError(job_id)
        self.jobs[job_id]["state"] = "scheduled"
        return dict(self.jobs[job_id])

    def get(self, job_id):
        return dict(self.jobs[job_id]) if job_id in self.jobs else None

    def list_jobs(self):
        return [dict(j) for j in self.jobs.values()]

    def remove(self, job_id):
        if job_id not in self.jobs:
            raise LookupError(job_id)
        if job_id in self.stuck:
            raise RuntimeError("the cron store is locked")
        self.removed.append(self.jobs.pop(job_id)["name"])


@pytest.fixture
def cron_plugin(plugin):
    plugin.cron = FakeCron()
    plugin.running = None
    plugin.current_cron_execution = lambda: plugin.running
    return plugin


def _fire(ctx, top_k, *, only=None, unfinished=(), jobs=None):
    """Hermes running each scheduled job: a new session, the cron preamble, the job's identity bound, then
    post_llm_call when the turn ends with a reply (not for a question in ``unfinished``)."""
    for job in list(jobs if jobs is not None else ctx.cron.jobs.values()):
        qid = job["name"].rsplit("-", 1)[1]
        if only is not None and qid not in only:
            continue
        if job.get("state") == "paused":
            continue  # Hermes does not run a paused job
        ctx.running = types.SimpleNamespace(job_id=job["id"], job_name=job["name"], source="builtin")
        record_run, corpus = _quickstart()
        question = CRON_PREAMBLE + job["prompt"]
        retrieved = record_run.retrieve(job["prompt"], corpus, top_k)
        passages = [corpus[s.source][s.start:s.end] for s in retrieved]
        prompt = "\n\n".join(corpus[s.source][s.start:s.end] for s in record_run.build_prompt(retrieved))
        ids = {"session_id": f"cron_{job['id']}", "turn_id": "t1"}
        ctx.hooks["pre_api_request"](**ids, user_message=question, request_messages=[{"role": "user", "content": question}],
                                     system_prompt="You are a support assistant.")
        ctx.hooks["post_tool_call"](**ids, tool_name="search_docs", args={}, result=json.dumps({"results": passages}))
        ctx.hooks["pre_api_request"](**ids, user_message=question,
                                     request_messages=[{"role": "user", "content": question},
                                                       {"role": "tool", "content": prompt}],
                                     system_prompt="You are a support assistant.")
        if qid not in unfinished:
            ctx.hooks["post_llm_call"](**ids, user_message=question, assistant_response="(the answer)")
            job["state"] = "completed"
        else:
            job["state"] = "running"
        ctx.running = None


def _run(ctx, name, top_k, **kwargs):
    started = ctx.run(f"run {name}")
    assert started.startswith(f"Recording {name} with scheduled jobs: 3 questions"), started
    _fire(ctx, top_k, **kwargs)
    return ctx.run("stop")


def test_run_needs_a_hermes_whose_plugins_can_schedule_jobs(plugin):
    assert plugin.run("run baseline").startswith("/leakdiff run needs Hermes Agent 1.1.0 or newer")
    assert plugin.module._STATE["recording"] is None


def test_run_schedules_one_job_per_question_in_file_order(cron_plugin):
    cron_plugin.run("run baseline")
    jobs = list(cron_plugin.cron.jobs.values())
    assert [j["name"] for j in jobs] == ["leakdiff-baseline-Q1", "leakdiff-baseline-Q2", "leakdiff-baseline-Q3"]
    assert [j["prompt"] for j in jobs] == list(QUESTIONS.values())
    assert {j["deliver"] for j in jobs} == {"local"} and {j["repeat"] for j in jobs} == {1}
    assert all(j["schedule"].endswith("Z") for j in jobs)


def test_jobs_are_recorded_by_identity_and_more_documents_block(cron_plugin):
    assert _run(cron_plugin, "baseline", 2) == "Wrote run baseline: 3 of 3 questions finished."
    assert cron_plugin.cron.jobs == {} and len(cron_plugin.cron.removed) == 3
    note = json.loads((cron_plugin.data / "runs" / "baseline.note.json").read_text(encoding="utf-8"))
    assert note == {"format": "hermes-leakdiff.run-note/1", "recorded_with": "run"}
    _run(cron_plugin, "more", 4)
    _run(cron_plugin, "fewer", 3)
    assert cron_plugin.run("compare baseline more").startswith("BLOCK (retrieved and model input")
    assert cron_plugin.run("compare baseline fewer").startswith("PASS (retrieved and model input")
    blocked = json.loads(cron_plugin.tools["leakdiff_compare"]({"baseline": "baseline", "candidate": "more"}))
    assert blocked["exit_code"] == 1 and "note" not in blocked


def test_a_job_run_gives_the_result_a_typed_run_gives(cron_plugin):
    _run(cron_plugin, "jobs-base", 2)
    _run(cron_plugin, "jobs-cand", 4)
    _record(cron_plugin, "typed-base", 2)
    _record(cron_plugin, "typed-cand", 4)
    by_jobs = json.loads(cron_plugin.tools["leakdiff_compare"]({"baseline": "jobs-base", "candidate": "jobs-cand"}))
    typed = json.loads(cron_plugin.tools["leakdiff_compare"]({"baseline": "typed-base", "candidate": "typed-cand"}))
    assert by_jobs["report"]["findings"] == typed["report"]["findings"]
    assert by_jobs["report"]["outcome"] == typed["report"]["outcome"] == "block"


def test_turns_outside_the_jobs_are_not_recorded_in_a_run(cron_plugin):
    cron_plugin.run("run baseline")
    _ask(cron_plugin, "typed", QUESTIONS["Q1"], 2)  # the user types a question while the jobs are due
    assert cron_plugin.run("status").startswith("Recording baseline: 0 of 3 questions finished, 0 started.")
    _fire(cron_plugin, 2, only={"Q1"})
    assert cron_plugin.run("status").splitlines()[:2] == [
        "Recording baseline: 1 of 3 questions finished, 1 started.", "Scheduled jobs: 1 completed, 2 scheduled."]


def test_stop_before_every_job_ran_removes_the_rest_and_the_run_is_incomplete(cron_plugin):
    out = _run(cron_plugin, "partial", 2, only={"Q1", "Q2"})
    assert out.splitlines()[:3] == ["Wrote run partial: 2 of 3 questions finished.",
                                    "Removed 1 scheduled job(s) that had not run yet.",
                                    "Not asked: Q3. A comparison with this run will be INCOMPLETE."]
    assert cron_plugin.cron.jobs == {}
    _run(cron_plugin, "full", 2)
    assert cron_plugin.run("compare full partial").startswith("INCOMPLETE")


def test_a_job_run_and_a_typed_run_are_not_compared(cron_plugin):
    _run(cron_plugin, "by-jobs", 2)
    _record(cron_plugin, "typed", 2)
    out = cron_plugin.run("compare typed by-jobs")
    assert out.startswith("LeakDiff plugin: typed was recorded with /leakdiff record and by-jobs with /leakdiff run.")
    assert "error" in json.loads(cron_plugin.tools["leakdiff_compare"]({"baseline": "by-jobs", "candidate": "typed"}))


def test_a_job_with_the_same_name_that_the_recording_did_not_create_is_not_recorded(cron_plugin):
    other = cron_plugin.cron.create("2026-12-28T00:00:00Z", QUESTIONS["Q1"], name="leakdiff-baseline-Q1")
    cron_plugin.run("run baseline")
    assert [j["name"] for j in cron_plugin.cron.jobs.values()].count("leakdiff-baseline-Q1") == 2
    _fire(cron_plugin, 4, jobs=[cron_plugin.cron.jobs[other["id"]]])  # the other job runs, with more documents
    assert cron_plugin.run("status").startswith("Recording baseline: 0 of 3 questions finished, 0 started.")
    _fire(cron_plugin, 2, jobs=[j for j in cron_plugin.cron.jobs.values() if j["id"] != other["id"]])
    assert cron_plugin.run("stop").startswith("Wrote run baseline: 3 of 3 questions finished.")
    assert other["id"] in cron_plugin.cron.jobs  # not ours: never removed


def test_jobs_are_created_paused_and_started_only_once_bound(cron_plugin):
    cron_plugin.run("run baseline")
    jobs = list(cron_plugin.cron.jobs.values())
    assert all(j["paused_reason"].startswith("leakdiff:") for j in jobs)
    assert {j["state"] for j in jobs} == {"scheduled"}
    assert cron_plugin.module._STATE["recording"].job_ids == [j["id"] for j in jobs]


def test_one_finished_and_one_unfinished_turn(cron_plugin):
    out = _run(cron_plugin, "partial", 2, unfinished={"Q3"})
    assert out.splitlines()[0] == "Wrote run partial: 2 of 3 questions finished."
    assert "Started but not finished: Q3." in out and "Removed 1 scheduled job(s) that had not run yet." in out
    queries = load_run(cron_plugin.data / "runs" / "partial.jsonl").queries
    assert (queries["Q1"].status, queries["Q3"].status, queries["Q3"].error_code) == ("ok", "error", "turn_not_finished")
    _run(cron_plugin, "full", 2)
    assert cron_plugin.run("compare full partial").startswith("INCOMPLETE")


def test_a_typed_turn_stopped_before_its_reply_is_not_scored(plugin):
    assert plugin.run("record typed").startswith("Recording typed.")
    for n, (qid, question) in enumerate(QUESTIONS.items()):
        _ask(plugin, f"t{n}", question, 4, finish=qid != "Q3")  # stop while Q3, the leaking one, is still running
    out = plugin.run("stop")
    assert out.splitlines()[:2] == ["Wrote run typed: 2 of 3 questions finished.",
                                    "Started but not finished: Q3. They are saved as errors, so a comparison with "
                                    "this run will be INCOMPLETE."]
    _record(plugin, "base", 2)
    assert plugin.run("compare base typed").startswith("INCOMPLETE")  # not PASS, not a partial score


def test_a_job_that_cannot_be_removed_is_reported_kept_and_retried(cron_plugin):
    cron_plugin.run("run baseline")
    stuck = cron_plugin.module._STATE["recording"].job_ids[2]
    cron_plugin.cron.stuck.add(stuck)
    out = cron_plugin.run("stop")
    assert f"Could not remove 1 scheduled job(s): {stuck}. Their IDs are kept" in out
    assert f"Scheduled jobs not yet removed: {stuck}." in cron_plugin.run("status")
    cron_plugin.cron.stuck.clear()
    assert cron_plugin.run("clear all").splitlines() == ["Removed 1 scheduled job(s) that had not run yet.",
                                                         "Deleted 2 file(s)."]
    assert cron_plugin.cron.jobs == {} and "not yet removed" not in cron_plugin.run("status")


def test_a_refused_job_schedules_nothing_and_records_nothing(cron_plugin):
    cron_plugin.cron.fail_after = 1
    out = cron_plugin.run("run baseline")
    assert out.startswith("LeakDiff plugin: the jobs could not be scheduled, so nothing is recorded")
    assert cron_plugin.cron.jobs == {} and cron_plugin.module._STATE["recording"] is None


def test_clear_drops_a_run_in_progress_and_its_jobs(cron_plugin):
    _run(cron_plugin, "kept", 2)
    cron_plugin.run("run dropped")
    assert cron_plugin.run("clear kept").splitlines() == ["Stopped recording dropped without saving.",
                                                          "Removed 3 scheduled job(s) that had not run yet.",
                                                          "Deleted 2 file(s)."]
    assert cron_plugin.cron.jobs == {}


# --- require_stages -------------------------------------------------------------------------------

def test_require_stages_makes_a_missing_stage_incomplete(plugin):
    plugin.settings["retrieval_tools"] = ""  # only the model input is observed
    _record(plugin, "baseline", 2)
    _record(plugin, "candidate", 3)
    assert plugin.run("compare baseline candidate").startswith("PASS")  # no requirement: as in 0.2.0
    plugin.settings["require_stages"] = "both"
    out = plugin.run("compare baseline candidate").splitlines()
    assert out[0] == "INCOMPLETE: required coverage is missing. The retrieved stage was not observed in both runs."
    assert out[1].startswith("LeakDiff alone said: PASS") and out[2].startswith("Exit code 2.")
    reply = json.loads(plugin.tools["leakdiff_compare"]({"baseline": "baseline", "candidate": "candidate"}))
    assert reply["exit_code"] == 2 and reply["headline"].startswith("INCOMPLETE") and reply["report"]["exit_code"] == 0
    plugin.settings["require_stages"] = "model_input"
    assert plugin.run("compare baseline candidate").startswith("PASS")


def test_require_stages_refuses_an_unknown_stage(plugin):
    _record(plugin, "baseline", 2)
    plugin.settings["require_stages"] = "answers"
    assert plugin.run("compare baseline baseline").startswith("LeakDiff plugin: require_stages must be")


def test_a_failed_run_file_write_keeps_the_recording_and_its_job_ids(cron_plugin):
    cron_plugin.run("run baseline")
    _fire(cron_plugin, 2)
    job_ids = cron_plugin.module._STATE["recording"].job_ids
    runs = cron_plugin.data / "runs"
    runs.parent.mkdir(parents=True, exist_ok=True)
    runs.write_text("not a folder", encoding="utf-8")  # the run file cannot be written
    out = cron_plugin.run("stop")
    assert out.startswith("LeakDiff plugin: the run file could not be written, so nothing was saved")
    assert "The recording of baseline is still on, with its scheduled jobs." in out
    assert cron_plugin.module._STATE["recording"].job_ids == job_ids and set(job_ids) <= set(cron_plugin.cron.jobs)
    runs.unlink()  # the problem is fixed: stop again
    assert cron_plugin.run("stop").startswith("Wrote run baseline: 3 of 3 questions finished.")
    assert cron_plugin.cron.jobs == {} and (runs / "baseline.note.json").is_file()
