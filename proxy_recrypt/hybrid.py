"""Hybrid (KEM/DEM) proxy re-encryption for arbitrary-size data.

PRE1 can only encrypt 63 bytes at a time, so this module implements the
standard hybrid construction:

* **KEM**: a fresh 32-byte secret ``k`` is encrypted under the recipient's
  public key as a *second-level* (re-encryptable) PRE1 ciphertext -- the
  *capsule*.  Only the capsule is ever re-encrypted by the proxy.
* **DEM**: the data itself is encrypted with AES-256-GCM under
  ``SHA-256(b"proxy-recrypt-py/kem-v1" || k)`` -- the *payload*
  (``12-byte nonce || GCM ciphertext+tag``).  The payload is identical for
  every recipient and never needs to be transformed.

This mirrors the structure of the JavaScript ``proxy-recrypt`` package
(capsule + payload, proxy transforms only the capsule), but it is **NOT
wire-compatible** with it: the underlying pairing curve, serialization
format and KDF differ.

Authenticated additional data (``aad``) is supported: the same ``aad`` bytes
must be presented at decryption or the GCM tag check fails.
"""

from __future__ import annotations

import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from proxy_recrypt._native import (
    Ciphertext_PRE1_from_bytes,
    CurveParams,
    PK_PRE1,
    PRE1_decrypt,
    PRE1_level2_encrypt,
    PRE1_reencrypt,
    SK_PRE1,
)

__all__ = ["encrypt_data", "decrypt_data", "reencrypt_capsule"]

_KDF_PREFIX = b"proxy-recrypt-py/kem-v1"
_KEM_SECRET_SIZE = 32
_NONCE_SIZE = 12
_GCM_TAG_SIZE = 16


def _dem_key(kem_secret: bytes) -> bytes:
    """Derive the AES-256-GCM key from the KEM secret."""
    return hashlib.sha256(_KDF_PREFIX + kem_secret).digest()


def encrypt_data(
    params: CurveParams,
    pk: PK_PRE1,
    data: bytes,
    aad: bytes | None = None,
) -> tuple[bytes, bytes]:
    """Encrypt arbitrary-size ``data`` for the holder of ``sk`` matching
    ``pk``.

    :param params: the shared curve parameters.
    :param pk: the recipient's (data owner's) public key.
    :param data: plaintext of any size.
    :param aad: optional additional authenticated data; must be supplied
        again to :func:`decrypt_data`.
    :return: ``(capsule, payload)``.  The *capsule* is a serialized
        second-level PRE1 ciphertext of the KEM secret and is what the proxy
        re-encrypts (:func:`reencrypt_capsule`); the *payload* is the
        AES-256-GCM encryption of ``data`` and is shared unchanged between
        all recipients.
    """
    kem_secret = os.urandom(_KEM_SECRET_SIZE)
    capsule = PRE1_level2_encrypt(params, kem_secret, pk).to_bytes()
    nonce = os.urandom(_NONCE_SIZE)
    ciphertext = AESGCM(_dem_key(kem_secret)).encrypt(nonce, data, aad)
    return capsule, nonce + ciphertext


def decrypt_data(
    params: CurveParams,
    sk: SK_PRE1,
    capsule: bytes,
    payload: bytes,
    aad: bytes | None = None,
) -> bytes:
    """Decrypt ``payload`` using the KEM secret recovered from ``capsule``.

    Works both for the data owner (original second-level capsule, decrypted
    with the owner's key) and for a delegatee (capsule transformed by the
    proxy with :func:`reencrypt_capsule`, decrypted with the delegatee's
    key) -- PRE1 decryption handles every ciphertext type.

    :raises ValueError: if the capsule or payload is malformed.
    :raises cryptography.exceptions.InvalidTag: if the payload was tampered
        with, the wrong key was used, or ``aad`` does not match.
    """
    if len(payload) < _NONCE_SIZE + _GCM_TAG_SIZE:
        raise ValueError("payload too short to be a nonce plus a GCM ciphertext")

    ciphertext = Ciphertext_PRE1_from_bytes(capsule)
    recovered = PRE1_decrypt(params, ciphertext, sk)
    # The KEM secret is transported as a big integer, which strips leading
    # zero bytes; pad it back to its fixed size.  (With a wrong key the
    # "recovered" bytes are garbage and the GCM tag check below fails.)
    kem_secret = recovered.rjust(_KEM_SECRET_SIZE, b"\x00")

    nonce, dem_ciphertext = payload[:_NONCE_SIZE], payload[_NONCE_SIZE:]
    return AESGCM(_dem_key(kem_secret)).decrypt(nonce, dem_ciphertext, aad)


def reencrypt_capsule(params: CurveParams, capsule: bytes, rekey: bytes) -> bytes:
    """Proxy-side transform: re-encrypt a capsule for the delegatee.

    The proxy learns nothing about the KEM secret or the data.

    :param params: the shared curve parameters.
    :param capsule: a capsule produced by :func:`encrypt_data` (a serialized
        second-level PRE1 ciphertext).
    :param rekey: the delegation key from
        :func:`proxy_recrypt.generate_reencryption_key`.
    :return: the transformed capsule (serialized re-encrypted ciphertext),
        to be handed to the delegatee together with the unchanged payload.
    :raises ValueError: if the capsule is not second-level or an input is
        malformed.
    """
    ciphertext = Ciphertext_PRE1_from_bytes(capsule)
    return PRE1_reencrypt(params, ciphertext, rekey).to_bytes()
