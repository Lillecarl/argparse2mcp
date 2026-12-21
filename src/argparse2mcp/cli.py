"""argparse2mcp: serve an argparse CLI's commands as MCP tools."""

from __future__ import annotations

import argparse
import json
import shlex
import sys

import anyio

from . import introspect, server


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="argparse2mcp", description=__doc__)
    sub = parser.add_subparsers(dest="verb", required=True)

    def target(p: argparse.ArgumentParser) -> None:
        p.add_argument("target", help="module:attr -- a parser, or a callable that returns one")
        p.add_argument(
            "--capture",
            action="store_true",
            help="target is a main function: run it until it parses, and take that parser",
        )
        p.add_argument("--include", action="append", default=[], metavar="GLOB", help="only commands matching")
        p.add_argument("--exclude", action="append", default=[], metavar="GLOB", help="no commands matching")

    serve = sub.add_parser("serve", help="run the MCP server on stdio")
    target(serve)
    serve.add_argument(
        "--command",
        help="how to run the CLI, shell-quoted (default: the target module with python -m)",
    )
    serve.add_argument(
        "--prefix-arg",
        action="append",
        default=[],
        metavar="ARG",
        help="argument placed before every command, such as a global option the parser does not declare",
    )
    serve.add_argument("--raw", action="store_true", help="also expose an unchecked tool that takes argv")
    serve.add_argument("--timeout", type=float, default=300.0, help="seconds per call (default %(default)s)")

    tools = sub.add_parser("tools", help="print the tools as JSON")
    target(tools)
    return parser


def _default_command(target: str) -> tuple[str, ...]:
    module = target.partition(":")[0].removesuffix(".__main__")
    return (sys.executable, "-m", module)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        parser = introspect.load(args.target, use_capture=args.capture)
    except introspect.IntrospectError as e:
        print(f"argparse2mcp: {e}", file=sys.stderr)
        return 1
    config = server.Config(
        command=tuple(shlex.split(args.command)) if getattr(args, "command", None) else _default_command(args.target),
        prefix_args=tuple(getattr(args, "prefix_arg", ())),
        include=tuple(args.include),
        exclude=tuple(args.exclude),
        raw=getattr(args, "raw", False),
        timeout=getattr(args, "timeout", 300.0),
    )
    if args.verb == "tools":
        catalogue = server.Catalogue.of(parser, config)
        print(
            json.dumps(
                [t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in catalogue.list()], indent=2
            )
        )
        return 0
    anyio.run(server.serve_stdio, server.create(parser, config))
    return 0
