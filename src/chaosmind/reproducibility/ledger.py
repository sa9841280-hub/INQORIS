"""Append-only evidence ledger.

A ledger record is a canonical JSON document. Publication is atomic and
no-overwrite: a second record with the same run ID cannot replace the first.

The implementation uses a temporary file, ``fsync``, and ``os.link``.  The
temporary file and the final file are in the same directory, so ``os.link``
does not cross filesystems.  ``os.link`` fails when the destination already
exists, which gives the no-overwrite guarantee.

This module detects accidental corruption with SHA-256.  It is not a
tamper-proof or cryptographic authenticity mechanism.

Filename handling is deliberately restrictive: only a single simple filename
may be supplied.  Absolute paths, drive-qualified paths, parent references,
path separators, and multi-part paths are rejected before publication.  The
resolved destination is checked against the resolved ledger directory.

Temporary files are created in the ledger directory and are removed by the
operation that created them.  Publication failures leave an existing ledger
record untouched.  Directory ``fsync`` is attempted, but its success depends
on platform and filesystem support.

Symlink and filesystem race protection is best-effort.  ``os.link`` provides
the no-overwrite guarantee for the final publication, but the platform cannot
guarantee protection against every concurrent filesystem manipulation.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

LEDGER_SUFFIX = ".ledger.json"
_HASH_FIELD = "record_sha256"
_RESERVED_FIELDS = {_HASH_FIELD, "ledger_path", "ledger"}


class LedgerError(ValueError):
    pass


def _validate_simple_filename(name: Any) -> str:
    if isinstance(name, Path):
        name = str(name)
    if not isinstance(name, str) or not name:
        raise LedgerError("filename must be a non-empty string")
    if "\x00" in name or "/" in name or "\\" in name:
        raise LedgerError("filename must not contain path separators or NUL bytes")
    candidate = Path(name)
    if candidate.is_absolute() or bool(candidate.drive) or bool(candidate.root):
        raise LedgerError("filename must not be absolute or drive-qualified")
    if len(candidate.parts) != 1 or name in (".", ".."):
        raise LedgerError("filename must be a single simple filename")
    return name


def _ensure_within_directory(directory: Union[str, Path], destination: Path) -> None:
    try:
        resolved_directory = Path(directory).resolve()
        resolved_destination = destination.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise LedgerError("could not resolve ledger path: " + str(exc)) from exc
    try:
        resolved_destination.relative_to(resolved_directory)
    except ValueError as exc:
        raise LedgerError("ledger destination escapes the ledger directory") from exc


def canonical_json(value: Any) -> str:
    try:
        return json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise LedgerError("value is not JSON serializable: " + str(exc)) from exc


def record_body(record: Any) -> Dict[str, Any]:
    if not isinstance(record, dict):
        raise LedgerError("ledger record must be a dict")
    return {key: value for key, value in record.items()
            if key not in _RESERVED_FIELDS}


def record_sha256(record: Any) -> str:
    body = record_body(record) if isinstance(record, dict) else record
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


def compute_record_sha256(record: Any) -> str:
    return record_sha256(record)


def sha256_record(record: Any) -> str:
    return record_sha256(record)


def verify_record(record: Any) -> List[str]:
    errors: List[str] = []
    if not isinstance(record, dict):
        return ["ledger record must be a dict"]
    if _HASH_FIELD not in record:
        errors.append("missing record_sha256")
        return errors
    stored = record.get(_HASH_FIELD)
    if not isinstance(stored, str) or len(stored) != 64:
        errors.append("record_sha256 must be 64 lowercase hex characters")
        return errors
    try:
        expected = record_sha256(record)
    except LedgerError as exc:
        errors.append(str(exc))
        return errors
    if stored != expected:
        errors.append("record_sha256 does not match record body")
    if "run_id" not in record_body(record):
        errors.append("ledger record must contain run_id")
    return errors


def verify_ledger_record(record: Any) -> List[str]:
    return verify_record(record)


def ledger_path_for(directory: Union[str, Path], run_id: Any) -> Path:
    if isinstance(run_id, Path):
        run_id = str(run_id)
    if not isinstance(run_id, str) or not run_id:
        raise LedgerError("run_id must be a non-empty string")
    if "\x00" in run_id or "/" in run_id or "\\" in run_id:
        raise LedgerError("run_id must not contain path separators or NUL bytes")
    candidate = Path(run_id)
    if candidate.is_absolute() or bool(candidate.drive) or bool(candidate.root):
        raise LedgerError("run_id must not be absolute or drive-qualified")
    if len(candidate.parts) != 1 or run_id in (".", ".."):
        raise LedgerError("run_id must be a simple filename component")
    return Path(directory) / (run_id + LEDGER_SUFFIX)


def _atomic_publish_bytes(data: bytes, destination: Path) -> None:
    parent = destination.parent
    parent.mkdir(parents=True, exist_ok=True)
    _ensure_within_directory(parent, destination)

    fd, tmp_name = tempfile.mkstemp(
        prefix="." + destination.name + ".",
        suffix=".tmp",
        dir=str(parent),
    )
    tmp_path = Path(tmp_name)
    fd_owned = True
    try:
        with os.fdopen(fd, "wb") as stream:
            fd_owned = False
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(tmp_path, destination)
        except FileExistsError as exc:
            raise FileExistsError("ledger already exists: " + str(destination)) from exc
        except OSError as exc:
            raise LedgerError("could not publish ledger: " + str(exc)) from exc
        # Best-effort durability for the directory entry.
        try:
            directory_fd = os.open(str(parent), os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:
            pass
    except BaseException:
        try:
            tmp_path.unlink()
        except FileNotFoundError:
            pass
        raise
    finally:
        if fd_owned:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            tmp_path.unlink()
        except FileNotFoundError:
            pass


def publish_ledger(result: Any, directory: Union[str, Path],
                   filename: Optional[str] = None) -> str:
    if not isinstance(result, dict):
        raise LedgerError("ledger result must be a dict")
    run_id = result.get("run_id")
    if not run_id:
        raise LedgerError("ledger result must contain run_id")

    if filename is None:
        destination = ledger_path_for(directory, run_id)
    else:
        safe_filename = _validate_simple_filename(filename)
        destination = Path(directory) / safe_filename
        _ensure_within_directory(directory, destination)

    body = record_body(result)
    body[_HASH_FIELD] = record_sha256(result)
    payload = (canonical_json(body) + "\n").encode("utf-8")
    try:
        _atomic_publish_bytes(payload, destination)
    except FileExistsError as exc:
        raise FileExistsError(str(exc)) from exc
    return str(destination)


def write_ledger(result: Any, directory: Union[str, Path],
                 filename: Optional[str] = None) -> str:
    return publish_ledger(result, directory, filename=filename)


def append_ledger(result: Any, directory: Union[str, Path],
                  filename: Optional[str] = None) -> str:
    return publish_ledger(result, directory, filename=filename)


def publish(result: Any, directory: Union[str, Path],
            filename: Optional[str] = None) -> str:
    return publish_ledger(result, directory, filename=filename)


def verify_ledger(path: Union[str, Path]) -> bool:
    ledger_path = Path(path)
    try:
        text = ledger_path.read_text(encoding="utf-8")
        record = json.loads(text)
    except (OSError, json.JSONDecodeError, UnicodeError) as exc:
        raise LedgerError("could not read ledger: " + str(exc)) from exc
    errors = verify_record(record)
    if errors:
        raise LedgerError("; ".join(errors))
    return True


def verify(path: Union[str, Path]) -> bool:
    return verify_ledger(path)


def load_ledger(path: Union[str, Path]) -> Dict[str, Any]:
    ledger_path = Path(path)
    text = ledger_path.read_text(encoding="utf-8")
    record = json.loads(text)
    errors = verify_record(record)
    if errors:
        raise LedgerError("; ".join(errors))
    return record


def read_ledger(path: Union[str, Path]) -> Dict[str, Any]:
    return load_ledger(path)


class EvidenceLedger:
    def __init__(self, directory: Union[str, Path]):
        self.directory = Path(directory)

    def publish(self, result: Any, filename: Optional[str] = None) -> str:
        return publish_ledger(result, self.directory, filename=filename)

    def write(self, result: Any, filename: Optional[str] = None) -> str:
        return self.publish(result, filename=filename)

    def append(self, result: Any, filename: Optional[str] = None) -> str:
        return self.publish(result, filename=filename)

    def verify(self, path: Union[str, Path]) -> bool:
        return verify_ledger(path)

    def load(self, path: Union[str, Path]) -> Dict[str, Any]:
        return load_ledger(path)


Ledger = EvidenceLedger
EvidenceLedgerWriter = EvidenceLedger
append_only_ledger = publish_ledger
publish_ledger_record = publish_ledger
write_ledger_record = publish_ledger
verify_ledger_record = verify_ledger