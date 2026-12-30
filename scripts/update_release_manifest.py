#!/usr/bin/env python3
"""Regenerate release manifest artifact entries from files on disk."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from check_release_consistency import package_version, sha256_file


def load_manifest(path: Path) -> dict:
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def portable_path_for(root: Path, version: str, explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).resolve()
    return root / "dist" / f"INQORIS-{version}-x64-portable.zip"


def confirm_published_asset(tag: str, filename: str) -> dict | None:
    try:
        result = subprocess.run(
            ["gh", "release", "view", tag, "--json", "assets"],
            capture_output=True, text=True, check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    data = json.loads(result.stdout)
    for asset in data.get("assets", []):
        if asset.get("name") == filename:
            digest = asset.get("digest", "")
            sha256 = digest.split(":", 1)[1] if ":" in digest else ""
            return {"size": asset.get("size"), "sha256": sha256}
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=None)
    parser.add_argument("--manifest", default=None)
    parser.add_argument("--version", default=None)
    parser.add_argument("--portable-path", default=None)
    parser.add_argument("--tag", default=None)
    parser.add_argument("--verify-published", action="store_true")
    args = parser.parse_args()

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parents[1]
    manifest_path = Path(args.manifest).resolve() if args.manifest else root / "docs" / "release_manifest.json"
    version = args.version or package_version(root)
    tag = args.tag or f"v{version}"
    manifest = load_manifest(manifest_path)

    portable = portable_path_for(root, version, args.portable_path)
    if not portable.is_file():
        raise SystemExit(f"portable artifact not found: {portable}")
    portable_entry = {
        "name": "Windows portable preview",
        "filename": portable.name,
        "role": "verified_local_build",
        "published_as_release_asset": False,
        "path": str(portable.relative_to(root)).replace("\\", "/"),
        "size_bytes": portable.stat().st_size,
        "sha256": sha256_file(portable),
        "build_commit": manifest.get("current_code_commit"),
        "release_url": manifest.get("release_url", f"https://github.com/sa9841280-hub/INQORIS/releases/tag/{tag}"),
    }

    if args.verify_published:
        confirmed = confirm_published_asset(tag, portable.name)
        if confirmed and confirmed.get("sha256"):
            portable_entry["published_as_release_asset"] = True
            if confirmed.get("size") is not None:
                portable_entry["size_bytes"] = confirmed["size"]
            portable_entry["sha256"] = confirmed["sha256"]
        else:
            portable_entry["published_as_release_asset"] = False

    artifacts = manifest.setdefault("artifacts", {})
    artifacts.setdefault("published", [])
    artifacts["local"] = [portable_entry]

    manifest["current_candidate_version"] = version
    manifest.setdefault("published_release_version", version)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"updated {manifest_path}: {portable.name}, {portable_entry['size_bytes']} bytes, {portable_entry['sha256']}")
    print(f"published_as_release_asset: {portable_entry['published_as_release_asset']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
