"""argparse2mcp: serve an argparse CLI's commands as MCP tools."""

from __future__ import annotations

import argparse
import json
import shlex
import sys

import anyio

from . import introspect, server, tags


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
        p.add_argument(
            "--command",
            help="how to run the CLI, shell-quoted (default: the target module with python -m)",
        )
        p.add_argument(
            "--prefix-arg",
            action="append",
            default=[],
            metavar="ARG",
            help="argument placed before every command, such as a global option the parser does not declare",
        )
        p.add_argument("--raw", action="store_true", help="also expose an unchecked tool that takes argv")
        p.add_argument(
            "--env",
            action="append",
            default=[],
            metavar="KEY=VALUE",
            help="environment for the CLI, on top of EDITOR=VISUAL=GIT_EDITOR=false",
        )
        p.add_argument(
            "--output",
            default="text",
            type=tags.check_output,
            metavar="KIND",
            help="what commands print unless they declare it: text, json or image/<type> (default %(default)s)",
        )
        p.add_argument(
            "--mode",
            choices=[m.value for m in server.Mode],
            default=server.Mode.TOOLS.value,
            help="tools: one tool per command, for clients that defer tool schemas; catalog: a describe "
            "tool and a run tool, for clients that load every schema (default %(default)s)",
        )
        p.add_argument("--timeout", type=float, default=300.0, help="seconds per call (default %(default)s)")

    target(sub.add_parser("serve", help="run the MCP server on stdio"))
    target(sub.add_parser("tools", help="print the tools as JSON"))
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
        command=tuple(shlex.split(args.command)) if args.command else _default_command(args.target),
        prefix_args=tuple(args.prefix_arg),
        include=tuple(args.include),
        exclude=tuple(args.exclude),
        raw=args.raw,
        timeout=args.timeout,
        output=args.output,
        mode=args.mode,
        env={**server.NO_EDITOR, **dict(e.partition("=")[::2] for e in args.env)},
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
