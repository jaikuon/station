# The `station` command. Keel.
{
  lib,
  python3Packages,
  git,
  openssh,
  curl,
  systemd,
  efibootmgr,
  tmux,
  coreutils,
  procps,
  dconf,
  util-linux,
  less,
}:
python3Packages.buildPythonApplication {
  pname = "station";
  version = "1.0.0";
  pyproject = true;
  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [
      ./pyproject.toml
      ./station
      ./tests
    ];
  };

  # The default paint ships inside the package, so the desk always has a
  # known-good fallback.
  postPatch = ''
    mkdir -p station/data
    cp ${../paint/watches.json} station/data/watches.json
  '';

  build-system = [ python3Packages.setuptools ];
  dependencies = [ python3Packages.astral ];
  nativeCheckInputs = [
    python3Packages.pytestCheckHook
    git
  ];

  makeWrapperArgs = [
    "--prefix"
    "PATH"
    ":"
    (lib.makeBinPath [
      git
      openssh
      curl
      systemd
      efibootmgr
      tmux
      coreutils
      procps
      dconf
      util-linux
      less
    ])
  ];

  meta = {
    description = "Look after the station: deploys, the courier, the Three Watches, Jarvis's bells";
    mainProgram = "station";
  };
}
