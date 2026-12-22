from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from mcp.client.client import Client
from mcp.client.stdio import StdioServerParameters

from argparse2mcp import Config, create

from . import sample

SAMPLE = str(Path(sample.__file__))


def server(**kw):
    return create(sample.build_parser(), Config(command=(sys.executable, SAMPLE), **kw))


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
    ns = json.loads(result.structured_content["stdout"])
    assert (ns["bookmark"], ns["remote"]) == ("-b", "up")


@pytest.mark.anyio
async def test_include_and_raw():
    async with Client(server(include=("group *",), raw=True)) as client:
        names = sorted(t.name for t in (await client.list_tools()).tools)
        result = await client.call_tool("sample_raw", {"args": ["group", "fetch"]})
    assert names == ["group_fetch", "group_push", "sample_raw"]
    assert json.loads(result.structured_content["stdout"])["action"] == "fetch"
