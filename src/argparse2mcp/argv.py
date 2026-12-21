"""Tool arguments to argv, and the round trip that proves the argv means
what the arguments said."""

from __future__ import annotations

import argparse
import contextlib
import copy
from typing import TYPE_CHECKING, Any, Final, NoReturn

from .schema import CWD, STDIN, Shape, is_known, shape

if TYPE_CHECKING:
    from collections.abc import Mapping

    from .introspect import Command, Param


class ArgvError(Exception):
    pass


class _ParseError(Exception):
    pass


class _Incomparable(Exception):
    pass


def _long(action: argparse.Action) -> str:
    return max(action.option_strings, key=len)


def _joined(flag: str, value: object) -> list[str]:
    # an attached value cannot be mistaken for an option, whatever it starts with
    text = str(value)
    if len(flag) == 2 and flag[0] != flag[1]:
        # `-r` plus nothing attached is `-r` alone; an empty token is never an option
        return [flag, text] if not text else [flag + text]
    return [f"{flag}={text}"]


def _toggle(action: argparse.Action, on: bool) -> str:
    neg = [o for o in action.option_strings if o.startswith("--no-")]
    pos = [o for o in action.option_strings if o not in neg]
    return (pos if on else neg)[0]


def _option_tokens(param: Param, value: Any) -> list[str]:
    a = param.action
    flag = _long(a)
    match shape(a):
        case Shape.FLAG:
            return [flag] if value else []
        case Shape.TOGGLE:
            return [] if value is None else [_toggle(a, bool(value))]
        case Shape.COUNT:
            return [flag] * int(value)
        case Shape.VALUE:
            return _joined(flag, value)
        case Shape.LIST:
            if isinstance(a, argparse._AppendAction | argparse._ExtendAction):
                return [t for v in value for t in _joined(flag, v)]
            if len(value) == 1:
                return _joined(flag, value[0])
            return [flag, *map(str, value)] if value else []
        case Shape.LISTS:
            return [t for item in value for t in (flag, *map(str, item))]


def _positional_tokens(param: Param, value: Any) -> list[str]:
    if shape(param.action) is Shape.LIST:
        return [str(v) for v in value]
    return [str(value)]


_EXPECTED: Final = {
    Shape.FLAG: "a boolean",
    Shape.TOGGLE: "a boolean",
    Shape.COUNT: "a non-negative integer",
    Shape.VALUE: "a string or a number",
    Shape.LIST: "a list of strings or numbers",
    Shape.LISTS: "a list of lists",
}


def _is_scalar(v: object) -> bool:
    return isinstance(v, str | int | float) and not isinstance(v, bool)


def _check_type(param: Param, value: Any) -> None:
    """Refuse a value of the wrong JSON type: str() would turn a list into
    one string argument, and argparse would accept it."""
    s = shape(param.action)
    match s:
        case Shape.FLAG | Shape.TOGGLE:
            ok = isinstance(value, bool)
        case Shape.COUNT:
            ok = isinstance(value, int) and not isinstance(value, bool) and value >= 0
        case Shape.VALUE:
            ok = _is_scalar(value)
        case Shape.LIST:
            ok = isinstance(value, list) and all(map(_is_scalar, value))
        case Shape.LISTS:
            ok = isinstance(value, list) and all(isinstance(i, list) and all(map(_is_scalar, i)) for i in value)
    if not ok:
        msg = f"{param.key}: expected {_EXPECTED[s]}, got {value!r}"
        raise ArgvError(msg)


def build(cmd: Command, arguments: Mapping[str, Any]) -> list[str]:
    known = {p.key for p in cmd.params} | {CWD, STDIN}
    if unknown := sorted(set(arguments) - known):
        msg = f"unknown arguments: {', '.join(unknown)}"
        raise ArgvError(msg)
    for p in cmd.params:
        if arguments.get(p.key) is not None:
            _check_type(p, arguments[p.key])
    argv: list[str] = []
    for i, level in enumerate(cmd.levels):
        here = [p for p in cmd.params if p.level == i and p.key in arguments and arguments[p.key] is not None]
        for p in here:
            if p.action.option_strings:
                argv += _option_tokens(p, arguments[p.key])
        positional: list[str] = []
        for p in here:
            if not p.action.option_strings:
                positional += _positional_tokens(p, arguments[p.key])
        remainder = any(p.action.nargs == argparse.REMAINDER for p in here)
        # an option taking several values would swallow the positionals after it
        swallows = any(
            p.action.option_strings
            and not isinstance(p.action, argparse._AppendAction | argparse._ExtendAction)
            and shape(p.action) is Shape.LIST
            for p in here
        )
        if (
            level.token is None
            and positional
            and not remainder
            and (swallows or any(t.startswith("-") for t in positional))
        ):
            argv.append("--")
        argv += positional
        if level.token is not None:
            argv.append(level.token)
    return argv


def _expected(param: Param, value: Any, parser: argparse.ArgumentParser) -> tuple[bool, Any]:
    """(check, value): whether the namespace can be checked for this
    argument, and the value argparse must have stored."""
    a = param.action

    def conv(v: object) -> Any:
        first = parser._get_value(a, str(v))
        # a type without value equality cannot be compared: check acceptance only
        if first != parser._get_value(a, str(v)):
            raise _Incomparable
        return first

    base = copy.copy(a.default) if isinstance(a.default, list) else []
    match shape(a):
        case Shape.FLAG:
            if not value:
                return False, None
            if isinstance(a, argparse._AppendConstAction):
                return True, [*base, a.const]
            return True, a.const
        case Shape.TOGGLE:
            return True, bool(value)
        case Shape.COUNT:
            if not value:
                return False, None
            return True, (a.default or 0) + int(value)
        case Shape.VALUE:
            return True, conv(value)
        case Shape.LIST:
            if isinstance(a, argparse._AppendAction | argparse._ExtendAction):
                return bool(value), [*base, *map(conv, value)]
            return bool(value), [conv(v) for v in value]
        case Shape.LISTS:
            return bool(value), [*base, *([conv(v) for v in item] for item in value)]


def _parse(cmd: Command, argv: list[str]) -> argparse.Namespace:
    def fail(message: str) -> NoReturn:
        raise _ParseError(message)

    parsers = [level.parser for level in cmd.levels]
    for p in parsers:
        p.error = fail  # type: ignore[method-assign]
    try:
        return cmd.root.parse_args(argv)
    finally:
        for p in parsers:
            del p.error


def verify(cmd: Command, arguments: Mapping[str, Any], argv: list[str]) -> None:
    """Parse argv with the CLI's own parser; refuse if the result is not
    what the arguments asked for."""
    try:
        ns = _parse(cmd, argv)
    except (_ParseError, argparse.ArgumentError) as e:
        msg = f"the CLI rejects {argv}: {e}"
        raise ArgvError(msg) from e
    # the CLI's own type callables and actions run here; none may stop the server
    except (Exception, SystemExit) as e:
        msg = f"the CLI's parser failed on {argv}: {type(e).__name__}: {e}"
        raise ArgvError(msg) from e
    dests = {p.action.dest for p in cmd.params}
    for level in cmd.levels:
        sub = next((a for a in level.parser._actions if isinstance(a, argparse._SubParsersAction)), None)
        # an argument that shares the subcommand's dest overwrites it in the namespace
        if level.token is not None and sub is not None and sub.dest != argparse.SUPPRESS and sub.dest not in dests:
            got = getattr(ns, sub.dest, None)
            if got not in _aliases(sub, level.token):
                msg = f"{argv} selects subcommand {got!r}, not {level.token!r}"
                raise ArgvError(msg)
    for p in cmd.params:
        if p.key not in arguments or arguments[p.key] is None or not is_known(p.action):
            continue
        try:
            check, want = _expected(p, arguments[p.key], cmd.levels[p.level].parser)
        except _Incomparable:
            continue
        if not check:
            continue
        got = getattr(ns, p.action.dest, None)
        if got != want:
            msg = f"{p.key}: the CLI parsed {argv} as {got!r}, not {want!r}"
            raise ArgvError(msg)


def _aliases(sub: argparse._SubParsersAction, token: str) -> set[str]:
    target = sub.choices[token]
    return {name for name, child in sub.choices.items() if child is target}


def to_argv(cmd: Command, arguments: Mapping[str, Any]) -> list[str]:
    argv = build(cmd, arguments)
    # a type that checks a path must see the directory the CLI will run in;
    # verify never awaits, so no other call observes the changed cwd
    cwd = arguments.get(CWD)
    try:
        with contextlib.chdir(cwd) if cwd else contextlib.nullcontext():
            verify(cmd, arguments, argv)
    except OSError as e:
        msg = f"{CWD}: {e}"
        raise ArgvError(msg) from e
    return argv
