#!/usr/bin/env python3
# Copyright (C) 2026 Hugo Proost
# License: GNU General Public License v2 (see LICENSE)
"""Build the Checkmk extension package (.mkp) from this source tree.

Layout of an MKP (Checkmk 2.4, see cmk/mkp_tool/_mkp.py):
    <name>-<version>.mkp  (tar.gz)
      info                    manifest as Python literal
      info.json               same manifest as JSON
      <part>.tar              one archive per package part

Parts used here:
    cmk_addons_plugins  ~/local/lib/python3/cmk_addons/plugins/
    agents              ~/local/share/check_mk/agents/
    lib                 ~/local/lib/
    doc                 documentation, including the GPL text

Usage:  python3 build_mkp.py [--version X.Y.Z] [--outdir DIR]
Python 3 standard library only.
"""

import argparse
import io
import json
import pprint
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"

MANIFEST = {
    "title": "SSL Certificates (CN naming)",
    "name": "ssl_certificates_cn",
    "description": (
        "Agent check for X.509 certificates in files (Linux) and in the certificate "
        "store (Windows). The service item can be the subject common name, the first "
        "subject alternative name, or the file path / thumbprint, with an optional "
        "issuer suffix. Based on sslcertificates by Heinlein Support. "
        "Author: Hugo Proost (h.proost[at]iubentium[dot]nl)."
    ),
    "version": "1.0.0",
    "version.packaged": "2.4.0",
    "version.min_required": "2.4.0",
    "version.usable_until": None,
    "author": "Hugo Proost (h.proost[at]iubentium[dot]nl)",
    "download_url": "https://github.com/hg-prst/checkmk/tree/main/ssl-certificates-cn",
}

PARTS = ("cmk_addons_plugins", "agents", "lib", "doc")


def collect_files() -> dict[str, list[Path]]:
    found: dict[str, list[Path]] = {}
    for part in PARTS:
        root = SRC / part
        files: list[Path] = []
        if root.is_dir():
            for path in sorted(root.rglob("*")):
                if not path.is_file():
                    continue
                rel = path.relative_to(root)
                if "__pycache__" in rel.parts or path.suffix in {".pyc", ".pyo"}:
                    continue
                files.append(rel)
        if files:
            found[part] = files
    return found


def _info(name: str, size: int, mode: int, mtime: int) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.size, info.mode, info.mtime = size, mode, mtime
    info.uid = info.gid = 0
    info.uname = info.gname = "root"
    info.type = tarfile.REGTYPE
    return info


def _mode(part: str) -> int:
    # Checkmk marks every file in the agents part executable.
    return 0o755 if part == "agents" else 0o644


def build_part_tar(part: str, files: list[Path], mtime: int) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for rel in files:
            data = (SRC / part / rel).read_bytes()
            tar.addfile(_info(str(rel), len(data), _mode(part), mtime), io.BytesIO(data))
    return buf.getvalue()


def build(version: str, outdir: Path) -> Path:
    mtime = int(time.time())
    files = collect_files()
    manifest = {**MANIFEST, "version": version, "files": {part: [str(path) for path in paths] for part, paths in files.items()}}
    members = [
        ("info", (pprint.pformat(manifest) + "\n").encode()),
        ("info.json", json.dumps(manifest).encode()),
    ]
    for part, paths in files.items():
        members.append((f"{part}.tar", build_part_tar(part, paths, mtime)))
    outdir.mkdir(parents=True, exist_ok=True)
    target = outdir / f"{manifest['name']}-{version}.mkp"
    with tarfile.open(target, mode="w:gz", format=tarfile.GNU_FORMAT) as tgz:
        for name, data in members:
            tgz.addfile(_info(name, len(data), 0o644, mtime), io.BytesIO(data))
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", default=MANIFEST["version"])
    parser.add_argument("--outdir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    target = build(args.version, args.outdir)
    print(f"Built {target}")


if __name__ == "__main__":
    main()
