#!/usr/bin/env python3
"""Check that site/download.html agrees with the verified release manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def package_version() -> str:
    text = (ROOT / "src" / "chaosmind" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    if not match:
        raise RuntimeError("could not read __version__")
    return match.group(1)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", default=str(ROOT / "docs" / "release_manifest.json"))
    parser.add_argument("--site", default=str(ROOT / "site" / "download.html"))
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    site_path = Path(args.site)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    site_text = site_path.read_text(encoding="utf-8")

    version = package_version()
    if manifest["version"] != version:
        print(f"FAIL: manifest version {manifest['version']} != package version {version}")
        return 1

    portable = manifest["verified_portable_build"]
    filename = portable["filename"]
    sha256 = portable["sha256"]
    size = portable["size"]
    release_url = portable["release_url"]

    expected_filename = f"INQORIS-{version}-x64-portable.zip"
    if filename != expected_filename:
        print(f"FAIL: manifest filename {filename} != {expected_filename}")
        return 1

    if version not in site_text:
        print("FAIL: site does not mention the version")
        return 1
    if filename not in site_text:
        print("FAIL: site does not mention the portable filename")
        return 1
    if sha256 not in site_text:
        print("FAIL: site does not mention the portable SHA-256")
        return 1
    if release_url not in site_text:
        print("FAIL: site does not mention the release URL")
        return 1

    artifact_path = ROOT / portable["path"]
    if artifact_path.is_file():
        actual_sha = sha256_file(artifact_path)
        actual_size = artifact_path.stat().st_size
        if actual_sha != sha256:
            print(f"FAIL: on-disk SHA-256 {actual_sha} != manifest {sha256}")
            return 1
        if actual_size != size:
            print(f"FAIL: on-disk size {actual_size} != manifest {size}")
            return 1
        print(f"OK: site, manifest and on-disk artifact agree ({filename}, {size} bytes, {sha256})")
    else:
        print(f"OK: site and manifest agree ({filename}, {sha256}); artifact not present on disk, on-disk check skipped")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
