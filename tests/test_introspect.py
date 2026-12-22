from __future__ import annotations

from argparse2mcp import capture, commands, input_schema, load

from . import sample


def by_name():
    return {c.name: c for c in commands(sample.build_parser())}


def test_one_tool_per_leaf_and_no_alias_copies():
    assert sorted(by_name()) == ["debug_served", "exec", "group_fetch", "group_push", "kinds", "mutex", "png", "run"]


def test_parent_options_belong_to_every_leaf():
    push = by_name()["group_push"]
    assert [(p.key, p.level) for p in push.params] == [
        ("repository", 0),
        ("verbose", 0),
        ("remote", 1),
        ("bookmark", 2),
        ("dry_run", 2),
    ]


def test_help_comes_from_the_description_or_the_add_parser_help():
    names = by_name()
    assert names["group_fetch"].help == "Fetch from the remote."
    assert names["group_push"].help == "push a bookmark"


def test_schema_types():
    props = input_schema(by_name()["kinds"])["properties"]
    assert props["number"]["type"] == "integer"
    assert props["ratio"] == {"type": "number", "description": "(--ratio)", "default": 0.5}
    assert props["color"]["enum"] == ["auto", "always", "never"]
    assert props["verbose"]["type"] == "integer"
    assert props["quiet"]["type"] == "boolean"
    assert props["no_sign"]["type"] == "boolean"
    assert props["tag"]["type"] == "array"
    assert props["pair"]["items"] == {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2}
    assert "hidden" not in props
    assert input_schema(by_name()["kinds"])["required"] == ["name"]


def test_load_takes_a_parser_factory():
    assert load("tests.sample:build_parser").prog == "sample"


def test_capture_takes_the_parser_main_parses_with():
    assert capture(sample.main).prog == "sample"


def test_load_with_capture():
    assert load("tests.sample:main", use_capture=True).prog == "sample"
