"""proxy-recrypt: unidirectional proxy re-encryption for Python.

Bindings for the JHU-MIT Proxy Re-encryption Library (proxylib), exposing the
AFGH "PRE1" scheme (Ateniese, Fu, Green, Hohenberger -- NDSS'05) over the
MIRACL big-number library, plus a hybrid (KEM/DEM) layer for arbitrary-size
data.

Typical flow::

    import proxy_recrypt as prc

    params = prc.generate_params()
    alice_pk, alice_sk = prc.generate_keypair(params)
    bob_pk, bob_sk = prc.generate_keypair(params)

    capsule, payload = prc.encrypt_data(params, alice_pk, b"a large file...")
    rekey = prc.generate_reencryption_key(params, bob_pk, alice_sk)
    capsule_bob = prc.reencrypt_capsule(params, capsule, rekey)
    assert prc.decrypt_data(params, bob_sk, capsule_bob, payload) == b"a large file..."

The low-level PRE1 primitives (63-byte plaintexts, one pairing group element
per message) are also re-exported from :mod:`proxy_recrypt._native`.
"""

from __future__ import annotations

from proxy_recrypt._native import (  # noqa: F401
    CIPH_FIRST_LEVEL,
    CIPH_REENCRYPTED,
    CIPH_SECOND_LEVEL,
    Ciphertext_PRE1,
    Ciphertext_PRE1_from_bytes,
    CurveParams,
    CurveParams_from_bytes,
    PK_PRE1,
    PK_PRE1_from_bytes,
    PRE1_decrypt,
    PRE1_delegate,
    PRE1_generate_params,
    PRE1_keygen,
    PRE1_level1_encrypt,
    PRE1_level2_encrypt,
    PRE1_reencrypt,
    SK_PRE1,
    SK_PRE1_from_bytes,
)
from proxy_recrypt.hybrid import (  # noqa: F401
    decrypt_data,
    encrypt_data,
    reencrypt_capsule,
)

from .api import PRE

__version__ = "1.1.0"

__all__ = [
    "PRE",
    # Native types and constants
    "CurveParams",
    "PK_PRE1",
    "SK_PRE1",
    "Ciphertext_PRE1",
    "CIPH_FIRST_LEVEL",
    "CIPH_SECOND_LEVEL",
    "CIPH_REENCRYPTED",
    # Deserializers
    "CurveParams_from_bytes",
    "PK_PRE1_from_bytes",
    "SK_PRE1_from_bytes",
    "Ciphertext_PRE1_from_bytes",
    # Low-level PRE1 primitives
    "PRE1_generate_params",
    "PRE1_keygen",
    "PRE1_level1_encrypt",
    "PRE1_level2_encrypt",
    "PRE1_delegate",
    "PRE1_reencrypt",
    "PRE1_decrypt",
    # High-level convenience API
    "generate_params",
    "generate_keypair",
    "encrypt_message",
    "decrypt_message",
    "generate_reencryption_key",
    "reencrypt",
    # Hybrid (KEM/DEM) API
    "encrypt_data",
    "decrypt_data",
    "reencrypt_capsule",
    "__version__",
]


def generate_params() -> CurveParams:
    """Generate fresh public curve parameters for the PRE1 scheme.

    The parameters are shared by every user of a deployment: generate them
    once, then distribute ``params.to_bytes()`` and load them elsewhere with
    :func:`CurveParams_from_bytes`.

    Takes a few seconds (random 512-bit prime field + pairing setup).
    """
    params = CurveParams()
    PRE1_generate_params(params)
    return params


def generate_keypair(params: CurveParams) -> tuple[PK_PRE1, SK_PRE1]:
    """Generate a PRE1 keypair.

    :param params: the shared curve parameters.
    :return: ``(public_key, secret_key)``.
    """
    pk, sk = PK_PRE1(), SK_PRE1()
    PRE1_keygen(params, pk, sk)
    return pk, sk


def encrypt_message(
    params: CurveParams, pk: PK_PRE1, message: bytes, level: int = 2
) -> Ciphertext_PRE1:
    """Encrypt a short message (at most 63 bytes) directly with PRE1.

    :param params: the shared curve parameters.
    :param pk: the recipient's public key.
    :param message: plaintext of at most 63 bytes.  Note that leading zero
        bytes are not preserved by decryption (plaintexts are encoded as big
        integers); for arbitrary data use :func:`encrypt_data` instead.
    :param level: ``2`` (default) produces a *re-encryptable* ("second
        level") ciphertext; ``1`` produces a first-level ciphertext that can
        never be re-encrypted for a delegatee.
    :raises ValueError: if the message is too long or ``level`` is invalid.
    """
    if level == 1:
        return PRE1_level1_encrypt(params, message, pk)
    if level == 2:
        return PRE1_level2_encrypt(params, message, pk)
    raise ValueError("level must be 1 or 2, got %r" % (level,))


def decrypt_message(
    params: CurveParams, sk: SK_PRE1, ciphertext: Ciphertext_PRE1
) -> bytes:
    """Decrypt a PRE1 ciphertext of any type (first/second level or
    re-encrypted) with the appropriate secret key."""
    return PRE1_decrypt(params, ciphertext, sk)


def generate_reencryption_key(
    params: CurveParams, delegatee_pk: PK_PRE1, delegator_sk: SK_PRE1
) -> bytes:
    """Produce the unidirectional re-encryption (delegation) key
    delegator -> delegatee.

    Give the returned bytes to the proxy: they let it transform the
    delegator's second-level ciphertexts into ciphertexts the delegatee can
    decrypt, without revealing plaintexts or secret keys to the proxy.

    :param params: the shared curve parameters.
    :param delegatee_pk: the *delegatee's* (e.g. Bob's) public key.
    :param delegator_sk: the *delegator's* (e.g. Alice's) secret key.
    """
    return PRE1_delegate(params, delegatee_pk, delegator_sk)


def reencrypt(
    params: CurveParams, ciphertext: Ciphertext_PRE1, rekey: bytes
) -> Ciphertext_PRE1:
    """Proxy-side transform: re-encrypt a second-level ciphertext for the
    delegatee using a re-encryption key from
    :func:`generate_reencryption_key`.

    :raises ValueError: if the ciphertext is not second-level or the rekey
        is malformed.
    """
    return PRE1_reencrypt(params, ciphertext, rekey)
