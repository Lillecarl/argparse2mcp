from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

import pytest
from mcp.client.client import Client
from mcp.client.stdio import StdioServerParameters

from argparse2mcp import Config, create
from argparse2mcp.server import Completed, Invocation

from . import sample

SAMPLE = str(Path(sample.__file__))


def server(**kw):
    kw.setdefault("command", (sys.executable, SAMPLE))
    return create(sample.build_parser(), Config(**kw))


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_lists_one_tool_per_command():
    async with Client(server()) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert sorted(tools) == ["debug_served", "exec", "group_fetch", "group_push", "kinds", "mutex", "png", "run"]
    assert "Give exactly one of: before, after." in tools["mutex"].description


@pytest.mark.anyio
async def test_a_call_runs_the_cli_with_the_proven_argv():
    async with Client(server()) as client:
        result = await client.call_tool("kinds", {"name": "-x", "message": "--m", "number": 4, "_stdin": "ignored"})
    assert not result.is_error
    ns = json.loads(result.structured_content["stdout"])
    assert (ns["command"], ns["name"], ns["message"], ns["number"]) == ("kinds", "-x", "--m", 4)


@pytest.mark.anyio
async def test_a_refused_argv_never_runs():
    async with Client(server()) as client:
        result = await client.call_tool("mutex", {"before": "a", "after": "b"})
    assert result.is_error
    assert "not allowed with" in result.content[0].text


@pytest.mark.anyio
async def test_a_failing_command_is_an_error_result():
    async with Client(server(prefix_args=("--bogus",))) as client:
        result = await client.call_tool("group_fetch", {})
    assert result.is_error
    assert result.structured_content["exit_code"] == 2


@pytest.mark.anyio
async def test_the_serve_verb_speaks_stdio():
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "argparse2mcp", "serve", "tests.sample:build_parser", "--command", f"{sys.executable} {SAMPLE}"],
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
        cwd=str(Path(SAMPLE).parent.parent),
    )
    async with Client(params) as client:
        result = await client.call_tool("group_push", {"bookmark": "-b", "remote": "up"})
    ns = result.structured_content["result"]
    assert (ns["bookmark"], ns["remote"]) == ("-b", "up")


@pytest.mark.anyio
async def test_include_and_raw():
    async with Client(server(include=("group *",), raw=True)) as client:
        names = sorted(t.name for t in (await client.list_tools()).tools)
        result = await client.call_tool("sample_raw", {"args": ["group", "fetch"]})
    assert names == ["group_fetch", "group_push", "sample_raw"]
    assert json.loads(result.structured_content["stdout"])["action"] == "fetch"


@pytest.mark.anyio
async def test_a_json_command_returns_structured_content():
    async with Client(server()) as client:
        result = await client.call_tool("group_fetch", {"remote": "up"})
    assert not result.is_error
    assert result.structured_content["result"]["remote"] == "up"
    assert "stdout" not in result.structured_content


@pytest.mark.anyio
async def test_stdout_that_is_not_json_is_an_error():
    async with Client(server(output="json")) as client:
        result = await client.call_tool("png", {})
    assert result.content[0].type == "image"
    async with Client(server(command=(sys.executable, "-c", "print('plain')"), output="json")) as client:
        result = await client.call_tool("kinds", {"name": "a"})
    assert result.is_error
    assert "not JSON" in result.content[0].text


@pytest.mark.anyio
async def test_an_image_command_returns_an_image():
    async with Client(server()) as client:
        result = await client.call_tool("png", {})
    (image,) = result.content
    assert (image.type, image.mime_type, base64.b64decode(image.data)) == ("image", "image/png", sample.PNG)


@pytest.mark.anyio
async def test_a_runner_gets_the_checked_argv():
    seen = []

    async def runner(inv: Invocation) -> Completed:
        seen.append(inv)
        return Completed(0, b'{"ok": true}', b"")

    async with Client(server(runner=runner, prefix_args=("-v",))) as client:
        result = await client.call_tool("group_fetch", {"_cwd": "/", "_stdin": "in"})
    (inv,) = seen
    assert (inv.argv, inv.cwd, inv.stdin) == (("-v", "group", "fetch"), "/", b"in")
    assert result.structured_content["result"] == {"ok": True}


@pytest.mark.anyio
async def test_a_runner_never_sees_a_refused_argv():
    async def runner(inv: Invocation) -> Completed:
        raise AssertionError(inv)

    async with Client(server(runner=runner)) as client:
        result = await client.call_tool("mutex", {"before": "a", "after": "b"})
    assert result.is_error


@pytest.mark.anyio
async def test_the_cli_runs_without_a_controlling_terminal():
    # a session leader started by setsid has no controlling terminal, so an
    # open("/dev/tty") fails instead of waiting for a person
    leader = (sys.executable, "-c", "import os; print(os.getsid(0) == os.getpid())")
    async with Client(server(command=leader, raw=True)) as client:
        result = await client.call_tool("sample_raw", {"args": []})
    assert result.structured_content["stdout"].strip() == "True"


@pytest.mark.anyio
async def test_catalog_mode_serves_two_tools():
    async with Client(server(mode="catalog", raw=True)) as client:
        names = sorted(t.name for t in (await client.list_tools()).tools)
    assert names == ["sample", "sample_describe", "sample_raw"]


@pytest.mark.anyio
async def test_catalog_describe_lists_then_describes():
    async with Client(server(mode="catalog")) as client:
        listing = await client.call_tool("sample_describe", {})
        push = await client.call_tool("sample_describe", {"command": "group push"})
    assert {"command": "group push", "help": "push a bookmark"} in listing.structured_content["commands"]
    assert "bookmark" in push.structured_content["input_schema"]["properties"]


@pytest.mark.anyio
async def test_catalog_run_keeps_the_round_trip():
    async with Client(server(mode="catalog")) as client:
        ok = await client.call_tool("sample", {"command": "group push", "arguments": {"bookmark": "-b"}, "_cwd": "/"})
        refused = await client.call_tool("sample", {"command": "mutex", "arguments": {"before": "a", "after": "b"}})
        unknown = await client.call_tool("sample", {"command": "nope"})
    assert ok.structured_content["result"]["bookmark"] == "-b"
    assert refused.is_error and "not allowed with" in refused.content[0].text
    assert unknown.is_error and "sample_describe lists them" in unknown.content[0].text
