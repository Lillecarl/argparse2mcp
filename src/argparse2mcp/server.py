"""An MCP server whose tools are a CLI's commands."""

from __future__ import annotations

import base64
import fnmatch
import json
import os
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Final, TypeAlias

import anyio
import mcp_types as types
from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server

from . import argv as argv_mod
from .introspect import Command, commands, tool_name
from .schema import CWD, STDIN, input_schema, tool_description
from .tags import Output, check_output

if TYPE_CHECKING:
    import argparse
    from collections.abc import Awaitable, Callable, Mapping, Sequence

RAW_ARGS: Final = "args"
COMMAND: Final = "command"
ARGUMENTS: Final = "arguments"
# a command that opens an editor fails at once instead of hanging the call
NO_EDITOR: Final = {"EDITOR": "false", "VISUAL": "false", "GIT_EDITOR": "false"}


@dataclass(frozen=True, slots=True)
class Invocation:
    """One checked call: the CLI's argv (without the program), and its context."""

    argv: tuple[str, ...]
    cwd: str | None
    stdin: bytes
    env: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class Completed:
    exit_code: int
    stdout: bytes
    stderr: bytes


Runner: TypeAlias = "Callable[[Invocation], Awaitable[Completed]]"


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
    # what a command prints unless it declares otherwise (tags.output)
    output: str = Output.TEXT
    # None: run `command` as a subprocess
    runner: Runner | None = None
    mode: str = "tools"

    def __post_init__(self) -> None:
        check_output(self.output)


def selected(cmd: Command, include: Sequence[str], exclude: Sequence[str]) -> bool:
    path = " ".join(cmd.path)
    if include and not any(fnmatch.fnmatchcase(path, g) for g in include):
        return False
    return not any(fnmatch.fnmatchcase(path, g) for g in exclude)


class Mode(StrEnum):
    TOOLS = "tools"  # one tool per command: for clients that defer tool schemas
    CATALOG = "catalog"  # a describe tool and a run tool: for clients that load every schema


@dataclass(frozen=True, slots=True)
class Call:
    """What a tool call resolved to: a checked argv to run, or a description to return."""

    argv: list[str] | None
    arguments: Mapping[str, Any]
    output: str | None = None
    described: types.CallToolResult | None = None


@dataclass(frozen=True, slots=True)
class Catalogue:
    prog: str
    tools: dict[str, Command]
    raw_name: str | None
    mode: Mode = Mode.TOOLS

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
        return cls(parser.prog, tools, raw_name, Mode(config.mode))

    @property
    def run_name(self) -> str:
        return tool_name(self.prog, ())

    @property
    def describe_name(self) -> str:
        return self.run_name + "_describe"

    def command(self, ref: str) -> Command:
        """A command by its path (`git push`) or its tool name (`git_push`)."""
        for name, cmd in self.tools.items():
            if ref in (name, " ".join(cmd.path)):
                return cmd
        msg = f"no command {ref!r}; {self.describe_name} lists them"
        raise KeyError(msg)

    def list(self) -> list[types.Tool]:
        if self.mode is Mode.CATALOG:
            out = self._catalog_tools()
        else:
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

    def _catalog_tools(self) -> list[types.Tool]:
        paths = ", ".join(" ".join(cmd.path) or self.prog for cmd in self.tools.values())
        describe = types.Tool(
            name=self.describe_name,
            description=f"Describe a {self.prog} command: what it does and the arguments "
            f"{self.run_name} takes for it. Without a command, list every command.",
            input_schema={
                "type": "object",
                "properties": {COMMAND: {"type": "string", "description": "A command path, such as 'git push'."}},
                "additionalProperties": False,
            },
        )
        run = types.Tool(
            name=self.run_name,
            description=f"Run a {self.prog} command. {self.describe_name} gives the arguments each "
            f"command takes; the call is refused unless {self.prog}'s own parser reads them back "
            f"unchanged. Commands: {paths}.",
            input_schema={
                "type": "object",
                "properties": {
                    COMMAND: {"type": "string", "description": "A command path, such as 'git push'."},
                    ARGUMENTS: {"type": "object", "description": f"The arguments {self.describe_name} lists."},
                    CWD: {"type": "string", "description": "Working directory for the command."},
                    STDIN: {"type": "string", "description": "Text for the command's standard input."},
                },
                "required": [COMMAND],
                "additionalProperties": False,
            },
        )
        return [describe, run]

    def _describe(self, ref: str | None) -> types.CallToolResult:
        if not ref:
            listing = [
                {"command": " ".join(c.path), "help": c.help.splitlines()[0] if c.help else ""}
                for c in self.tools.values()
            ]
            text = "\n".join(f"{c['command']}: {c['help']}" for c in listing)
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=text)], structured_content={"commands": listing}
            )
        cmd = self.command(ref)
        description = tool_description(cmd, self.prog)
        schema = input_schema(cmd)
        text = f"{description}\n\nArguments (JSON Schema):\n{json.dumps(schema, indent=1)}"
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=text)],
            structured_content={"command": " ".join(cmd.path), "description": description, "input_schema": schema},
        )

    def resolve(self, name: str, arguments: Mapping[str, Any]) -> Call:
        if name == self.raw_name:
            return Call([str(a) for a in arguments.get(RAW_ARGS, [])], arguments)
        if self.mode is Mode.CATALOG:
            if name == self.describe_name:
                return Call(None, arguments, described=self._describe(arguments.get(COMMAND)))
            if name == self.run_name:
                cmd = self.command(str(arguments.get(COMMAND, "")))
                inner = arguments.get(ARGUMENTS) or {}
                if not isinstance(inner, dict):
                    msg = f"{ARGUMENTS}: expected an object, got {inner!r}"
                    raise TypeError(msg)
                merged = {**inner, **{k: arguments[k] for k in (CWD, STDIN) if k in arguments}}
                return Call(argv_mod.to_argv(cmd, merged), merged, cmd.output)
        cmd = self.tools.get(name) if self.mode is Mode.TOOLS else None
        if cmd is None:
            msg = f"no tool named {name!r}"
            raise KeyError(msg)
        return Call(argv_mod.to_argv(cmd, arguments), arguments, cmd.output)


def _text(data: bytes, limit: int) -> str:
    text = data[:limit].decode(errors="replace")
    if len(data) > limit:
        text += f"\n[{len(data) - limit} more bytes cut]"
    return text


def _error(text: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=True)


def subprocess_runner(command: Sequence[str]) -> Runner:
    """Run the CLI as `command` followed by the checked argv."""

    async def run(inv: Invocation) -> Completed:
        proc = await anyio.run_process(
            [*command, *inv.argv],
            input=inv.stdin,
            cwd=inv.cwd,
            env={**os.environ, **inv.env},
            check=False,
            # no controlling terminal: a command that opens /dev/tty to ask a
            # person fails at once instead of waiting out the timeout
            start_new_session=True,
        )
        return Completed(proc.returncode, proc.stdout, proc.stderr)

    return run


def result(kind: str, inv: Invocation, done: Completed, limit: int) -> types.CallToolResult:
    """Shape what the CLI printed as `kind` says: text, json or image/<type>."""
    err = _text(done.stderr, limit)
    meta: dict[str, Any] = {"argv": list(inv.argv), "exit_code": done.exit_code, "stderr": err}
    stderr_block = [types.TextContent(type="text", text="[stderr]\n" + err)] if err else []
    if done.exit_code == 0 and kind.startswith("image/"):
        image = types.ImageContent(type="image", data=base64.b64encode(done.stdout).decode(), mime_type=kind)
        return types.CallToolResult(content=[image, *stderr_block], structured_content=meta)
    out = _text(done.stdout, limit)
    text = out
    if err:
        text += ("\n" if text and not text.endswith("\n") else "") + "[stderr]\n" + err
    if done.exit_code:
        text += f"\n[exit {done.exit_code}]"
    content: list[types.ContentBlock] = [types.TextContent(type="text", text=text)]
    if done.exit_code or kind != Output.JSON:
        return types.CallToolResult(
            content=content, structured_content={**meta, "stdout": out}, is_error=done.exit_code != 0
        )
    try:
        parsed = json.loads(done.stdout)
    except ValueError as e:
        return _error(f"{text}\n[stdout is not JSON: {e}]")
    return types.CallToolResult(content=content, structured_content={**meta, "result": parsed})


async def run(
    config: Config, args: Sequence[str], arguments: Mapping[str, Any], kind: str | None = None
) -> types.CallToolResult:
    inv = Invocation(
        argv=(*config.prefix_args, *args),
        cwd=arguments.get(CWD) or None,
        stdin=str(arguments.get(STDIN) or "").encode(),
        env=config.env,
    )
    runner = config.runner or subprocess_runner(config.command)
    try:
        with anyio.fail_after(config.timeout):
            done = await runner(inv)
    except TimeoutError:
        return _error(f"{list(inv.argv)} ran past {config.timeout}s and was stopped")
    except OSError as e:
        return _error(f"{list(inv.argv)} did not start: {e}")
    return result(kind or config.output, inv, done, config.max_output)


def create(parser: argparse.ArgumentParser, config: Config) -> Server[Any]:
    catalogue = Catalogue.of(parser, config)

    async def list_tools(
        _ctx: ServerRequestContext, _params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=catalogue.list())

    async def call_tool(_ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
        try:
            call = catalogue.resolve(params.name, params.arguments or {})
        except (argv_mod.ArgvError, KeyError, ValueError, TypeError) as e:
            return _error(str(e).strip("'\""))
        if call.described is not None:
            return call.described
        if call.argv is None:
            return _error(f"{params.name} resolved to nothing to run")
        return await run(config, call.argv, call.arguments, call.output)

    return Server(f"argparse2mcp-{parser.prog}", on_list_tools=list_tools, on_call_tool=call_tool)


async def serve_stdio(server: Server[Any]) -> None:
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


__all__ = [
    "Call",
    "Catalogue",
    "Completed",
    "Config",
    "Invocation",
    "Mode",
    "Runner",
    "create",
    "result",
    "run",
    "serve_stdio",
    "subprocess_runner",
]
