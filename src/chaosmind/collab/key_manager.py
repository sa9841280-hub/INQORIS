"""Provider-independent key-management interface for encrypted secret storage."""

from __future__ import annotations

import base64
import os
from abc import ABC, abstractmethod
from typing import List, Optional


class KeyManagerInterface(ABC):
    @abstractmethod
    def current_key_id(self) -> str:
        ...

    @abstractmethod
    def get_key_bytes(self, key_id: str) -> bytes:
        ...

    @abstractmethod
    def list_key_ids(self) -> List[str]:
        ...

    @abstractmethod
    def rotate_key(self, new_key_bytes: bytes, new_key_id: Optional[str] = None) -> str:
        ...

    @abstractmethod
    def revoke_key(self, key_id: str) -> None:
        ...


class EnvKeyManager(KeyManagerInterface):
    @staticmethod
    def _derive_key(material: bytes) -> bytes:
        import hashlib
        return base64.urlsafe_b64encode(hashlib.sha256(material).digest())

    @property
    def _env_prefix(self) -> str:
        return "INQORIS_SECRET_KEY_V"

    def _env_key(self, version: int) -> Optional[str]:
        return os.environ.get(f"{self._env_prefix}{version}")

    def current_key_id(self) -> str:
        known = self.list_key_ids()
        if not known:
            master = os.environ.get("INQORIS_SECRET_MASTER_KEY")
            if master:
                return "default"
            raise KeyError("No secret-management key configured.")
        return known[-1]

    def get_key_bytes(self, key_id: str) -> bytes:
        if key_id == "default":
            master = os.environ.get("INQORIS_SECRET_MASTER_KEY")
            if master:
                return self._derive_key(master.encode("utf-8"))
            raise KeyError("No master key available.")
        try:
            ver = int(key_id.lstrip("v"))
        except ValueError:
            raise KeyError(f"Unknown key id: {key_id}")
        env_key = self._env_key(ver)
        if env_key is None:
            raise KeyError(f"Key version {ver} not configured.")
        return env_key.encode("utf-8")

    def list_key_ids(self) -> List[str]:
        ids: List[str] = []
        ver = 1
        while True:
            if self._env_key(ver) is not None:
                ids.append(f"v{ver}")
                ver += 1
            else:
                break
        if not ids:
            if os.environ.get("INQORIS_SECRET_MASTER_KEY"):
                ids.append("default")
        return ids

    def rotate_key(self, new_key_bytes: bytes, new_key_id: Optional[str] = None) -> str:
        if new_key_id is None:
            next_ver = len(self.list_key_ids()) + 1
            new_key_id = f"v{next_ver}"
        env_name = f"INQORIS_SECRET_KEY_{new_key_id.lstrip('v')}"
        os.environ[env_name] = base64.urlsafe_b64encode(new_key_bytes).decode("utf-8")
        return new_key_id

    def revoke_key(self, key_id: str) -> None:
        env_name = f"INQORIS_SECRET_KEY_{key_id.lstrip('v')}"
        if env_name in os.environ:
            del os.environ[env_name]


def _fernet_encrypt(key_bytes: bytes, plaintext: str) -> str:
    from cryptography.fernet import Fernet
    f = Fernet(key_bytes)
    return f.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def _fernet_decrypt(key_bytes: bytes, token: str) -> str:
    from cryptography.fernet import Fernet
    f = Fernet(key_bytes)
    return f.decrypt(token.encode("utf-8")).decode("utf-8")


def encrypt_with_manager(key_manager: KeyManagerInterface, plaintext: str) -> str:
    key_id = key_manager.current_key_id()
    key_bytes = key_manager.get_key_bytes(key_id)
    ciphertext = _fernet_encrypt(key_bytes, plaintext)
    return f"{key_id}:{ciphertext}"


def decrypt_with_manager(key_manager: KeyManagerInterface, token: str) -> str:
    if ":" in token:
        stored_id, ciphertext = token.split(":", 1)
        try:
            key_manager.get_key_bytes(stored_id)
        except KeyError:
            stored_id = None
        if stored_id:
            try:
                return _fernet_decrypt(key_manager.get_key_bytes(stored_id), ciphertext)
            except Exception:
                for kid in key_manager.list_key_ids():
                    try:
                        return _fernet_decrypt(key_manager.get_key_bytes(kid), ciphertext)
                    except Exception:
                        continue
        for kid in key_manager.list_key_ids():
            try:
                return _fernet_decrypt(key_manager.get_key_bytes(kid), token)
            except Exception:
                continue
    for kid in key_manager.list_key_ids():
        try:
            return _fernet_decrypt(key_manager.get_key_bytes(kid), token)
        except Exception:
            continue
    raise ValueError("Unable to decrypt secret with any known key.")
