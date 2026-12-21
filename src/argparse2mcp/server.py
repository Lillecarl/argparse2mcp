"""An MCP server whose tools are a CLI's commands."""

from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final

import anyio
import mcp_types as types
from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server

from . import argv as argv_mod
from .introspect import Command, commands, tool_name
from .schema import CWD, STDIN, input_schema, tool_description

if TYPE_CHECKING:
    import argparse
    from collections.abc import Mapping, Sequence

RAW_ARGS: Final = "args"
# a command that opens an editor fails at once instead of hanging the call
NO_EDITOR: Final = {"EDITOR": "false", "VISUAL": "false", "GIT_EDITOR": "false"}


@dataclass(frozen=True, slots=True)
class Config:
    command: tuple[str, ...]
    prefix_args: tuple[str, ...] = ()
    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    raw: bool = False
    timeout: float = 300.0
    max_output: int = 1 << 20
    env: Mapping[str, str] = field(default_factory=lambda: dict(NO_EDITOR))


def selected(cmd: Command, include: Sequence[str], exclude: Sequence[str]) -> bool:
    path = " ".join(cmd.path)
    if include and not any(fnmatch.fnmatchcase(path, g) for g in include):
        return False
    return not any(fnmatch.fnmatchcase(path, g) for g in exclude)


@dataclass(frozen=True, slots=True)
class Catalogue:
    prog: str
    tools: dict[str, Command]
    raw_name: str | None

    @classmethod
    def of(cls, parser: argparse.ArgumentParser, config: Config) -> Catalogue:
        tools: dict[str, Command] = {}
        for cmd in commands(parser):
            if not selected(cmd, config.include, config.exclude):
                continue
            if cmd.name in tools:
                msg = f"two commands share the tool name {cmd.name!r}: {tools[cmd.name].path} and {cmd.path}"
                raise ValueError(msg)
            tools[cmd.name] = cmd
        raw_name = None
        if config.raw:
            raw_name = tool_name(parser.prog, ()) + "_raw"
        return cls(parser.prog, tools, raw_name)

    def list(self) -> list[types.Tool]:
        out = [
            types.Tool(name=name, description=tool_description(cmd, self.prog), input_schema=input_schema(cmd))
            for name, cmd in self.tools.items()
        ]
        if self.raw_name:
            out.append(
                types.Tool(
                    name=self.raw_name,
                    description=f"Runs {self.prog} with the given argv, unchecked. "
                    "For what the typed tools cannot express.",
                    input_schema={
                        "type": "object",
                        "properties": {
                            RAW_ARGS: {"type": "array", "items": {"type": "string"}},
                            CWD: {"type": "string"},
                            STDIN: {"type": "string"},
                        },
                        "required": [RAW_ARGS],
                        "additionalProperties": False,
                    },
                )
            )
        return out

    def argv(self, name: str, arguments: Mapping[str, Any]) -> list[str]:
        if name == self.raw_name:
            return [str(a) for a in arguments.get(RAW_ARGS, [])]
        cmd = self.tools.get(name)
        if cmd is None:
            msg = f"no tool named {name!r}"
            raise KeyError(msg)
        return argv_mod.to_argv(cmd, arguments)


def _text(data: bytes, limit: int) -> str:
    text = data[:limit].decode(errors="replace")
    if len(data) > limit:
        text += f"\n[{len(data) - limit} more bytes cut]"
    return text


def _error(text: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=True)


async def run(config: Config, args: Sequence[str], arguments: Mapping[str, Any]) -> types.CallToolResult:
    full = [*config.command, *config.prefix_args, *args]
    stdin = str(arguments.get(STDIN) or "").encode()
    try:
        with anyio.fail_after(config.timeout):
            proc = await anyio.run_process(
                full,
                input=stdin,
                cwd=arguments.get(CWD) or None,
                env={**os.environ, **config.env},
                check=False,
            )
    except TimeoutError:
        return _error(f"{full} ran past {config.timeout}s and was killed")
    except OSError as e:
        return _error(f"{full} did not start: {e}")
    out = _text(proc.stdout, config.max_output)
    err = _text(proc.stderr, config.max_output)
    text = out
    if err:
        text += ("\n" if text and not text.endswith("\n") else "") + "[stderr]\n" + err
    if proc.returncode:
        text += f"\n[exit {proc.returncode}]"
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)],
        structured_content={"argv": full, "exit_code": proc.returncode, "stdout": out, "stderr": err},
        is_error=proc.returncode != 0,
    )


def create(parser: argparse.ArgumentParser, config: Config) -> Server[Any]:
    catalogue = Catalogue.of(parser, config)

    async def list_tools(
        _ctx: ServerRequestContext, _params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=catalogue.list())

    async def call_tool(_ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
        arguments = params.arguments or {}
        try:
            args = catalogue.argv(params.name, arguments)
        except (argv_mod.ArgvError, KeyError, ValueError, TypeError) as e:
            return _error(str(e))
        return await run(config, args, arguments)

    return Server(f"argparse2mcp-{parser.prog}", on_list_tools=list_tools, on_call_tool=call_tool)


async def serve_stdio(server: Server[Any]) -> None:
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


__all__ = ["Catalogue", "Config", "create", "run", "serve_stdio"]
