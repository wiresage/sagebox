"""The wire form of an agent run: AG-UI event names and ordering."""

from __future__ import annotations

import json

from sagebox.agent.events import Custom, RunFailed, TextDelta, TextDone, ToolFinished, ToolStarted, WireEncoder, dump


def run(*events: object) -> list[dict[str, object]]:
    encoder = WireEncoder("chat1", "run1")
    out = list(encoder.started())
    for event in events:
        out += encoder.encode(event)  # type: ignore[arg-type]
    out += encoder.finished()
    return [json.loads(dump(e)) for e in out]


def types(frames: list[dict[str, object]]) -> list[object]:
    return [f["type"] for f in frames]


def test_a_streamed_message_is_started_filled_and_closed() -> None:
    frames = run(TextDelta("m1", "Hello "), TextDelta("m1", "there"), TextDone("m1", "Hello there"))
    assert types(frames) == [
        "RUN_STARTED",
        "TEXT_MESSAGE_START",
        "TEXT_MESSAGE_CONTENT",
        "TEXT_MESSAGE_CONTENT",
        "TEXT_MESSAGE_END",
        "RUN_FINISHED",
    ]
    assert frames[0] == {"type": "RUN_STARTED", "threadId": "chat1", "runId": "run1", "timestamp": frames[0]["timestamp"]}
    assert [f.get("delta") for f in frames if f["type"] == "TEXT_MESSAGE_CONTENT"] == ["Hello ", "there"]


def test_a_message_without_deltas_still_arrives_whole() -> None:
    frames = run(TextDone("m1", "All at once"))
    assert types(frames) == ["RUN_STARTED", "TEXT_MESSAGE_START", "TEXT_MESSAGE_CONTENT", "TEXT_MESSAGE_END", "RUN_FINISHED"]
    assert frames[2]["delta"] == "All at once"


def test_an_empty_final_message_is_closed_without_content() -> None:
    assert types(run(TextDone("m1", ""))) == ["RUN_STARTED", "TEXT_MESSAGE_START", "TEXT_MESSAGE_END", "RUN_FINISHED"]


def test_a_tool_call_has_start_args_end_and_result() -> None:
    frames = run(ToolStarted("c1", "read_menu", {"menu": "/ip/address"}), ToolFinished("c1", "read_menu", True, "[]"))
    assert types(frames)[1:-1] == ["TOOL_CALL_START", "TOOL_CALL_ARGS", "TOOL_CALL_END", "TOOL_CALL_RESULT"]
    assert frames[1]["toolCallName"] == "read_menu"
    assert json.loads(str(frames[2]["delta"])) == {"menu": "/ip/address"}
    assert frames[4]["content"] == "[]"
    assert frames[4]["toolCallId"] == "c1"


def test_a_failure_closes_open_messages_and_is_the_last_word() -> None:
    frames = run(TextDelta("m1", "Half an ans"), RunFailed("The model service said no.", "rate_limit"))
    assert types(frames) == ["RUN_STARTED", "TEXT_MESSAGE_START", "TEXT_MESSAGE_CONTENT", "TEXT_MESSAGE_END", "RUN_ERROR"]
    assert frames[-1]["message"] == "The model service said no."
    assert frames[-1]["code"] == "rate_limit"


def test_unfinished_messages_are_closed_when_the_run_ends() -> None:
    assert types(run(TextDelta("m1", "x")))[-2:] == ["TEXT_MESSAGE_END", "RUN_FINISHED"]


def test_sagebox_events_travel_as_custom_events() -> None:
    frames = run(Custom("sagebox.status", {"text": "Starting"}))
    assert frames[1] == {"type": "CUSTOM", "name": "sagebox.status", "value": {"text": "Starting"}}
