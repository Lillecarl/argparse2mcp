# argparse2mcp

Serve the commands of an argparse CLI as MCP tools. Each leaf command
becomes one tool, and each argparse action becomes one typed argument.

```sh
argparse2mcp tools mypkg.cli:build_parser            # print the tools as JSON
argparse2mcp serve mypkg.cli:build_parser --command mycli
```

The target is `module:attribute`. The attribute is a parser, or a
function that returns one. With `--capture`, the attribute can be a
`main` function: argparse2mcp runs it until it parses, and takes that
parser.

## What a call does

1. argparse2mcp checks the JSON type of each argument.
2. It builds argv. A parent parser's options go before their
   subcommand. Values attach to their option (`--message=-x`, `-tVALUE`),
   so a value that starts with `-` stays a value. Positionals follow
   `--` when one of them starts with `-`, or when an option before them
   takes several values.
3. It parses that argv with the CLI's own parser and compares the
   namespace with the arguments. A mismatch or a parser error refuses
   the call, and the CLI never runs.
4. It runs the CLI. By default that is a subprocess in a new session,
   so it has no controlling terminal: a command that opens `/dev/tty`
   to ask a person fails at once. The subprocess gets the `_stdin` text
   (empty by default) and the `_cwd` directory. `EDITOR`, `VISUAL` and
   `GIT_EDITOR` are `false`, so a command that opens an editor through
   them fails at once. A CLI with its own editor setting needs `--env`
   or `--prefix-arg` as well.

Step 3 is the guarantee. Argparse has many corner cases: dest
collisions between levels, values that look like options, optional
positionals. argparse2mcp does not model them. It asks the parser.

## Modes

- `tools` (default): one tool per command. Use it with clients that
  defer tool schemas, such as Claude Code's tool search: an unused tool
  costs no context, and a command name is a precise search hit.
- `catalog`: two tools. `PROG_describe` lists the commands, or gives one
  command's description and argument schema. `PROG` runs a command with
  its arguments, through the same round trip. Use it with clients that
  load every schema into context: pyjj's 157 commands give 160 KB of
  schema.

## Tags in the parser

A CLI marks its own parser, beside the code that defines each command:

```python
from argparse2mcp import tags

tags.hide(debug_parser)                 # the command and its subcommands
tags.hide(inner_parser, False)          # serve one again under a hidden parent
tags.hide(parser.add_argument("--internal"))   # one option
tags.output(status_parser, "json")      # stdout is JSON
tags.output(render_parser, "image/png") # stdout is a PNG
```

The marks are a parser default and an Action attribute, so the CLI
parses as before. The keys are a stable contract: a CLI that must not
import argparse2mcp at startup can set them itself, with
`parser.set_defaults(_argparse2mcp_hidden=True)` and
`parser.set_defaults(_argparse2mcp_output="json")`. Commands and options declared `deprecated=True`
(Python 3.13) are left out too. Hiding a required option makes the
command uncallable, so hide the command instead.

## Output

A command prints `text` unless a tag or `--output` says otherwise.

- `text`: stdout and stderr as text.
- `json`: stdout parsed into `structured_content["result"]`. Stdout that
  is not JSON makes the call an error.
- `image/<type>`: stdout as an image block.

`structured_content` also carries `argv`, `exit_code` and `stderr`. A
command that exits non-zero is an error result, whatever its kind.

## Options

- `--include GLOB`, `--exclude GLOB`: select commands by their path,
  such as `git *`.
- `--mode tools|catalog`: see Modes.
- `--output KIND`: the default output kind.
- `--prefix-arg ARG`: put ARG before every command. Use it for a
  global option that the parser does not declare.
- `--raw`: add one more tool that takes argv unchecked.
- `--env KEY=VALUE`: set a variable for the CLI.
- `--timeout SECONDS`: stop a call that runs longer (default 300).

## Library API

A consumer with its own MCP server can use the core without the
server. These names are public; the rest is private.

- `load(target, use_capture=False)` and `capture(main)`: get a parser.
- `commands(parser) -> list[Command]`: one `Command` per served leaf
  command, with `path`, `name`, `help`, `params` and `output`.
- `input_schema(command)`: the JSON Schema of its arguments.
- `to_argv(command, arguments) -> list[str]`: builds argv and runs the
  round trip. It raises `ArgvError` and runs nothing else; it reads
  `_cwd` for the round trip only.
- `tags`: see Tags in the parser.
- `Config`, `create(parser, config)`: the MCP server. `Config.runner`
  takes an `Invocation` (`argv` without the program, `cwd`, `stdin`,
  `env`) and returns a `Completed` (`exit_code`, `stdout`, `stderr`).
  It replaces the subprocess, for example to run the checked argv in
  the consumer's own process. The round trip runs before the runner,
  and the runner owns its isolation.

## Limits

- argparse2mcp sees only what the parser declares. A CLI that edits
  argv before it parses, or adds subcommands at parse time, has
  arguments that no tool shows. `--prefix-arg` and `--raw` cover them.
- A custom `Action` subclass gets a schema from its `nargs`. The round
  trip checks that the CLI accepts the argv, but cannot check the
  value that the action stores.
- A mutually exclusive group is a sentence in the tool description,
  not a schema rule. The parser enforces it in step 3.
- Step 3 runs the CLI's `type` callables in the server process, in
  `_cwd`. A `type` with side effects, such as `argparse.FileType("w")`,
  has those effects before the CLI runs.
- The target must be importable by the interpreter that runs
  argparse2mcp.

## Non-goals

State held between calls. One call is one CLI run. A browser kept
open, or a connection a background task tends for the server's
lifespan, needs an MCP server of its own; `to_argv` and
`input_schema` can still give it typed, checked tools.

## Other projects

- [pycli-mcp](https://github.com/ofek/pycli-mcp) supports argparse as
  experimental. From a reading of its v0.4.0 source: it drops the
  options of parent parsers, passes a count action's value as an
  argument, gives aliases their own tools, and serves Streamable HTTP
  only.
- [cli-mcp](https://pypi.org/project/universal-cli-mcp-server/) parses
  `--help` output for any CLI, and can reflect on argparse objects.

## License

EUPL-1.2. See `LICENSE`.
