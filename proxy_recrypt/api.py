"""Byte-oriented hybrid file sharing with PRE1 and AES-256-GCM."""
from __future__ import annotations

import secrets
from threading import RLock

from . import _native as native
from ._payload import ffi, lib

__all__ = ["PRE"]

# The PRE1 provider uses process-wide arithmetic parameters. Restore the
# correct context before decoding keys and keep native objects inside the lock.
_lock = RLock()


def _check(**values):
    for name, value in values.items():
        if not isinstance(value, bytes):
            raise TypeError(f"{name} must be bytes")


def _payload(secret, data, aad, *, seal):
    measure = lib.proxy_recrypt_sealed_size if seal else lib.proxy_recrypt_opened_size
    required = ffi.new("size_t *")
    if len(secret) != lib.PROXY_RECRYPT_KEY_BYTES or not measure(len(data), required):
        raise ValueError("Invalid file key or payload")
    size = required[0]
    out = ffi.new("unsigned char[]", max(1, size))
    operation = lib.proxy_recrypt_seal if seal else lib.proxy_recrypt_open
    if not operation(secret, data, len(data), aad, len(aad), out, size):
        raise ValueError("Encryption failed" if seal else "File authentication failed")
    return bytes(ffi.buffer(out, size))


class PRE:
    """Create a deployment or join an existing one using its public params."""

    def __init__(self, params: bytes | None = None):
        with _lock:
            if params is None:
                context = native.CurveParams()
                native.PRE1_generate_params(context)
                params = context.to_bytes()
            else:
                _check(params=params)
                native.CurveParams_from_bytes(params)
            self._params = params

    @property
    def params(self) -> bytes:
        """Serialized public parameters. Persist and distribute once per deployment."""
        return self._params

    def _context(self):
        return native.CurveParams_from_bytes(self.params)

    def keygen(self) -> tuple[bytes, bytes]:
        """Return (public key, secret key). Keep the second value private."""
        with _lock:
            public, secret = native.PK_PRE1(), native.SK_PRE1()
            native.PRE1_keygen(self._context(), public, secret)
            return public.to_bytes(), secret.to_bytes()

    def encrypt(self, public_key: bytes, data: bytes, *, aad: bytes = b"") -> tuple[bytes, bytes]:
        """Return a shareable capsule and a single authenticated payload."""
        _check(public_key=public_key, data=data, aad=aad)
        key = secrets.token_bytes(lib.PROXY_RECRYPT_KEY_BYTES)
        with _lock:
            params = self._context()
            public = native.PK_PRE1_from_bytes(public_key)
            capsule = native.PRE1_level2_encrypt(params, key, public).to_bytes()
        return capsule, _payload(key, data, aad, seal=True)

    def generate_rekey(self, owner_secret: bytes, recipient_public: bytes) -> bytes:
        """Generate reusable delegation material. Give it only to a trusted proxy."""
        _check(owner_secret=owner_secret, recipient_public=recipient_public)
        with _lock:
            params = self._context()
            public = native.PK_PRE1_from_bytes(recipient_public)
            secret = native.SK_PRE1_from_bytes(owner_secret)
            return native.PRE1_delegate(params, public, secret)

    def reencrypt(self, rekey: bytes, capsule: bytes) -> bytes:
        """Transform the original capsule without fetching the file payload."""
        _check(rekey=rekey, capsule=capsule)
        with _lock:
            params = self._context()
            original = native.Ciphertext_PRE1_from_bytes(capsule)
            return native.PRE1_reencrypt(params, original, rekey).to_bytes()

    def decrypt(self, secret_key: bytes, capsule: bytes, payload: bytes, *, aad: bytes = b"") -> bytes:
        """Open an original or transformed capsule and authenticate the file."""
        _check(secret_key=secret_key, capsule=capsule, payload=payload, aad=aad)
        with _lock:
            params = self._context()
            secret = native.SK_PRE1_from_bytes(secret_key)
            encrypted = native.Ciphertext_PRE1_from_bytes(capsule)
            recovered = native.PRE1_decrypt(params, encrypted, secret)
        # PRE1 serializes the secret as an integer, dropping leading zeroes.
        return _payload(recovered.rjust(lib.PROXY_RECRYPT_KEY_BYTES, b"\0"), payload, aad, seal=False)
