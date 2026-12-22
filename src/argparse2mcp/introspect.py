"""Read an argparse parser tree into commands: one per leaf parser."""

from __future__ import annotations

import argparse
import importlib
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final

from . import tags

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence

TOOL_NAME_MAX: Final = 64
_NAME_BAD: Final = re.compile(r"[^A-Za-z0-9_-]")


class IntrospectError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Param:
    """One argparse action, as a tool argument.

    `level` indexes `Command.levels`: the parser the action belongs to, so
    argv places it before the next subcommand token.
    """

    key: str
    action: argparse.Action
    level: int


@dataclass(frozen=True, slots=True)
class Level:
    parser: argparse.ArgumentParser
    # the subcommand token that selects the next level; None on the leaf
    token: str | None


@dataclass(frozen=True, slots=True)
class Command:
    path: tuple[str, ...]
    levels: tuple[Level, ...]
    params: tuple[Param, ...]
    help: str
    name: str = field(default="")
    # an output kind the CLI declared with `tags.output`; None: the server's default
    output: str | None = None

    @property
    def root(self) -> argparse.ArgumentParser:
        return self.levels[0].parser

    @property
    def leaf(self) -> argparse.ArgumentParser:
        return self.levels[-1].parser


class _Captured(Exception):
    def __init__(self, parser: argparse.ArgumentParser) -> None:
        self.parser = parser


def capture(main: Callable[..., Any], argv: Sequence[str] = ()) -> argparse.ArgumentParser:
    """Run `main` until it parses, and return the parser it parses with.

    Everything `main` does before parsing runs for real, so prefer a
    function that only builds the parser.
    """
    saved = (argparse.ArgumentParser.parse_args, argparse.ArgumentParser.parse_known_args)

    def grab(self: argparse.ArgumentParser, *_a: object, **_k: object) -> Any:
        raise _Captured(self)

    argparse.ArgumentParser.parse_args = grab  # type: ignore[method-assign]
    argparse.ArgumentParser.parse_known_args = grab  # type: ignore[method-assign]
    try:
        main(list(argv))
    except _Captured as c:
        return c.parser
    finally:
        argparse.ArgumentParser.parse_args, argparse.ArgumentParser.parse_known_args = saved  # type: ignore[method-assign]
    msg = f"{main!r} returned without parsing arguments"
    raise IntrospectError(msg)


def load(target: str, *, use_capture: bool = False) -> argparse.ArgumentParser:
    """`module:attr`, where attr is a parser, a callable that returns
    one, or (with `use_capture`) a main function that parses."""
    module, sep, attr = target.partition(":")
    if not sep or not attr:
        msg = f"target {target!r} is not module:attribute"
        raise IntrospectError(msg)
    obj: Any = importlib.import_module(module)
    for part in attr.split("."):
        obj = getattr(obj, part)
    if isinstance(obj, argparse.ArgumentParser):
        return obj
    if not callable(obj):
        msg = f"{target} is neither a parser nor callable"
        raise IntrospectError(msg)
    if use_capture:
        return capture(obj)
    result = obj()
    if not isinstance(result, argparse.ArgumentParser):
        msg = f"{target}() returned {type(result).__name__}, not a parser; pass --capture to run it as a main function"
        raise IntrospectError(msg)
    return result


def _subparsers(parser: argparse.ArgumentParser) -> argparse._SubParsersAction | None:
    return next((a for a in parser._actions if isinstance(a, argparse._SubParsersAction)), None)


def _own_actions(parser: argparse.ArgumentParser) -> Iterator[argparse.Action]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction | argparse._HelpAction | argparse._VersionAction):
            continue
        if action.help == argparse.SUPPRESS or tags.action_hidden(action):
            continue
        yield action


def _walk(
    parser: argparse.ArgumentParser, path: tuple[str, ...], levels: tuple[Level, ...], help_: str
) -> Iterator[tuple[tuple[str, ...], tuple[Level, ...], str]]:
    sub = _subparsers(parser)
    if sub is None:
        yield path, (*levels, Level(parser, None)), help_
        return
    helps = {a.dest: a.help or "" for a in sub._choices_actions}
    seen: set[int] = set()
    for token, child in sub.choices.items():
        if id(child) in seen:  # an alias of a subcommand already walked
            continue
        seen.add(id(child))
        if tags.deprecated_command(sub, token):
            continue
        yield from _walk(child, (*path, token), (*levels, Level(parser, token)), helps.get(token, ""))


def tool_name(prog: str, path: Sequence[str]) -> str:
    name = _NAME_BAD.sub("_", "_".join(path) if path else prog)
    return name[:TOOL_NAME_MAX]


def _option_key(action: argparse.Action) -> str | None:
    if not action.option_strings:
        return None
    return max(action.option_strings, key=len).lstrip(action.option_strings[0][0]).replace("-", "_")


def commands(parser: argparse.ArgumentParser) -> list[Command]:
    out: list[Command] = []
    for path, levels, help_ in _walk(parser, (), (), parser.description or ""):
        parsers = [level.parser for level in levels]
        if tags.command_hidden(parsers):
            continue
        params: list[Param] = []
        taken: set[str] = set()
        for i, level in enumerate(levels):
            for action in _own_actions(level.parser):
                by_option = _option_key(action)
                # a flag's dest says what it sets, not what passing it means:
                # `--no-sign` stores False in `sign`
                const = isinstance(action, argparse._StoreConstAction | argparse._AppendConstAction)
                key = by_option if const and by_option else action.dest
                if key in taken and by_option:
                    key = by_option
                if key in taken:
                    key = "_".join((*path[:i], key)) if i else f"{parser.prog}_{key}"
                taken.add(key)
                params.append(Param(key, action, i))
        cmd = Command(
            path=path,
            levels=levels,
            params=tuple(params),
            help=(levels[-1].parser.description or help_ or "").strip(),
            name=tool_name(parser.prog, path),
            output=tags.command_output(parsers),
        )
        out.append(cmd)
    return out
