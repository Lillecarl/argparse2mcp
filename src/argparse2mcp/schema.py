"""JSON Schema for a command's arguments."""

from __future__ import annotations

import argparse
from collections import Counter
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Final

if TYPE_CHECKING:
    from .introspect import Command, Param

CWD: Final = "_cwd"
STDIN: Final = "_stdin"


class Shape(StrEnum):
    FLAG = "flag"  # true passes the option once
    TOGGLE = "toggle"  # BooleanOptionalAction: true --x, false --no-x
    COUNT = "count"  # integer: the option repeated N times
    VALUE = "value"  # one value
    LIST = "list"  # several values, flat
    LISTS = "lists"  # append with nargs: one list per occurrence


def is_known(action: argparse.Action) -> bool:
    """Whether the action is one of argparse's own, whose effect on the
    namespace argv building can predict and the round trip can check."""
    return type(action).__module__ == "argparse"


def _multi(nargs: Any) -> bool:
    return nargs in ("*", "+", argparse.REMAINDER) or (isinstance(nargs, int) and nargs != 1)


def shape(action: argparse.Action) -> Shape:
    if isinstance(action, argparse.BooleanOptionalAction):
        return Shape.TOGGLE
    if isinstance(action, argparse._StoreConstAction | argparse._AppendConstAction):
        return Shape.FLAG
    if isinstance(action, argparse._CountAction):
        return Shape.COUNT
    # before _AppendAction, which it subclasses
    if isinstance(action, argparse._ExtendAction):
        return Shape.LIST
    if isinstance(action, argparse._AppendAction):
        return Shape.LISTS if _multi(action.nargs) else Shape.LIST
    if action.nargs == 0:
        return Shape.FLAG
    return Shape.LIST if _multi(action.nargs) else Shape.VALUE


def _scalar(action: argparse.Action) -> dict[str, Any]:
    out: dict[str, Any]
    if action.type is int:
        out = {"type": "integer"}
    elif action.type is float:
        out = {"type": "number"}
    else:
        out = {"type": "string"}
    if action.choices is not None:
        vals = list(action.choices)
        if all(isinstance(v, bool | int | float | str) for v in vals):
            out["enum"] = vals if out["type"] != "string" else [str(v) for v in vals]
    return out


def required(action: argparse.Action) -> bool:
    if action.option_strings:
        return bool(action.required)
    return action.nargs not in ("?", "*", argparse.REMAINDER)


def _describe(action: argparse.Action) -> str:
    parts: list[str] = []
    if action.help:
        parts.append(action.help.replace("%(default)s", str(action.default)).replace("%%", "%"))
    if action.option_strings:
        parts.append(f"({', '.join(action.option_strings)})")
    if action.nargs == argparse.REMAINDER:
        parts.append("Everything after it goes to the command verbatim.")
    return " ".join(parts)


def property_schema(param: Param) -> dict[str, Any]:
    a = param.action
    s = shape(a)
    out: dict[str, Any]
    match s:
        case Shape.FLAG | Shape.TOGGLE:
            out = {"type": "boolean"}
        case Shape.COUNT:
            out = {"type": "integer", "minimum": 0}
        case Shape.VALUE:
            out = _scalar(a)
        case Shape.LIST:
            out = {"type": "array", "items": _scalar(a)}
            if a.nargs == "+" or (
                isinstance(a.nargs, int) and not isinstance(a, argparse._AppendAction | argparse._ExtendAction)
            ):
                out["minItems"] = 1 if a.nargs == "+" else a.nargs
                if isinstance(a.nargs, int):
                    out["maxItems"] = a.nargs
        case Shape.LISTS:
            inner: dict[str, Any] = {"type": "array", "items": _scalar(a)}
            if isinstance(a.nargs, int):
                inner["minItems"] = inner["maxItems"] = a.nargs
            out = {"type": "array", "items": inner}
    if desc := _describe(a):
        out["description"] = desc
    if (
        s in (Shape.VALUE,)
        and a.default not in (None, argparse.SUPPRESS)
        and isinstance(a.default, bool | int | float | str)
    ):
        out["default"] = a.default
    return out


def _mutex_notes(cmd: Command) -> list[str]:
    keys = {id(p.action): p.key for p in cmd.params}
    notes: list[str] = []
    pairs: list[list[str]] = []
    for level in cmd.levels:
        for group in level.parser._mutually_exclusive_groups:
            names = [keys[id(a)] for a in group._group_actions if id(a) in keys]
            if group.required and len(names) > 1:
                notes.append(f"Give exactly one of: {', '.join(names)}.")
            elif len(names) == 2:
                pairs.append(names)
            elif names[1:]:
                notes.append(f"Give at most one of: {', '.join(names)}.")
    return notes + _pair_notes(pairs)


def _pair_notes(pairs: list[list[str]]) -> list[str]:
    """One line per name that refuses several others, not one per pair."""
    notes: list[str] = []
    while pairs:
        hub, count = Counter(name for pair in pairs for name in pair).most_common(1)[0]
        if count == 1:
            return notes + [f"Give at most one of: {', '.join(pair)}." for pair in pairs]
        others = dict.fromkeys(name for pair in pairs if hub in pair for name in pair if name != hub)
        notes.append(f"Do not give {hub} with: {', '.join(others)}.")
        pairs = [pair for pair in pairs if hub not in pair]
    return notes


def tool_description(cmd: Command, prog: str) -> str:
    lines = [cmd.help] if cmd.help else []
    lines.append(f"Runs: {' '.join((prog, *cmd.path))}")
    lines += _mutex_notes(cmd)
    return "\n".join(lines)


def input_schema(cmd: Command) -> dict[str, Any]:
    props = {p.key: property_schema(p) for p in cmd.params}
    req = [p.key for p in cmd.params if required(p.action)]
    props[CWD] = {"type": "string", "description": "Working directory for the command."}
    props[STDIN] = {"type": "string", "description": "Text for the command's standard input; empty when absent."}
    out: dict[str, Any] = {"type": "object", "properties": props, "additionalProperties": False}
    if req:
        out["required"] = req
    return out
