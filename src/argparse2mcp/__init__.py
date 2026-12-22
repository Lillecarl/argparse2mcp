"""Serve an argparse CLI's commands as MCP tools."""

from __future__ import annotations

from . import tags
from .argv import ArgvError, to_argv
from .introspect import Command, IntrospectError, capture, commands, load
from .schema import input_schema
from .server import Catalogue, Completed, Config, Invocation, Mode, create

__all__ = [
    "ArgvError",
    "Catalogue",
    "Command",
    "Completed",
    "Config",
    "IntrospectError",
    "Invocation",
    "Mode",
    "capture",
    "commands",
    "create",
    "input_schema",
    "load",
    "tags",
    "to_argv",
]
