# argparse2mcp

- VCS: `pyjj` (jj, colocated).
- Tests: `nix run --file . tests -- -q` (live tree); `nix build --file . argparse2mcp` runs them in the sandbox.
- Lint: `nix develop --file . shell --command bash -c 'ruff check src tests; ruff format --check src tests; pyrefly check src'`.
- Core rule: every argv is parsed back by the CLI's own parser and compared with the tool arguments (`argv.verify`) before anything runs. A new action kind needs a `Shape`, an `_expected` arm and a round-trip test; never skip the check to make a case pass.
- `tests/test_argv.py::test_any_value_round_trips` is the property test; extend `tests/sample.py` for new action kinds.
- Tags (`tags.py`) ride on `set_defaults` and Action attributes; argparse refuses unknown keywords, so no other channel exists.
- The public API is what README "Library API" lists; keep it stable.
- Uses argparse privates (`_actions`, `_get_value`, `_mutually_exclusive_groups`); a Python bump can move them.
- MCP SDK is v2 (`mcp` 2.x, `mcp_types`, low-level `Server(on_list_tools=..., on_call_tool=...)`).
