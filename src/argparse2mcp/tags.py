"""Marks a CLI puts on its own parser: what MCP must not serve, and what a
command prints.

argparse has no field for this. `add_argument` and `add_parser` raise on
unknown keywords, so the marks ride on what argparse already carries: a
parser default (`set_defaults`, inherited by subcommands) and an attribute
on the Action object `add_argument` returns.
"""

from __future__ import annotations

import argparse
from enum import StrEnum
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Sequence

HIDDEN: Final = "_argparse2mcp_hidden"
OUTPUT: Final = "_argparse2mcp_output"


class Output(StrEnum):
    TEXT = "text"
    JSON = "json"


def hide(target: argparse.ArgumentParser | argparse.Action, hidden: bool = True) -> None:
    """Keep a command (and its subcommands) or one option out of MCP.

    `hide(parser, False)` on a subcommand serves it again under a hidden
    parent.
    """
    if isinstance(target, argparse.ArgumentParser):
        target.set_defaults(**{HIDDEN: hidden})
    else:
        setattr(target, HIDDEN, hidden)


def output(parser: argparse.ArgumentParser, kind: str) -> None:
    """What the command prints: `"text"`, `"json"`, or an image MIME type
    such as `"image/png"`. Subcommands inherit it."""
    check_output(kind)
    parser.set_defaults(**{OUTPUT: kind})


def check_output(kind: str) -> str:
    if kind in Output.__members__.values() or kind.startswith("image/"):
        return kind
    msg = f"output kind {kind!r} is none of text, json, image/<type>"
    raise ValueError(msg)


def _nearest(parsers: Sequence[argparse.ArgumentParser], key: str) -> object:
    """The value the deepest parser sets, the way a subcommand's default
    overrides its parent's."""
    for parser in reversed(parsers):
        if key in parser._defaults:
            return parser._defaults[key]
    return None


def command_hidden(parsers: Sequence[argparse.ArgumentParser]) -> bool:
    return _nearest(parsers, HIDDEN) is True


def command_output(parsers: Sequence[argparse.ArgumentParser]) -> str | None:
    value = _nearest(parsers, OUTPUT)
    return check_output(value) if isinstance(value, str) else None


def deprecated_command(sub: argparse._SubParsersAction, token: str) -> bool:
    # Python 3.13 added add_parser(deprecated=True); older versions lack the set
    return token in getattr(sub, "_deprecated", ())


def action_hidden(action: argparse.Action) -> bool:
    # `deprecated` is an Action attribute from Python 3.13 on
    return getattr(action, HIDDEN, False) is True or getattr(action, "deprecated", False) is True
