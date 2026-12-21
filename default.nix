{
  pkgs ? import <nixpkgs> { },
}:
rec {
  argparse2mcp = pkgs.python3Packages.callPackage ./package.nix { };
  default = argparse2mcp;

  # live run on the working tree: `nix run --file . tests -- -k name`
  tests = pkgs.writeShellApplication {
    name = "argparse2mcp-tests";
    runtimeInputs = [
      (pkgs.python3.withPackages (p: [
        p.anyio
        p.mcp
        p.pytest
        p.hypothesis
      ]))
    ];
    text = ''
      export PYTHONPATH="$PWD/src''${PYTHONPATH:+:$PYTHONPATH}"
      exec python -m pytest "$@"
    '';
  };

  shell = pkgs.mkShell {
    packages = [
      pkgs.ruff
      pkgs.pyrefly
      (pkgs.python3.withPackages (p: [
        p.anyio
        p.mcp
        p.pytest
        p.hypothesis
      ]))
    ];
  };
}
