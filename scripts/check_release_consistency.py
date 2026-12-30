#!/usr/bin/env python3
"""Check that release evidence agrees across the manifest, site, docs, and disk."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
PORTABLE_NAME_RE = re.compile(r"^INQORIS-.+-x64-portable\.zip$")


def fail(message: str) -> int:
    print(f"FAIL: {message}")
    return 1


def package_version(root: Path) -> str:
    init_path = root / "src" / "chaosmind" / "__init__.py"
    if init_path.is_file():
        text = init_path.read_text(encoding="utf-8")
        match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
        if match:
            return match.group(1)
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        match = re.search(r'^version\s*=\s*"([^"]+)"', pyproject.read_text(encoding="utf-8"), re.M)
        if match:
            return match.group(1)
    raise RuntimeError("could not read package version")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read JSON from {path}: {exc}") from exc


def artifact_fields(artifact, where: str):
    for key in ("filename", "size_bytes", "sha256", "published_as_release_asset"):
        if key not in artifact:
            return f"{where} is missing {key!r}"
    if not isinstance(artifact["filename"], str) or not artifact["filename"]:
        return f"{where} has an invalid filename"
    if not isinstance(artifact["size_bytes"], int) or artifact["size_bytes"] <= 0:
        return f"{where} has an invalid size_bytes"
    if not SHA256_RE.fullmatch(artifact["sha256"]):
        return f"{where} has an invalid sha256"
    if not isinstance(artifact["published_as_release_asset"], bool):
        return f"{where} has an invalid published_as_release_asset flag"
    return None


def candidate_commits_in_text(text: str):
    patterns = [
        re.compile(r"(?<!cloned )(?<!historical )(?<!candidate )Commit:\s*`?([0-9a-f]{7,40})`?", re.I),
        re.compile(r"(?<!historical )(?<!from )Candidate commit:\s*`?([0-9a-f]{7,40})`?", re.I),
        re.compile(r"verified (?:local )?build for candidate commit\s+`?([0-9a-f]{7,40})`?", re.I),
        re.compile(r"portable build from candidate commit\s+`?([0-9a-f]{7,40})`?", re.I),
        re.compile(r"(?<!after )Current code HEAD:\s*`?([0-9a-f]{7,40})`?", re.I),
    ]
    results = []
    for pattern in patterns:
        for match in pattern.finditer(text):
            results.append((match.group(1), match.start()))
    return results


def test_totals_in_text(text: str):
    results = []
    for match in re.finditer(r"(\d+)\s+tests", text):
        results.append(int(match.group(1)))
    return results


def has_pass_language(text: str) -> bool:
    return bool(re.search(r"\b(OK|passed|success(?:ful)?)\b", text, re.I))


def check(root: Path, manifest_path: Path, site_path: Path, docs_dir: Path, published_dir: Path | None, allow_missing_local: bool = False) -> int:
    try:
        manifest = load_json(manifest_path)
    except ValueError as exc:
        return fail(str(exc))

    try:
        version = package_version(root)
    except RuntimeError as exc:
        return fail(str(exc))

    required_top = {
        "schema_version", "authority", "current_candidate_version",
        "published_release_version", "current_code_commit", "release_url",
        "artifacts", "test_evidence", "ci_workflows", "release_gate_status",
        "documentation_commits_after_code_head",
    }
    missing = required_top - set(manifest)
    if missing:
        return fail(f"manifest is missing required fields: {', '.join(sorted(missing))}")

    if not isinstance(manifest.get("authority"), dict) or not manifest["authority"]:
        return fail("manifest authority must be a non-empty object")
    if not isinstance(manifest.get("artifacts"), dict) or not manifest["artifacts"]:
        return fail("manifest artifacts must be a non-empty object")
    if not isinstance(manifest.get("test_evidence"), dict) or not manifest["test_evidence"]:
        return fail("manifest test_evidence must be a non-empty object")
    if not isinstance(manifest.get("ci_workflows"), list) or not manifest["ci_workflows"]:
        return fail("manifest ci_workflows must be a non-empty list")
    for index, workflow in enumerate(manifest["ci_workflows"]):
        if not isinstance(workflow, dict) or not workflow.get("name") or not workflow.get("path"):
            return fail(f"manifest ci_workflows[{index}] is invalid")
    if not isinstance(manifest.get("release_gate_status"), dict) or not manifest["release_gate_status"]:
        return fail("manifest release_gate_status must be a non-empty object")
    gate = manifest["release_gate_status"]
    if not gate.get("status"):
        return fail("manifest release_gate_status.status is required")
    if not gate.get("expiry_condition"):
        return fail("manifest release_gate_status.expiry_condition is required")
    if not gate.get("chappt_condition"):
        return fail("manifest release_gate_status.chappt_condition is required")
    doc_commits = manifest.get("documentation_commits_after_code_head")
    if doc_commits is None or not isinstance(doc_commits, list):
        return fail("manifest documentation_commits_after_code_head must be a list")
    for commit in doc_commits:
        if not COMMIT_RE.fullmatch(str(commit)):
            return fail("manifest documentation_commits_after_code_head contains an invalid commit SHA")

    if manifest["current_candidate_version"] != version:
        return fail(
            f"manifest current_candidate_version {manifest['current_candidate_version']} "
            f"!= package version {version}"
        )

    if not COMMIT_RE.fullmatch(str(manifest["current_code_commit"])):
        return fail("manifest current_code_commit is not a commit SHA")

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, dict):
        return fail("manifest artifacts must be an object")
    published = artifacts.get("published")
    local = artifacts.get("local")
    if not isinstance(published, list) or not isinstance(local, list):
        return fail("manifest artifacts.published and artifacts.local must be lists")

    seen_filenames = set()
    for group_name, group in (("published", published), ("local", local)):
        for index, artifact in enumerate(group):
            where = f"artifacts.{group_name}[{index}]"
            if not isinstance(artifact, dict):
                return fail(f"{where} must be an object")
            error = artifact_fields(artifact, where)
            if error:
                return fail(error)
            if artifact["filename"] in seen_filenames:
                return fail(f"duplicate artifact filename {artifact['filename']}")
            seen_filenames.add(artifact["filename"])
            if group_name == "published" and not artifact["published_as_release_asset"]:
                return fail(f"{where} is in published but is not marked as a release asset")
            if group_name == "local" and artifact["published_as_release_asset"]:
                return fail(f"{where} is a local artifact presented as a published asset")
            if PORTABLE_NAME_RE.fullmatch(artifact["filename"]) and artifact["published_as_release_asset"]:
                return fail(f"{where} marks the portable zip as a published release asset")
            if group_name == "local":
                path_value = artifact.get("path")
                if not isinstance(path_value, str) or not path_value:
                    return fail(f"{where} is missing a local path")
                artifact_path = root / path_value
                if not artifact_path.is_file():
                    if allow_missing_local:
                        print(f"WARNING: local artifact not present, on-disk check skipped: {path_value}")
                        continue
                    return fail(f"local artifact path does not exist: {path_value}")
                actual_sha = sha256_file(artifact_path)
                actual_size = artifact_path.stat().st_size
                if actual_sha != artifact["sha256"]:
                    return fail(
                        f"on-disk SHA-256 {actual_sha} != manifest {artifact['sha256']} for {path_value}"
                    )
                if actual_size != artifact["size_bytes"]:
                    return fail(
                        f"on-disk size {actual_size} != manifest {artifact['size_bytes']} for {path_value}"
                    )

    installer_entries = [
        a for a in local
        if isinstance(a, dict) and (
            "setup" in str(a.get("filename", "")).lower()
            or "installer" in str(a.get("filename", "")).lower()
        )
    ]
    review_package_path = docs_dir / "REVIEW_PACKAGE_0.1.0.md"
    if installer_entries and review_package_path.is_file():
        review_text = review_package_path.read_text(encoding="utf-8")
        for line in review_text.splitlines():
            stripped = line.strip()
            if not stripped.startswith("|"):
                continue
            cells = [cell.strip().lower() for cell in stripped.strip("|").split("|")]
            if not cells or "installer" not in cells[0]:
                continue
            if any("blocked" in cell for cell in cells):
                return fail(
                    "REVIEW_PACKAGE_0.1.0.md states the installer is BLOCKED "
                    "while the manifest lists a local installer artifact"
                )

    portable_candidates = [a for a in local if PORTABLE_NAME_RE.fullmatch(a["filename"])]
    if len(portable_candidates) != 1:
        return fail("manifest must contain exactly one portable zip in artifacts.local")
    portable = portable_candidates[0]
    filename = portable["filename"]
    sha256 = portable["sha256"]
    size = portable["size_bytes"]
    release_url = portable.get("release_url", manifest["release_url"])

    expected_filename = f"INQORIS-{version}-x64-portable.zip"
    if filename != expected_filename:
        return fail(f"manifest filename {filename} != {expected_filename}")

    search_dirs = [root / "published"]
    if published_dir is not None:
        search_dirs.append(published_dir)
    for artifact in published:
        for search_dir in search_dirs:
            candidate = search_dir / artifact["filename"]
            if candidate.is_file():
                actual_sha = sha256_file(candidate)
                actual_size = candidate.stat().st_size
                if actual_sha != artifact["sha256"]:
                    return fail(
                        f"published asset SHA-256 {actual_sha} != manifest "
                        f"{artifact['sha256']} for {artifact['filename']}"
                    )
                if actual_size != artifact["size_bytes"]:
                    return fail(
       
                        f"published asset size {actual_size} != manifest "
                        f"{artifact['size_bytes']} for {artifact['filename']}"
                    )

    if not site_path.is_file():
        return fail(f"site file does not exist: {site_path}")
    site_text = site_path.read_text(encoding="utf-8")
    if version not in site_text:
        return fail("site does not mention the version")
    if filename not in site_text:
        return fail("site does not mention the portable filename")
    if sha256 not in site_text:
        return fail("site does not mention the portable SHA-256")
    if str(size) not in site_text:
        return fail("site does not mention the portable size")
    if release_url not in site_text:
        return fail("site does not mention the release URL")
    for commit, _ in candidate_commits_in_text(site_text):
        if commit != manifest["current_code_commit"]:
            return fail(
                f"site references stale candidate commit {commit} "
                f"instead of {manifest['current_code_commit']}"
            )

    test_evidence = manifest.get("test_evidence")
    if not isinstance(test_evidence, dict):
        return fail("manifest test_evidence must be an object")
    for key in ("tests_run", "errors", "failures", "skipped", "status"):
        if key not in test_evidence:
            return fail(f"manifest test_evidence is missing {key!r}")
    if not isinstance(test_evidence["tests_run"], int):
        return fail("manifest test_evidence.tests_run must be an integer")
    if test_evidence["status"] not in {"passed", "reported", "skipped", "failed"}:
        return fail("manifest test_evidence.status is invalid")

    if docs_dir.is_dir():
        for doc_path in sorted(docs_dir.glob("*.md")):
            text = doc_path.read_text(encoding="utf-8")
            lines = text.splitlines()
            for commit, pos in candidate_commits_in_text(text):
                line_no = text[:pos].count(chr(10))
                line = lines[line_no] if line_no < len(lines) else ""
                lowered = line.lower()
                historical_context = any(word in lowered for word in (
                    "historical", "round ", "cloned", "peeled", "tag object",
                    "merge commit", "before this round", "at that time", "starting commit", "first commit", "code commit", "last commit",
                ))
                if historical_context:
                    continue
                if commit != manifest["current_code_commit"]:
                    return fail(
                        f"{doc_path.name} references stale candidate commit {commit} "
                        f"instead of {manifest['current_code_commit']}"
                    )
            if manifest["current_code_commit"] not in text and "INQORIS-0.1.0rc9-x64-portable.zip" not in text:
                continue
            for line in text.splitlines():
                if not re.search(r"\d+\s+tests", line):
                    continue
                if re.search(r"round\s+\d", line, re.I):
                    continue
                if not has_pass_language(line):
                    continue
                if not re.search(r"full suite|test suite", line, re.I):
                    continue
                for count in test_totals_in_text(line):
                    if count != test_evidence["tests_run"]:
                        return fail(
                            f"{doc_path.name} reports {count} tests, "
                            f"but manifest records {test_evidence['tests_run']}"
                        )
                if test_evidence["status"] != "passed" and re.search(r"\b(OK|passed)\b", line, re.I):
                    return fail(
                        f"{doc_path.name} describes tests as passed, "
                        f"but manifest test evidence status is {test_evidence['status']}"
                    )

    print(
        f"OK: release evidence is consistent "
        f"({filename}, {size} bytes, {sha256})"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=None, help="repository root")
    parser.add_argument("--manifest", default=None, help="path to release_manifest.json")
    parser.add_argument("--site", default=None, help="path to download.html")
    parser.add_argument("--docs-dir", default=None, help="directory containing release docs")
    parser.add_argument("--published-assets-dir", default=None, help="directory containing published release assets")
    parser.add_argument("--allow-missing-local-artifacts", action="store_true", help="skip missing local artifacts")
    args = parser.parse_args()

    if args.root is None:
        root = Path(__file__).resolve().parents[1]
    else:
        root = Path(args.root).resolve()
    manifest_path = Path(args.manifest).resolve() if args.manifest else root / "docs" / "release_manifest.json"
    site_path = Path(args.site).resolve() if args.site else root / "site" / "download.html"
    docs_dir = Path(args.docs_dir).resolve() if args.docs_dir else root / "docs"
    published_dir = Path(args.published_assets_dir).resolve() if args.published_assets_dir else None
    return check(root, manifest_path, site_path, docs_dir, published_dir, args.allow_missing_local_artifacts)


if __name__ == "__main__":
    raise SystemExit(main())
