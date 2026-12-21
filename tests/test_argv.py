from __future__ import annotations

import argparse

import pytest
from hypothesis import given
from hypothesis import strategies as st

from argparse2mcp import ArgvError, commands, to_argv
from argparse2mcp.schema import Shape, shape
from argparse2mcp.schema import required as schema_required

from . import sample

CMDS = {c.name: c for c in commands(sample.build_parser())}


def parsed(name: str, arguments: dict) -> argparse.Namespace:
    argv = to_argv(CMDS[name], arguments)
    return sample.build_parser().parse_args(argv)


def test_values_that_look_like_options_stay_values():
    ns = parsed("kinds", {"name": "-x", "rest": ["--y", "-"], "message": "--fix", "number": -3, "tag": ["-a", "-b"]})
    assert (ns.name, ns.rest, ns.message, ns.number, ns.tag) == ("-x", ["--y", "-"], "--fix", -3, ["-a", "-b"])


def test_parent_options_go_before_their_subcommand():
    argv = to_argv(CMDS["group_push"], {"repository": "/r", "verbose": 2, "remote": "up", "bookmark": "main"})
    assert argv == ["--repository=/r", "-v", "-v", "group", "--remote=up", "push", "main"]


def test_flag_kinds():
    ns = parsed(
        "kinds", {"name": "a", "quiet": True, "no_sign": True, "mode": True, "add_x": True, "color_words": False}
    )
    assert (ns.quiet, ns.sign, ns.mode, ns.xs, ns.color_words) == (True, False, "fast", ["x"], False)


def test_pairs_and_extend():
    ns = parsed("kinds", {"name": "a", "pair": [["k", "v"], ["k2", "v2"]], "path": ["p", "q"]})
    assert ns.pair == [["k", "v"], ["k2", "v2"]]
    assert ns.path == ["p", "q"]


def test_remainder_passes_everything():
    ns = parsed("run", {"shell": True, "argv": ["ls", "-la", "--color"]})
    assert ns.argv == ["ls", "-la", "--color"]


def test_the_cli_rejects_both_sides_of_a_mutex():
    with pytest.raises(ArgvError, match="not allowed with"):
        to_argv(CMDS["mutex"], {"before": "a", "after": "b"})


def test_unknown_argument():
    with pytest.raises(ArgvError, match="unknown arguments: bogus"):
        to_argv(CMDS["mutex"], {"bogus": 1})


def test_a_list_for_a_single_value_is_refused():
    with pytest.raises(ArgvError, match="message: expected a string or a number, got \\['a'\\]"):
        to_argv(CMDS["kinds"], {"name": "a", "message": ["a"]})


def test_a_bad_choice_is_the_clis_own_error():
    with pytest.raises(ArgvError, match="invalid choice"):
        to_argv(CMDS["kinds"], {"name": "a", "color": "pink"})


def test_a_value_the_cli_parses_differently_is_refused():
    # argparse lets a subcommand's default overwrite its parent's value
    p = argparse.ArgumentParser(prog="clash")
    p.add_argument("--level", default="root")
    p.add_subparsers(dest="cmd").add_parser("go").add_argument("--level", default="sub")
    (cmd,) = commands(p)
    assert [q.key for q in cmd.params] == ["level", "go_level"]
    with pytest.raises(ArgvError, match="parsed"):
        to_argv(cmd, {"level": "mine"})


text = st.text(st.characters(exclude_categories=["Cs"], exclude_characters="\x00"), max_size=12)


def _value(param):
    a = param.action
    if a.choices:
        return st.sampled_from(list(a.choices))
    if a.type is int:
        return st.integers(-(10**6), 10**6)
    if a.type is float:
        return st.floats(allow_nan=False, allow_infinity=False, width=32)
    return text


def _arguments(cmd):
    items, required = {}, {}
    for p in cmd.params:
        a, s = p.action, shape(p.action)
        if s in (Shape.FLAG, Shape.TOGGLE):
            v = st.booleans()
        elif s is Shape.COUNT:
            v = st.integers(0, 4)
        elif s is Shape.VALUE:
            v = _value(p)
        elif s is Shape.LIST:
            # a positional list after "--", or one --x=v per value
            v = st.lists(_value(p), min_size=1 if a.nargs == "+" else 0, max_size=3)
        else:  # one occurrence per item; argparse reads dash-led items as options
            v = st.lists(st.lists(text.filter(lambda t: not t.startswith("-")), min_size=2, max_size=2), max_size=2)
        (required if schema_required(a) else items)[p.key] = v
    return st.fixed_dictionaries(required, optional=items)


@pytest.mark.parametrize("name", ["kinds", "group_push", "group_fetch"])
@given(data=st.data())
def test_any_value_round_trips(name, data):
    to_argv(CMDS[name], data.draw(_arguments(CMDS[name])))
