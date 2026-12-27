"""The parts of the Copilot runtime adapter that do not need the runtime process: event mapping, permissions, session options."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest
from copilot.session_events import (
    AssistantMessageData,
    AssistantMessageDeltaData,
    SessionErrorData,
    SessionIdleData,
    ToolExecutionCompleteData,
    ToolExecutionCompleteError,
    ToolExecutionCompleteResult,
    ToolExecutionStartData,
)

from sagebox import paths
from sagebox.agent import runtime
from sagebox.agent.events import RunFailed, TextDelta, TextDone, ToolFinished, ToolStarted
from sagebox.agent.providers.base import SessionProvider
from sagebox.agent.runtime import Call, RunRequest, Say, ScriptedRuntime, echo_script
from sagebox.agent.tools.base import AgentTool, schema


def event(data: Any) -> Any:
    return SimpleNamespace(data=data)


def test_streaming_events_become_agent_events() -> None:
    names: dict[str, str] = {}
    assert runtime.translate(event(AssistantMessageDeltaData(delta_content="Hel", message_id="m1")), names) == [
        TextDelta("m1", "Hel")
    ]
    assert runtime.translate(event(AssistantMessageData(content="Hello", message_id="m1")), names) == [TextDone("m1", "Hello")]
    assert runtime.translate(event(AssistantMessageDeltaData(delta_content="", message_id="m1")), names) == []
    assert (
        runtime.translate(event(AssistantMessageDeltaData(delta_content="x", message_id="m1", parent_tool_call_id="c")), names)
        == []
    )


def test_tool_events_carry_the_tool_name_from_start_to_finish() -> None:
    names: dict[str, str] = {}
    started = runtime.translate(
        event(ToolExecutionStartData(tool_call_id="c1", tool_name="read_menu", arguments={"menu": "/ip"})), names
    )
    assert started == [ToolStarted("c1", "read_menu", {"menu": "/ip"})]
    done = ToolExecutionCompleteData(success=True, tool_call_id="c1", result=ToolExecutionCompleteResult(content="rows"))
    assert runtime.translate(event(done), names) == [ToolFinished("c1", "read_menu", True, "rows")]
    failed = ToolExecutionCompleteData(success=False, tool_call_id="c1", error=ToolExecutionCompleteError(message="denied"))
    assert runtime.translate(event(failed), names) == [ToolFinished("c1", "read_menu", False, "denied")]


def test_idle_ends_a_run_and_an_error_ends_it_with_a_failure() -> None:
    assert runtime.translate(event(SessionIdleData()), {}) == [None]
    out = runtime.translate(event(SessionErrorData(error_type="rate_limit", message="Slow down")), {})
    assert out == [RunFailed("Slow down", "rate_limit"), None]
    assert runtime.translate(event(SimpleNamespace()), {}) == []


def test_only_sagebox_tools_are_approved_and_everything_else_is_refused() -> None:
    decide = runtime.permission_policy(frozenset({"read_menu"}))
    approve = decide(SimpleNamespace(kind="custom-tool", tool_name="read_menu"), None)
    assert type(approve).__name__ == "PermissionDecisionApproveOnce"
    for request in (
        SimpleNamespace(kind="custom-tool", tool_name="something_else"),
        SimpleNamespace(kind="shell", tool_name=None),
        SimpleNamespace(kind="write", tool_name=None),
        SimpleNamespace(kind="read", tool_name=None),
        SimpleNamespace(kind="url", tool_name=None),
        SimpleNamespace(kind="mcp", tool_name="read_menu"),
    ):
        assert type(decide(request, None)).__name__ == "PermissionDecisionReject"


async def test_a_tool_that_crashes_becomes_an_error_result() -> None:
    async def crash(_args: dict[str, Any]) -> str:
        raise RuntimeError("boom with secret-detail")

    async def fine(args: dict[str, Any]) -> str:
        return f"got {args}"

    bad = runtime.sdk_tool(AgentTool("bad", "Breaks.", schema({}), crash))
    good = runtime.sdk_tool(AgentTool("good", "Works.", schema({}), fine, defer="auto"))
    result = await bad.handler(SimpleNamespace(arguments={}))
    assert result.result_type == "failure" and "unexpectedly" in result.text_result_for_llm
    assert "secret-detail" not in result.text_result_for_llm
    ok = await good.handler(SimpleNamespace(arguments={"a": 1}))
    assert ok.result_type == "success" and ok.text_result_for_llm == "got {'a': 1}"
    assert good.defer == "auto" and good.skip_permission is True


def request(**overrides: Any) -> RunRequest:
    async def noop(_args: dict[str, Any]) -> str:
        return ""

    fields: dict[str, Any] = {
        "chat_id": "c1",
        "prompt": "hello",
        "provider": SessionProvider(model="m", provider={"type": "openai", "api_key": "sk-1"}),
        "tools": [AgentTool("list_routers", "List.", schema({}), noop)],
        "system_prompt": "You are the SageBox assistant.",
    }
    return RunRequest(**{**fields, **overrides})


def test_the_session_options_replace_the_copilot_identity_and_limit_the_tools() -> None:
    options = runtime._session_arguments(request())
    assert options["available_tools"].to_list() == ["custom:*", "builtin:skill"]
    sections = options["system_message"]["sections"]
    assert sections["identity"]["action"] == "replace" and "SageBox" in sections["identity"]["content"]
    assert sections["code_change_rules"] == {"action": "remove"}
    assert options["system_message"]["content"] == "You are the SageBox assistant."
    assert options["streaming"] is True and options["model"] == "m" and options["provider"]["api_key"] == "sk-1"
    assert options["tool_search"] == {
        "enabled": True,
        "defer_threshold": runtime.DEFER_TOOLS_ABOVE,
    }  # the router tools are found by search
    assert [t.name for t in options["tools"]] == ["list_routers"]


def test_a_copilot_session_passes_no_provider_and_no_model_when_none_was_chosen() -> None:
    options = runtime._session_arguments(request(provider=SessionProvider(model=None, github_token="github_pat_x")))
    assert "model" not in options and "provider" not in options


def test_a_live_session_is_reused_until_the_setup_changes() -> None:
    key = runtime._session_key(request())
    assert key == runtime._session_key(request())
    assert key != runtime._session_key(request(provider=SessionProvider(model="other", provider={"type": "openai"})))
    assert key != runtime._session_key(request(system_prompt="changed"))
    assert key != runtime._session_key(request(tools=[]))
    assert "sk-1" not in key


def test_a_new_session_gets_the_earlier_messages_as_text() -> None:
    plain = request()
    assert runtime._prompt_with_history(plain) == "hello"
    with_history = request(history=[("user", "first question"), ("assistant", "first answer")])
    text = runtime._prompt_with_history(with_history)
    assert (
        text.index("[person] first question")
        < text.index("[you] first answer")
        < text.index("New message from the person:\nhello")
    )
    long = request(history=[("user", "x" * 5000)] * 10)
    assert len(runtime._prompt_with_history(long)) < runtime._HISTORY_CHARS + 500


class FakeSDK:
    """Stands in for the SDK client. It keeps the sessions it was asked to make, as the runtime keeps them on disk."""

    def __init__(self) -> None:
        self.saved: list[str] = []
        self.calls: list[tuple[str, str]] = []
        self.refuse_resume = False

    @staticmethod
    def session(session_id: str, resumed: bool) -> Any:
        async def disconnect() -> None:
            return None

        return SimpleNamespace(id=session_id, resumed=resumed, disconnect=disconnect)

    async def get_session_metadata(self, session_id: str) -> Any:
        return SimpleNamespace(session_id=session_id) if session_id in self.saved else None

    async def resume_session(self, session_id: str, **_options: Any) -> Any:
        self.calls.append(("resume", session_id))
        if self.refuse_resume:
            raise RuntimeError("cannot open the saved session")
        return self.session(session_id, resumed=True)

    async def create_session(self, *, session_id: str, **_options: Any) -> Any:
        self.calls.append(("create", session_id))
        self.saved.append(session_id)
        return self.session(session_id, resumed=False)

    async def list_sessions(self) -> list[Any]:
        return [SimpleNamespace(session_id=s) for s in self.saved]

    async def delete_session(self, session_id: str) -> None:
        self.calls.append(("delete", session_id))
        self.saved.remove(session_id)


def runtime_with(sdk: FakeSDK) -> runtime.CopilotRuntime:
    live = runtime.CopilotRuntime()
    live._clients[None] = sdk
    return live


async def test_a_chat_gets_a_session_named_after_it_and_the_next_run_reuses_it() -> None:
    sdk = FakeSDK()
    live = runtime_with(sdk)
    first, fresh = await live._session(request())
    assert fresh and sdk.calls == [("create", sdk.saved[0])]
    assert sdk.saved[0].startswith("c1-") and "sk-1" not in sdk.saved[0]
    again, fresh = await live._session(request())
    assert again is first and not fresh and len(sdk.calls) == 1


async def test_a_restarted_app_resumes_the_saved_session_instead_of_replaying_text() -> None:
    sdk = FakeSDK()
    await runtime_with(sdk)._session(request())
    sdk.calls.clear()
    resumed, fresh = await runtime_with(sdk)._session(request())  # a new process: nothing live, the saved session is still there
    assert not fresh and resumed.session.resumed
    assert [kind for kind, _ in sdk.calls] == ["resume"]


async def test_a_changed_setup_starts_over_and_the_old_session_is_removed() -> None:
    sdk = FakeSDK()
    live = runtime_with(sdk)
    await live._session(request())
    old = list(sdk.saved)
    _, fresh = await live._session(request(provider=SessionProvider(model="other", provider={"type": "openai"})))
    assert fresh and len(sdk.saved) == 1 and sdk.saved != old


async def test_a_saved_session_that_will_not_open_is_replaced() -> None:
    sdk = FakeSDK()
    await runtime_with(sdk)._session(request())
    sdk.refuse_resume = True
    sdk.calls.clear()
    _, fresh = await runtime_with(sdk)._session(request())
    assert fresh and [kind for kind, _ in sdk.calls] == ["resume", "delete", "create"]
    assert len(sdk.saved) == 1


async def test_forgetting_a_chat_removes_its_saved_sessions_and_leaves_the_others() -> None:
    sdk = FakeSDK()
    live = runtime_with(sdk)
    for chat_id in ("c1", "c10", "c2"):
        await live._session(request(chat_id=chat_id))
    await live.forget("c1")
    assert sorted(s.split("-")[0] for s in sdk.saved) == ["c10", "c2"]  # c10 starts with c1 but is another chat
    assert "c1" not in live._live


async def test_forgetting_a_chat_does_not_start_the_runtime_when_it_saved_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    live = runtime.CopilotRuntime()

    async def must_not_start(_token: str | None) -> Any:
        raise AssertionError("the runtime must not start for this")

    monkeypatch.setattr(live, "_client", must_not_start)
    await live.forget("c1")


async def test_forgetting_a_chat_starts_the_runtime_when_it_left_files_behind(monkeypatch: pytest.MonkeyPatch) -> None:
    (paths.copilot_home() / "session-state" / "c1-abc").mkdir(parents=True)
    sdk = FakeSDK()
    sdk.saved.append("c1-abc")
    live = runtime.CopilotRuntime()

    async def start(_token: str | None) -> Any:
        return sdk

    monkeypatch.setattr(live, "_client", start)
    await live.forget("c1")
    assert sdk.saved == []

    async def fail(_token: str | None) -> Any:
        raise OSError("no runtime")

    monkeypatch.setattr(live, "_client", fail)
    await live.forget("c1")  # a runtime that will not start must not stop a chat from being deleted


def test_the_runtime_does_not_inherit_github_tokens() -> None:
    assert {"GH_TOKEN", "GITHUB_TOKEN", "COPILOT_GITHUB_TOKEN"} <= runtime._SCRUBBED_ENV


#: A refusal as the runtime reports it (captured from the real service, shortened): one long JSON-RPC error with the response headers.
REFUSAL = (
    'JSON-RPC Error -32603: Request models.list failed with message: GenericFailure, {"kind":"http","status":403,'
    '"statusText":"Forbidden","body":"unauthorized: not authorized to use this Copilot feature\\n","hasRequestId":true,'
    '"headers":[{"name":"x-github-request-id","value":"FE02:22D8B0:915727"}],"capturedAssignmentContext":null}'
)


def test_a_refusal_by_the_model_service_is_told_apart_from_other_errors() -> None:
    refused = runtime.service_refusal(RuntimeError(REFUSAL))
    assert refused is not None and refused.status == 403
    assert refused.detail == "unauthorized: not authorized to use this Copilot feature"
    assert "FE02" not in str(refused)  # the response headers are dropped
    assert runtime.service_refusal(RuntimeError("Connection closed")) is None
    busy = runtime.service_refusal(RuntimeError('{"kind":"http","status":503,"body":"busy"}'))
    assert busy is not None and (busy.status, busy.detail) == (503, "busy")


async def test_listing_models_turns_a_refusal_into_a_short_error_and_passes_other_errors_on() -> None:
    class Refusing:
        async def list_models(self) -> list[Any]:
            raise RuntimeError(REFUSAL)

    class Broken:
        async def list_models(self) -> list[Any]:
            raise OSError("pipe closed")

    live = runtime.CopilotRuntime()
    live._clients.update({"refused": Refusing(), "broken": Broken()})
    with pytest.raises(runtime.ServiceRefused) as caught:
        await live.list_models(SessionProvider(model=None, github_token="refused"))
    assert caught.value.status == 403
    with pytest.raises(OSError, match="pipe closed"):
        await live.list_models(SessionProvider(model=None, github_token="broken"))


async def test_a_session_the_service_refuses_ends_the_run_with_an_authorization_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    live = runtime.CopilotRuntime()

    async def refuse(_request: RunRequest) -> Any:
        raise RuntimeError(REFUSAL)

    monkeypatch.setattr(live, "_session", refuse)
    events = [e async for e in live.run(request(provider=SessionProvider(model=None, github_token="tok")))]
    failure = next(e for e in events if isinstance(e, RunFailed))
    assert failure.code == "authorization" and "HTTP 403" in failure.message and "FE02" not in failure.message


async def test_the_scripted_runtime_plays_its_script_and_calls_real_tools() -> None:
    async def list_routers(_args: dict[str, Any]) -> str:
        return json.dumps(["a"])

    tool = AgentTool("list_routers", "List.", schema({}), list_routers)
    fake = ScriptedRuntime(lambda _r: [Say("one two"), Call("list_routers"), Call("missing")])
    events = [e async for e in fake.run(request(tools=[tool]))]
    assert [type(e).__name__ for e in events] == [
        "TextDelta",
        "TextDelta",
        "TextDone",
        "ToolStarted",
        "ToolFinished",
        "ToolStarted",
        "ToolFinished",
    ]
    finished = [e for e in events if isinstance(e, ToolFinished)]
    assert finished[0].ok and finished[0].result == '["a"]'
    assert not finished[1].ok
    await fake.cancel("c1")
    await fake.forget("c1")
    assert (fake.cancelled, fake.forgotten) == (["c1"], ["c1"])
    assert asyncio.iscoroutinefunction(fake.close)


def test_the_demo_script_describes_itself_and_calls_a_tool() -> None:
    steps = echo_script(request())
    assert isinstance(steps[0], Say) and "demo" in steps[0].text
    assert any(isinstance(s, Call) and s.tool == "list_routers" for s in steps)
    with pytest.raises(StopIteration):
        next(s for s in echo_script(request(tools=[])) if isinstance(s, Call))


def test_the_runtimes_notes_about_gh_and_code_search_are_dropped_but_the_skill_list_stays() -> None:
    section = (
        "<skill><available_skills><skill><name>routeros-dns</name></skill></available_skills></skill>\n"
        "<gh_cli_preference>\nUse gh.\n</gh_cli_preference>\n\n<code_search_tools>\nUse grep.\n</code_search_tools>\n"
    )
    cleaned = runtime._strip_unused_tool_notes(section)
    assert "routeros-dns" in cleaned and "gh" not in cleaned and "grep" not in cleaned
    assert runtime._strip_unused_tool_notes("nothing to strip") == "nothing to strip"


async def test_the_runtime_inherits_no_github_token_and_none_of_sageboxes_own_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    import copilot

    seen: dict[str, str] = {}

    class Client:
        def __init__(self, *, env: dict[str, str], **_options: Any) -> None:
            seen.update(env)

        async def start(self) -> None:
            return None

    monkeypatch.setattr(copilot, "CopilotClient", Client)
    for name in ("GH_TOKEN", "SAGEBOX_PASSWORD_FILE", "SAGEBOX_SECRET_KEY_FILE", "SAGEBOX_SECRET_KEY"):
        monkeypatch.setenv(name, "value")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy:3128")
    await runtime.CopilotRuntime()._client(None)
    assert seen["HTTPS_PROXY"] == "http://proxy:3128" and seen["COPILOT_TELEMETRY_DISABLED"] == "true"
    assert not [name for name in seen if name.startswith("SAGEBOX_") or name == "GH_TOKEN"]
