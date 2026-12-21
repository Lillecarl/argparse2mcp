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
   subcommand. Values attach to their option (`--message=-x`), so a
   value that starts with `-` stays a value. Positionals follow `--`
   when one of them starts with `-`, or when an option before them
   takes several values.
3. It parses that argv with the CLI's own parser and compares the
   namespace with the arguments. A mismatch or a parser error refuses
   the call, and the CLI never runs.
4. It runs the CLI as a subprocess. The subprocess gets the `_stdin`
   text (empty by default) and the `_cwd` directory. `EDITOR`,
   `VISUAL` and `GIT_EDITOR` are `false`, so a command that opens an
   editor through them fails at once. A CLI with its own editor
   setting needs `--env` or `--prefix-arg` as well.

Step 3 is the guarantee. Argparse has many corner cases: dest
collisions between levels, values that look like options, optional
positionals. argparse2mcp does not model them. It asks the parser.

## Options

- `--include GLOB`, `--exclude GLOB`: select commands by their path,
  such as `git *`. A large CLI gives a large tool list: pyjj's 157
  commands give 160 KB of schema.
- `--prefix-arg ARG`: put ARG before every command. Use it for a
  global option that the parser does not declare.
- `--raw`: add one more tool that takes argv unchecked.
- `--env KEY=VALUE`: set a variable for the CLI.
- `--timeout SECONDS`: kill a call that runs longer (default 300).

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

## Other projects

- [pycli-mcp](https://github.com/ofek/pycli-mcp) supports argparse as
  experimental. From a reading of its v0.4.0 source: it drops the options of parent parsers,
  passes a count action's value as an argument, gives aliases their own
  tools, and serves Streamable HTTP only.
- [cli-mcp](https://pypi.org/project/universal-cli-mcp-server/) parses
  `--help` output for any CLI, and can reflect on argparse objects.

## License

EUPL-1.2. See `LICENSE`.
