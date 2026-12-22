"""A CLI with every argparse action kind; it prints its namespace as JSON."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Final

from argparse2mcp import tags


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sample", description="Sample CLI.")
    p.add_argument("-R", "--repository", help="workspace path")
    p.add_argument("-v", dest="verbose", action="count", default=0)
    sub = p.add_subparsers(dest="command", required=True)

    kinds = sub.add_parser("kinds", aliases=["k"], help="every action kind")
    kinds.add_argument("name", help="a positional")
    kinds.add_argument("rest", nargs="*")
    kinds.add_argument("--message", "-m")
    kinds.add_argument("-n", dest="number", type=int)
    kinds.add_argument("--ratio", type=float, default=0.5)
    kinds.add_argument("--color", choices=["auto", "always", "never"], default="auto")
    kinds.add_argument("--quiet", action="store_true")
    kinds.add_argument("--no-sign", dest="sign", action="store_false")
    kinds.add_argument("--mode", action="store_const", const="fast")
    kinds.add_argument("--tag", action="append")
    kinds.add_argument("--path", action="extend", nargs="+")
    kinds.add_argument("--add-x", dest="xs", action="append_const", const="x")
    kinds.add_argument("--pair", nargs=2, action="append")
    kinds.add_argument("--color-words", action=argparse.BooleanOptionalAction)
    kinds.add_argument("--hidden", help=argparse.SUPPRESS)
    kinds.add_argument("--files", nargs="*")
    tags.hide(kinds.add_argument("--internal"))

    clash = sub.add_parser("exec", help="a positional that shares the subcommand dest")
    clash.add_argument("command")

    mutex = sub.add_parser("mutex", help="a mutually exclusive group")
    g = mutex.add_mutually_exclusive_group(required=True)
    g.add_argument("--before")
    g.add_argument("--after")

    run = sub.add_parser("run", help="a command and its arguments")
    run.add_argument("--shell", action="store_true")
    run.add_argument("argv", nargs=argparse.REMAINDER)

    group = sub.add_parser("group", help="nested subcommands")
    group.add_argument("--remote", default="origin")
    nested = group.add_subparsers(dest="action", required=True)
    push = nested.add_parser("push", help="push a bookmark")
    push.add_argument("bookmark", nargs="?")
    push.add_argument("--dry-run", action="store_true")
    nested.add_parser("fetch", description="Fetch from the remote.")
    tags.output(group, "json")

    debug = sub.add_parser("debug", help="hidden, with its subcommands")
    tags.hide(debug)
    inner = debug.add_subparsers(dest="what", required=True)
    inner.add_parser("internals")
    tags.hide(inner.add_parser("served", help="served again under a hidden parent"), False)

    # add_parser(deprecated=...) is Python 3.13+
    old = {"deprecated": True} if sys.version_info >= (3, 13) else {}
    sub.add_parser("legacy", help="deprecated", **old)

    png = sub.add_parser("png", help="prints a PNG")
    tags.output(png, "image/png")
    return p


PNG: Final = b"\x89PNG\r\n\x1a\n"


def main(argv: list[str] | None = None) -> int:
    ns = build_parser().parse_args(argv)
    if ns.command == "png":
        sys.stdout.buffer.write(PNG)
        return 0
    json.dump(vars(ns), sys.stdout, sort_keys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
