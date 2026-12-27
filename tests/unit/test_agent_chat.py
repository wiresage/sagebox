"""The chat service: storage, streaming, redaction, readiness and busy handling, with a scripted runtime and no model."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Sequence
from typing import Any

import pytest

from sagebox.agent.chat import ChatBusy, ChatNotFound, ChatService
from sagebox.agent.events import dump
from sagebox.agent.runtime import Call, Fail, RunRequest, Say, ScriptedRuntime, Step
from sagebox.agent.service import AgentService, build_agent_service
from sagebox.state import AppState, build_state


class Setup:
    def __init__(self, script: Any) -> None:
        self.state: AppState = build_state(demo=True)
        self.runtime = ScriptedRuntime(script)
        self.agent: AgentService = build_agent_service(self.state, runtime=self.runtime)
        self.chats: ChatService = self.agent.chats
        self.agent.config.set_secret("openai", "sk-test")
        self.agent.config.set_active("openai")

    async def say(self, chat_id: str, text: str, router_id: str | None = None) -> list[dict[str, Any]]:
        return [json.loads(dump(e)) async for e in self.chats.run(chat_id, text, router_id)]


def script_of(*steps: Step) -> Any:
    def script(_request: RunRequest) -> Sequence[Step]:
        return steps

    return script


def kinds(frames: list[dict[str, Any]]) -> list[str]:
    return [f["type"] for f in frames]


async def test_a_run_streams_ag_ui_events_and_stores_the_conversation() -> None:
    setup = Setup(script_of(Say("Two routers."), Call("list_routers"), Say("Done.")))
    chat = setup.chats.create()
    frames = await setup.say(chat["id"], "What routers do I have?")
    assert kinds(frames)[0] == "RUN_STARTED" and kinds(frames)[-1] == "RUN_FINISHED"
    assert "TOOL_CALL_START" in kinds(frames) and "TOOL_CALL_RESULT" in kinds(frames)
    result = next(f for f in frames if f["type"] == "TOOL_CALL_RESULT")
    assert "demo-edge" in result["content"]

    stored = setup.chats.get(chat["id"])
    assert [(m["role"], m["content"][:12]) for m in stored["messages"]] == [
        ("user", "What routers"),
        ("assistant", "Two routers."),
        ("tool", '[{"title":"d'),
        ("assistant", "Done."),
    ]
    tool_message = stored["messages"][2]
    assert tool_message["tool_name"] == "list_routers" and tool_message["payload"]["ok"] is True
    assert stored["title"] == "What routers do I have?"
    assert (stored["provider"], stored["model"]) == ("openai", "")


async def test_a_refused_key_gets_the_advice_of_its_provider() -> None:
    setup = Setup(script_of(Fail("The model service refused the request (HTTP 401).", "authorization")))
    chat = setup.chats.create()
    frames = await setup.say(chat["id"], "hello")
    error = next(f for f in frames if f["type"] == "RUN_ERROR")
    assert "HTTP 401" in error["message"] and "API key is valid" in error["message"]
    assert "API key is valid" in setup.chats.get(chat["id"])["messages"][-1]["content"]  # stored with the advice

    plain = Setup(script_of(Fail("The agent stopped: boom", "run_failed")))
    other = plain.chats.create()
    unchanged = next(f for f in await plain.say(other["id"], "hello") if f["type"] == "RUN_ERROR")
    assert unchanged["message"] == "The agent stopped: boom"


async def test_the_runtime_gets_the_tools_history_and_the_router_in_view() -> None:
    setup = Setup(script_of(Say("Hello there.")))
    chat = setup.chats.create()
    await setup.say(chat["id"], "hello")
    await setup.say(chat["id"], "and now?", router_id=setup.state.inventory.find("demo-edge").id)
    first, second = setup.runtime.requests
    assert first.history == [] and first.prompt == "hello"
    assert second.history == [("user", "hello"), ("assistant", "Hello there.")]
    assert second.prompt.startswith('[SageBox context: the person has the router "demo-edge" open.]')
    assert second.prompt.endswith("and now?")
    assert {t.name for t in second.tools} >= {"list_routers", "read_menu", "validate_routeros"}
    assert second.provider.provider is not None and second.provider.provider["api_key"] == "sk-test"
    assert "SageBox assistant" in second.system_prompt


async def test_secrets_are_masked_going_in_coming_out_and_in_tool_results() -> None:
    secret = "hunter2hunter2"
    setup = Setup(
        script_of(
            Say(f"Your password is {secret}, I will not repeat it."),
            Call("read_menu", {"router": "demo-edge", "menu": "/interface", "limit": 1}),
        )
    )
    setup.state.redactor.add(secret)
    api = setup.state.connections.get(setup.state.inventory.find("demo-edge").id)
    api.tables["/interface"][0]["comment"] = f"key {secret}"  # type: ignore[attr-defined]
    chat = setup.chats.create()
    frames = await setup.say(chat["id"], f"my password is {secret}")
    assert secret not in setup.runtime.requests[0].prompt
    assert secret not in json.dumps(frames)
    assert secret not in json.dumps(setup.chats.get(chat["id"]))


async def test_the_provider_key_is_known_to_the_redactor_once_a_run_starts() -> None:
    setup = Setup(script_of(Say("The key is sk-test.")))
    chat = setup.chats.create()
    await setup.say(chat["id"], "hi")
    assert "sk-test" in setup.state.redactor.secrets
    assert "sk-test" not in json.dumps(setup.chats.get(chat["id"]))


async def test_a_provider_that_is_not_ready_says_what_to_do_and_keeps_the_question() -> None:
    setup = Setup(script_of(Say("never")))
    setup.agent.config.set_active("copilot")  # no token saved
    chat = setup.chats.create()
    frames = await setup.say(chat["id"], "hello")
    assert kinds(frames) == ["RUN_STARTED", "RUN_ERROR"]
    assert frames[-1]["code"] == "provider_not_ready" and "GitHub token" in frames[-1]["message"]
    assert [m["role"] for m in setup.chats.get(chat["id"])["messages"]] == ["user", "error"]
    assert setup.runtime.requests == []


async def test_a_failing_run_is_reported_and_stored() -> None:
    setup = Setup(script_of(Say("Let me look."), Fail("The model service answered 429.")))
    chat = setup.chats.create()
    frames = await setup.say(chat["id"], "go")
    assert kinds(frames)[-1] == "RUN_ERROR" and "RUN_FINISHED" not in kinds(frames)
    assert [m["role"] for m in setup.chats.get(chat["id"])["messages"]] == ["user", "assistant", "error"]
    assert not setup.chats.is_running(chat["id"])


async def test_a_tool_that_fails_gives_the_model_an_error_not_a_crash() -> None:
    setup = Setup(script_of(Call("get_router_info", {"router": "nope"}), Call("no_such_tool")))
    chat = setup.chats.create()
    frames = await setup.say(chat["id"], "go")
    results = [f["content"] for f in frames if f["type"] == "TOOL_CALL_RESULT"]
    assert all(r.startswith("Error: ") for r in results) and len(results) == 2
    assert kinds(frames)[-1] == "RUN_FINISHED"


async def test_an_empty_message_is_refused_and_not_stored() -> None:
    setup = Setup(script_of(Say("never")))
    chat = setup.chats.create()
    frames = await setup.say(chat["id"], "   ")
    assert frames[-1]["code"] == "empty"
    assert setup.chats.get(chat["id"])["messages"] == []


async def test_a_second_run_in_a_busy_chat_is_refused() -> None:
    setup = Setup(script_of(Say("one two three four")))
    chat = setup.chats.create()
    first = setup.chats.run(chat["id"], "a")
    await anext(first)
    assert setup.chats.is_running(chat["id"])
    with pytest.raises(ChatBusy):
        await anext(setup.chats.run(chat["id"], "b"))
    await first.aclose()  # a client that went away
    assert not setup.chats.is_running(chat["id"])
    assert kinds(await setup.say(chat["id"], "c"))[-1] == "RUN_FINISHED"


async def test_unknown_chats_and_deleting() -> None:
    setup = Setup(script_of(Say("ok")))
    with pytest.raises(ChatNotFound):
        setup.chats.get("nope")
    with pytest.raises(ChatNotFound):
        await anext(setup.chats.run("nope", "hi"))
    chat = setup.chats.create()
    await setup.say(chat["id"], "hi")
    setup.chats.delete(chat["id"])
    with pytest.raises(ChatNotFound):
        setup.chats.get(chat["id"])
    with setup.state.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM chat_messages").fetchone()[0] == 0  # removed with the chat


async def test_the_chat_list_is_newest_first() -> None:
    setup = Setup(script_of(Say("ok")))
    older = setup.chats.create("older")
    newer = setup.chats.create("newer")
    await setup.say(older["id"], "touch")  # activity moves a chat to the top
    assert [c["id"] for c in setup.chats.summaries()] == [older["id"], newer["id"]]


async def test_router_tools_that_fail_to_start_do_not_break_the_chat() -> None:
    class Broken:
        async def tools(self) -> list[Any]:
            raise RuntimeError("the child did not start")

        async def close(self) -> None:
            return None

    state = build_state(demo=True)
    runtime = ScriptedRuntime(script_of(Say("Still here.")))
    agent = build_agent_service(state, runtime=runtime, bridge=Broken())  # type: ignore[arg-type]
    agent.config.set_secret("openai", "sk-test")
    agent.config.set_active("openai")
    chat = agent.chats.create()
    frames = [json.loads(dump(e)) async for e in agent.chats.run(chat["id"], "hi")]
    status = next(f for f in frames if f["type"] == "CUSTOM")
    assert status["name"] == "sagebox.status" and "did not start" in status["value"]["text"]
    assert kinds(frames)[-1] == "RUN_FINISHED"
    assert "list_routers" in {t.name for t in runtime.requests[0].tools}


class KeepsItsTools(ScriptedRuntime):
    """Like the Copilot runtime with a live session: the tool handlers of the first run serve every later one."""

    async def run(self, request: RunRequest) -> Any:
        if not self.requests:
            self.kept = request.tools
        async for event in super().run(dataclasses.replace(request, tools=self.kept)):
            yield event


async def test_a_view_or_a_card_from_a_later_turn_of_a_live_session_still_reaches_the_person() -> None:
    view = {"title": "T", "components": [{"id": "root", "component": "Text", "text": "hi"}]}
    change = {"router": "demo-edge", "title": "VLAN", "script": "/interface vlan add name=v9 vlan-id=9 interface=ether1"}
    turns = iter([[Say("Hello.")], [Call("render_ui", view)], [Call("propose_change", change)]])
    state = build_state(demo=True)
    runtime = KeepsItsTools(lambda _request: next(turns))
    agent = build_agent_service(state, runtime=runtime)
    agent.config.set_secret("openai", "sk-test")
    agent.config.set_active("openai")
    chat = agent.chats.create()

    async def say(text: str) -> list[str]:
        frames = [json.loads(dump(e)) async for e in agent.chats.run(chat["id"], text)]
        return [f["name"] for f in frames if f["type"] == "CUSTOM"]

    await say("one")
    assert await say("two") == ["sagebox.ui"]
    assert await say("three") == ["sagebox.change"]
    assert [m["role"] for m in agent.chats.get(chat["id"])["messages"]].count("sagebox.ui") == 1
