from __future__ import annotations

import argparse

from argparse2mcp.introspect import commands
from argparse2mcp.schema import tool_description


def describe(*rules):
    parser = argparse.ArgumentParser(prog="p")
    sub = parser.add_subparsers(dest="command")
    cmd = sub.add_parser("c")
    flags = {
        n: cmd.add_argument(f"--{n}", action="store_true")
        for r in rules
        for n in r
        if f"--{n}" not in cmd._option_string_actions
    }
    for rule in rules:
        cmd.add_mutually_exclusive_group()._group_actions.extend(flags[n] for n in rule)
    return tool_description(next(iter(commands(parser))), "p").splitlines()[1:]


def test_pairs_that_share_a_name_read_as_one_line():
    assert describe(("count", "patch"), ("count", "stat"), ("a", "b"), ("x", "y", "z")) == [
        "Give at most one of: x, y, z.",
        "Do not give count with: patch, stat.",
        "Give at most one of: a, b.",
    ]
