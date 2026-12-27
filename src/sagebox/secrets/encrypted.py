"""The secret store of a SageBox server: the same interface as the keychain, with every value encrypted in the database.

A server in a container has no OS keychain. Each value is sealed with AES-256-GCM, bound to its name so that one cannot be moved
onto another. The encryption key is derived from a secret the person provides through a mounted file or an environment variable;
it is never written to the data directory.
"""

from __future__ import annotations

import hashlib
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from sagebox.db import Database
from sagebox.secrets.keychain import KeychainUnavailable

MIN_KEY_CHARS = 32
_SALT = "salt"
_CHECK = "check"
_RESERVED = (_SALT, _CHECK)
_CHECK_VALUE = "sagebox"


class WrongSecretKey(KeychainUnavailable):
    """The key does not open what is stored."""


class EncryptedSecretStore:
    def __init__(self, db: Database, key_material: str) -> None:
        if len(key_material) < MIN_KEY_CHARS:
            raise ValueError(
                f"The secret key must be at least {MIN_KEY_CHARS} characters. Make one with: openssl rand -base64 32"
            )
        self._db = db
        derived = hashlib.scrypt(key_material.encode(), salt=self._salt(), n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32)
        self._cipher = AESGCM(derived)
        self._check_key()

    def _salt(self) -> bytes:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO server_secrets (name, nonce, ciphertext) VALUES (?, ?, ?)",
                (_SALT, b"", secrets.token_bytes(16)),
            )
            row = conn.execute("SELECT ciphertext FROM server_secrets WHERE name = ?", (_SALT,)).fetchone()
        return bytes(row["ciphertext"])

    def _check_key(self) -> None:
        """A known value is stored with the first key, so that a wrong key is noticed at start and not at the first use."""
        if self._read(_CHECK) is None:
            self._write(_CHECK, _CHECK_VALUE)

    def _read(self, name: str) -> str | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT nonce, ciphertext FROM server_secrets WHERE name = ?", (name,)).fetchone()
        if row is None:
            return None
        try:
            return self._cipher.decrypt(bytes(row["nonce"]), bytes(row["ciphertext"]), name.encode()).decode()
        except InvalidTag:
            raise WrongSecretKey(
                "The secret key does not open the stored secrets. Start SageBox with the key it was set up with."
            ) from None

    def _write(self, name: str, value: str) -> None:
        nonce = secrets.token_bytes(12)
        sealed = self._cipher.encrypt(nonce, value.encode(), name.encode())
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO server_secrets (name, nonce, ciphertext) VALUES (?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET nonce = excluded.nonce, ciphertext = excluded.ciphertext",
                (name, nonce, sealed),
            )

    @staticmethod
    def _checked(name: str) -> str:
        if name in _RESERVED:
            raise ValueError(f"{name!r} is not a secret name.")
        return name

    def get(self, name: str) -> str | None:
        return self._read(self._checked(name))

    def set(self, name: str, value: str) -> None:
        self._write(self._checked(name), value)

    def delete(self, name: str) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM server_secrets WHERE name = ?", (self._checked(name),))
