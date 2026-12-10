# SPDX-License-Identifier: GPL-3.0-or-later
{
  lib,
  stdenv,
  python3,
  makeWrapper,
  sequoia-sqv,
  gnupg,
  signify,
  openssl,
}:

let
  src = ../..;
  # single source of the version: __version__ in src/ostracker/__init__.py
  version = lib.head (
    lib.match ''.*__version__ = "([^"]+)".*'' (
      lib.replaceStrings [ "\n" ] [ " " ] (builtins.readFile (src + "/src/ostracker/__init__.py"))
    )
  );
  # the programs that check signatures: sqv (gpg when sqv refuses a format), signify (OpenBSD),
  # openssl (OPNsense)
  checkers = [
    sequoia-sqv
    gnupg
    signify
    openssl
  ];
in
stdenv.mkDerivation {
  pname = "ostracker";
  inherit version;

  src = lib.fileset.toSource {
    root = src;
    fileset = lib.fileset.unions [
      (src + "/ostracker.py")
      (src + "/src")
      (src + "/definitions")
      (src + "/scripts")
      (src + "/tests")
      (src + "/packaging")
      (src + "/CHANGELOG.md")
    ];
  };

  nativeBuildInputs = [ makeWrapper ];
  dontBuild = true;

  # the unit tests: offline, in temporary folders (a local web server on 127.0.0.1)
  doCheck = true;
  nativeCheckInputs = [ python3 ] ++ checkers;
  checkPhase = ''
    runHook preCheck
    export HOME=$TMPDIR
    PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
    runHook postCheck
  '';

  installPhase = ''
    runHook preInstall
    mkdir -p $out/share/ostracker $out/bin
    cp -r ostracker.py src definitions $out/share/ostracker/
    makeWrapper ${python3}/bin/python3 $out/bin/ostracker \
      --add-flags $out/share/ostracker/ostracker.py \
      --prefix PATH : ${lib.makeBinPath checkers}
    runHook postInstall
  '';

  doInstallCheck = true;
  installCheckPhase = ''
    $out/bin/ostracker --version
  '';

  meta = {
    description = "Download operating system images from their official sources and archive old versions";
    mainProgram = "ostracker";
    license = lib.licenses.gpl3Plus;
    platforms = lib.platforms.linux;
  };
}
