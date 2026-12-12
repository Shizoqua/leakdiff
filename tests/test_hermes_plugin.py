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


def _ask(ctx, turn, question, top_k, *, session="s1", tool="search_docs"):
    """One turn as Hermes sends it: a first request, the retrieval tool, then the request with its result."""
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


def _record(ctx, name, top_k, *, skip=()):
    assert ctx.run(f"record {name}").startswith(f"Recording {name}.")
    for n, (qid, question) in enumerate(QUESTIONS.items()):
        if qid not in skip:
            _ask(ctx, f"{name}-t{n}", question, top_k)
    return ctx.run("stop")


def test_register_declares_what_the_manifest_lists(plugin):
    manifest = (ROOT / "hermes_leakdiff" / "plugin.yaml").read_text(encoding="utf-8")
    assert set(plugin.hooks) == {"pre_api_request", "post_tool_call"}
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
    assert _record(plugin, "baseline", 2) == "Wrote run baseline: 3 of 3 questions."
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
    assert out.startswith("Wrote run wrong-tool: 3 of 3 questions.")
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
    assert out.endswith("Raw text kept: no")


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
