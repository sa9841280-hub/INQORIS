"""Validation for sandbox execution commands and image references.

Rejects shell-like commands and unsafe tokens.
"""

from __future__ import annotations

import re

SHELL_META = set(";&|`$(){}<>\\\n\\\r")

_IMAGE_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def validate_command(command):
    errors = []
    if not isinstance(command, list) or not command:
        errors.append("command must be a non-empty list")
        return errors
    for i, tok in enumerate(command):
        if not isinstance(tok, str) or not tok.strip():
            errors.append(f"command token {i} must be a non-empty string")
            continue
        if any(c in SHELL_META for c in tok):
            errors.append(f"command token {i} contains shell metacharacters")
        if "../" in tok or "..\\" in tok:
            errors.append(f"command token {i} contains path traversal")
    lowered = [t.lower() for t in command if isinstance(t, str)]
    if any(t in ("sh", "bash", "cmd", "powershell", "pwsh", "zsh") for t in lowered):
        errors.append("shell executable not allowed")
    if "-c" in lowered:
        errors.append("-c flag not allowed")
    return errors


def validate_image_reference(image: str) -> list[str]:
    """Return validation errors for an image reference.

    Normal workload execution requires an immutable digest. A tag-only or
    digest-free reference is rejected.
    """
    errors = []
    if not isinstance(image, str) or not image.strip():
        errors.append("image must be a non-empty string")
        return errors
    if "@" not in image:
        errors.append("image must include an immutable digest")
        return errors
    name, digest = image.rsplit("@", 1)
    if not name.strip():
        errors.append("image name must not be empty")
    if not _IMAGE_DIGEST_RE.match(digest):
        errors.append("image digest must be sha256:<64 lowercase hex characters>")
    return errors