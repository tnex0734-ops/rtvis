"""Password hashing, session tokens, at-rest encryption and secret redaction."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import numpy as np
from cryptography.fernet import Fernet, InvalidToken

from .config import get_settings

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 64


class ConfigurationError(RuntimeError):
    pass


# ---------------------------------------------------------------- passwords

def validate_password_strength(password: str) -> None:
    if len(password) < 10:
        raise ValueError("Password must be at least 10 characters long.")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise ValueError("Password must contain both letters and numbers.")
    if len(password) > 256:
        raise ValueError("Password is too long.")


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=_SCRYPT_DKLEN
    )
    return "scrypt${}${}${}${}${}".format(
        _SCRYPT_N,
        _SCRYPT_R,
        _SCRYPT_P,
        base64.b64encode(salt).decode(),
        base64.b64encode(digest).decode(),
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, hash_b64 = encoded.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(hash_b64)
        digest = hashlib.scrypt(
            password.encode("utf-8"),
            salt=base64.b64decode(salt_b64),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False


# Constant-time dummy verification target for unknown usernames.
DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(16))


# ---------------------------------------------------------------- secrets

def _local_secret_file(name: str) -> Path:
    directory = get_settings().data_dir / ".secrets"
    directory.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass
    return directory / name


def _load_or_create_local_secret(name: str, factory) -> str:
    settings = get_settings()
    if settings.is_production and not (settings.allow_generated_keys and settings.uses_local_sqlite):
        raise ConfigurationError(
            f"{name.upper()} must be provided through the environment in production. "
            "(ALLOW_GENERATED_KEYS=true is only honoured for the bundled SQLite database inside DATA_DIR.)"
        )
    path = _local_secret_file(name)
    if path.exists():
        return path.read_text().strip()
    value = factory()
    path.write_text(value)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    if settings.is_production:
        import logging

        logging.getLogger("rtvis.security").warning(
            "Generated %s under %s because ALLOW_GENERATED_KEYS=true. Back it up together with the "
            "database; set it explicitly before moving to an external database.",
            name.upper(),
            path.parent,
        )
    return value


@lru_cache
def get_secret_key() -> str:
    configured = get_settings().secret_key
    if configured and configured != "replace-with-a-long-random-secret":
        if len(configured) < 32:
            raise ConfigurationError("SECRET_KEY must contain at least 32 characters.")
        return configured
    return _load_or_create_local_secret("secret_key", lambda: secrets.token_urlsafe(48))


@lru_cache
def get_fernet() -> Fernet:
    configured = get_settings().data_encryption_key
    key = configured or _load_or_create_local_secret(
        "data_encryption_key", lambda: Fernet.generate_key().decode()
    )
    try:
        return Fernet(key.encode() if isinstance(key, str) else key)
    except (ValueError, TypeError) as exc:
        raise ConfigurationError("DATA_ENCRYPTION_KEY must be a valid Fernet key.") from exc


def encrypt_bytes(data: bytes) -> bytes:
    return get_fernet().encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    try:
        return get_fernet().decrypt(token)
    except InvalidToken as exc:
        raise ConfigurationError("Encrypted data could not be decrypted with the configured key.") from exc


def encrypt_text(value: str) -> str:
    return encrypt_bytes(value.encode("utf-8")).decode("ascii")


def decrypt_text(value: str) -> str:
    return decrypt_bytes(value.encode("ascii")).decode("utf-8")


def encrypt_embedding(vector: np.ndarray) -> str:
    data = np.asarray(vector, dtype=np.float32).tobytes()
    return encrypt_bytes(data).decode("ascii")


def decrypt_embedding(ciphertext: str) -> np.ndarray:
    return np.frombuffer(decrypt_bytes(ciphertext.encode("ascii")), dtype=np.float32).copy()


# ---------------------------------------------------------------- tokens

def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hmac.new(get_secret_key().encode(), token.encode(), hashlib.sha256).hexdigest()


# ---------------------------------------------------------------- redaction

_SENSITIVE_QUERY_KEYS = {"password", "pass", "pwd", "token", "key", "secret", "auth", "signature"}
_CREDENTIAL_PATTERN = re.compile(r"(?P<scheme>[a-z][a-z0-9+.-]*://)(?P<user>[^:/@\s]+):(?P<pw>[^@/\s]+)@", re.I)


def mask_source_uri(uri: str | None) -> str | None:
    """Return a display-safe representation of a camera URI."""
    if not uri:
        return uri
    try:
        parts = urlsplit(uri)
    except ValueError:
        return "[unparseable source]"
    netloc = parts.netloc
    if "@" in netloc:
        userinfo, host = netloc.rsplit("@", 1)
        user = userinfo.split(":", 1)[0]
        netloc = f"{user}:***@{host}" if ":" in userinfo else f"{user}@{host}"
    query = parts.query
    if query:
        pairs = [
            (key, "***" if key.lower() in _SENSITIVE_QUERY_KEYS else value)
            for key, value in parse_qsl(query, keep_blank_values=True)
        ]
        query = urlencode(pairs, safe="*")
    return urlunsplit((parts.scheme, netloc, parts.path, query, ""))


def redact_text(text: str) -> str:
    """Remove credentials embedded in URLs from arbitrary log/error text."""
    return _CREDENTIAL_PATTERN.sub(lambda m: f"{m.group('scheme')}{m.group('user')}:***@", text)
