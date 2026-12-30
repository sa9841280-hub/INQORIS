#!/usr/bin/env python3
"""Check that release evidence agrees across the manifest, site, docs, and disk."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
PORTABLE_NAME_RE = re.compile(r"^INQORIS-.+-x64-portable\.zip$")
VERSION_RE = re.compile(r"(?<![\d.])(\d+\.\d+\.\d+(?:(?:rc|a|b)\d+)?)(?![\da-z]|\.\d)", re.I)
RELEASE_DOWNLOAD_RE = re.compile(
    r"^https://github\.com/([^/]+/[^/]+)/releases/download/([^/]+)/([^/?#]+)$"
)
INSTALLER_MENTION_RE = re.compile(r"\b(?:installer|inqoris-setup|setup\.exe)\b", re.I)
INSTALLER_CLAIM_PATTERNS = (
    re.compile(r"\b(?:is|are|was|were|has\s+been|now)\s+published\b", re.I),
    re.compile(r"\binstaller\s+published\b", re.I),
    re.compile(r"\bpublished\s+(?:on\s+github|as\s+(?:a|an)\s+(?:release|asset)|for\s+download)\b", re.I),
    re.compile(r"\bavailable\s+for\s+download\b", re.I),
    re.compile(r"\bready\s+(?:to|for)\s+download\b", re.I),
    re.compile(r"\bdownload\s+(?:the|our)\s+(?:windows\s+)?installer\b", re.I),
    re.compile(r"\bcan\s+be\s+downloaded\b", re.I),
    re.compile(r"\bclick\s+(?:here\s+)?to\s+download\b", re.I),
)
NEGATION_BEFORE_RE = re.compile(
    r"(?:\b(?:not|never|no|without|neither|nor)\b|\bisn't\b|\baren't\b|\bwasn't\b)"
    r"(?:\s+(?:yet|currently|publicly|even|still|to\s+be|be))?\s*$",
    re.I,
)
BLOCK_TAGS = {
    "p", "li", "h1", "h2", "h3", "h4", "h5", "h6",
    "div", "section", "article", "header", "footer", "nav",
    "figcaption", "td", "th", "dt", "dd", "pre", "blockquote", "br",
}


class _SiteHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: list[tuple[str, str]] = []
        self.asset_refs: list[str] = []
        self.blocks: list[str] = []
        self._buf: list[str] = []
        self._in_anchor = False
        self._anchor_href = ""
        self._anchor_text: list[str] = []
        self._in_skip = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        t = tag.lower()
        if t in {"script", "style"}:
            self._in_skip = True
        if t == "a":
            href = attr_map.get("href", "")
            self._in_anchor = True
            self._anchor_href = href
            self._anchor_text = []
        elif t in {"img", "script"} and "src" in attr_map:
            self.asset_refs.append(attr_map["src"])
        elif t == "link" and "href" in attr_map:
            self.asset_refs.append(attr_map["href"])
        if t in BLOCK_TAGS:
            self._flush_block()

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style"}:
            self._in_skip = False
        if t == "a" and self._in_anchor:
            self.anchors.append((self._anchor_href, " ".join(self._anchor_text).strip()))
            self._in_anchor = False
            self._anchor_href = ""
            self._anchor_text = []
        if t in BLOCK_TAGS:
            self._flush_block()

    def handle_data(self, data: str) -> None:
        if self._in_skip:
            return
        if self._in_anchor:
            self._anchor_text.append(data)
        self._buf.append(data)

    def _flush_block(self) -> None:
        text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
        self._buf = []
        if text:
            self.blocks.append(text)

    def close(self) -> None:
        super().close()
        self._flush_block()


def _site_html_files(root: Path, site_path: Path) -> list[Path]:
    site_dir = site_path.parent
    files: list[Path] = []
    seen: set[Path] = set()
    if site_path.is_file():
        rp = site_path.resolve()
        files.append(site_path)
        seen.add(rp)
    if site_dir.resolve() == (root / "site").resolve() and site_dir.is_dir():
        for html_file in sorted(site_dir.glob("*.html")):
            rp = html_file.resolve()
            if rp not in seen:
                files.append(html_file)
                seen.add(rp)
    return files


def _release_repo_and_tag(release_url: str) -> tuple[str | None, str | None]:
    match = re.match(r"^https://github\.com/([^/]+/[^/]+)/releases/tag/([^/?#]+)$", release_url)
    if not match:
        return None, None
    return match.group(1), match.group(2)


def _check_site_versions(page: Path, text: str, candidate: str, published_ver: str) -> str | None:
    cleaned = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    allowed = {candidate.lower(), published_ver.lower()}
    base_candidate = re.sub(r"(?:rc|a|b)\d+$", "", candidate, flags=re.I).lower()
    parser = _SiteHTMLParser()
    parser.feed(cleaned)
    parser.close()

    # Check visible blocks with sentence-level awareness for planned base version.
    for block in parser.blocks:
        for sentence in re.split(r"(?<=[.!?])\s+", block):
            lowered = sentence.lower()
            is_planned_not_released = (
                "planned" in lowered
                and "not released" in lowered
                and not re.search(r"\b(?:is|was|now)\s+released\b", lowered)
            )
            for match in VERSION_RE.finditer(sentence):
                ver = match.group(1)
                ver_l = ver.lower()
                if ver_l in allowed:
                    continue
                if ver_l == base_candidate and ver_l != candidate.lower() and is_planned_not_released:
                    continue
                return (
                    f"site page {page.name} names version {ver}, which is neither "
                    f"candidate {candidate} nor published {published_ver}"
                )

    # Also check raw HTML attributes (href/src/title/meta) for disallowed versions.
    for attr_match in re.finditer(r'(?:href|src)\s*=\s*"([^"]+)"', cleaned, re.I):
        val = attr_match.group(1)
        for match in VERSION_RE.finditer(val):
            ver = match.group(1)
            if ver.lower() not in allowed:
                return (
                    f"site page {page.name} link/asset {val} names version {ver}, "
                    f"which is neither candidate {candidate} nor published {published_ver}"
                )
    return None


def _check_site_links(page: Path, parser: _SiteHTMLParser, manifest: dict) -> str | None:
    published_assets = {
        a["filename"]: a for a in manifest["artifacts"]["published"]
    }
    expected_repo, expected_tag = _release_repo_and_tag(manifest["release_url"])

    for href, anchor_text in parser.anchors:
        raw = href.strip()
        if not raw or raw.startswith(("#", "mailto:")):
            continue
        if raw.startswith(("http://", "https://")):
            dl_match = RELEASE_DOWNLOAD_RE.match(raw.split("#", 1)[0].split("?", 1)[0])
            if dl_match:
                repo, tag, filename = dl_match.groups()
                if expected_repo and repo != expected_repo:
                    return (
                        f"site page {page.name} download link {raw} points to unexpected "
                        f"repository {repo} (expected {expected_repo})"
                    )
                if expected_tag and tag != expected_tag:
                    return (
                        f"site page {page.name} download link {raw} points to tag {tag} "
                        f"(expected {expected_tag})"
                    )
                if filename not in published_assets:
                    return (
                        f"site page {page.name} download link {raw} points to asset "
                        f"{filename}, which is not a published release asset"
                    )
            elif INSTALLER_MENTION_RE.search(anchor_text) or re.search(r"INQORIS-Setup.*\.exe", raw, re.I):
                if raw.lower().split("?", 1)[0].endswith(".exe"):
                    return (
                        f"site page {page.name} offers installer download link {raw}"
                    )
            continue
        rel = unquote(urlsplit(raw).path)
        if not rel:
            continue
        target = (page.parent / rel).resolve()
        if not target.exists():
            return f"site page {page.name} has broken local link {raw}"

    for ref in parser.asset_refs:
        raw = ref.strip()
        if not raw or raw.startswith(("http://", "https://", "data:", "#")):
            continue
        rel = unquote(urlsplit(raw).path)
        if not rel:
            continue
        target = (page.parent / rel).resolve()
        if not target.exists():
            return f"site page {page.name} references missing local asset {raw}"
    return None


def _check_site_installer_claims(page: Path, parser: _SiteHTMLParser) -> str | None:
    for href, anchor_text in parser.anchors:
        raw = href.strip().lower().split("?", 1)[0].split("#", 1)[0]
        if (INSTALLER_MENTION_RE.search(anchor_text) or "inqoris-setup" in raw) and (
            raw.endswith(".exe") or "/releases/download/" in raw
        ):
            return (
                f"site page {page.name} links the installer as a download ({href})"
            )

    for block in parser.blocks:
        for sentence in re.split(r"(?<=[.!?])\s+", block):
            if not INSTALLER_MENTION_RE.search(sentence):
                continue
            for pattern in INSTALLER_CLAIM_PATTERNS:
                for match in pattern.finditer(sentence):
                    prefix = sentence[:match.start()]
                    # Check negation immediately before the matched claim.
                    if NEGATION_BEFORE_RE.search(prefix):
                        continue
                    # For "is published" style, also check if negated right inside? No, those match without "not".
                    return (
                        f"site page {page.name} claims the installer is published or "
                        f"available for download: {sentence!r}"
                    )
    return None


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

    for page in _site_html_files(root, site_path):
        page_text = page.read_text(encoding="utf-8")
        error = _check_site_versions(
            page,
            page_text,
            str(manifest["current_candidate_version"]),
            str(manifest["published_release_version"]),
        )
        if error:
            return fail(error)
        parser = _SiteHTMLParser()
        parser.feed(re.sub(r"<!--.*?-->", " ", page_text, flags=re.S))
        parser.close()
        error = _check_site_links(page, parser, manifest)
        if error:
            return fail(error)
        error = _check_site_installer_claims(page, parser)
        if error:
            return fail(error)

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
