from __future__ import annotations

import argparse
import sys

import pytest

from argparse2mcp import commands, tags

from . import sample


def by_name():
    return {c.name: c for c in commands(sample.build_parser())}


def test_a_hidden_command_hides_its_subcommands():
    names = by_name()
    assert "debug_internals" not in names


def test_a_subcommand_can_be_served_again_under_a_hidden_parent():
    assert "debug_served" in by_name()


@pytest.mark.skipif(sys.version_info < (3, 13), reason="add_parser(deprecated=) is 3.13+")
def test_a_deprecated_command_is_left_out():
    assert "legacy" not in by_name()


def test_a_hidden_option_is_left_out():
    assert "internal" not in [p.key for p in by_name()["kinds"].params]


@pytest.mark.skipif(sys.version_info < (3, 13), reason="add_argument(deprecated=) is 3.13+")
def test_a_deprecated_option_is_left_out():
    p = argparse.ArgumentParser(prog="dep")
    p.add_argument("--old", deprecated=True)
    p.add_argument("--new")
    (cmd,) = commands(p)
    assert [q.key for q in cmd.params] == ["new"]


def test_output_is_inherited_by_subcommands():
    names = by_name()
    assert (names["group_push"].output, names["png"].output, names["kinds"].output) == ("json", "image/png", None)


def test_an_unknown_output_kind_is_refused():
    with pytest.raises(ValueError, match="none of text, json"):
        tags.output(argparse.ArgumentParser(), "yaml")
