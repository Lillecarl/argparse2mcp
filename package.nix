{
  lib,
  buildPythonPackage,
  hatchling,
  anyio,
  mcp,
  pytestCheckHook,
  hypothesis,
}:
buildPythonPackage {
  pname = "argparse2mcp";
  version = "0.2.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [
      ./pyproject.toml
      ./README.md
      ./LICENSE
      ./src
      ./tests
    ];
  };

  build-system = [ hatchling ];
  dependencies = [
    anyio
    mcp
  ];
  nativeCheckInputs = [
    pytestCheckHook
    hypothesis
  ];
  pythonImportsCheck = [ "argparse2mcp" ];

  meta = {
    description = "Serve an argparse CLI's commands as MCP tools";
    license = lib.licenses.eupl12;
    mainProgram = "argparse2mcp";
  };
}
