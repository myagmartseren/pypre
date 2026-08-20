"""Tests for the proxy_recrypt package.

Runnable either directly (``python3 tests/test_proxy_recrypt.py``) or with
pytest (``pytest tests/test_proxy_recrypt.py``).  Requires the extension to
be built first: ``./build_native.sh`` (or ``pip install .``).
"""

import os
import sys

try:
    import proxy_recrypt as prc
except ImportError:  # not installed: use the in-place build from the repo
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    import proxy_recrypt as prc

from cryptography.exceptions import InvalidTag

MESSAGE = b"hello proxy world"


def _make_world():
    """Generate params and two keypairs (Alice, Bob)."""
    params = prc.CurveParams()
    assert prc.PRE1_generate_params(params) is True

    alice_pk, alice_sk = prc.PK_PRE1(), prc.SK_PRE1()
    assert prc.PRE1_keygen(params, alice_pk, alice_sk) is True

    bob_pk, bob_sk = prc.PK_PRE1(), prc.SK_PRE1()
    assert prc.PRE1_keygen(params, bob_pk, bob_sk) is True

    return params, alice_pk, alice_sk, bob_pk, bob_sk


_SHARED_WORLD = None


def _shared_world():
    """A world shared by the tests that only read from it (params are slow
    to generate)."""
    global _SHARED_WORLD
    if _SHARED_WORLD is None:
        _SHARED_WORLD = _make_world()
    return _SHARED_WORLD


# ---------------------------------------------------------------------------
# Low-level (native) API
# ---------------------------------------------------------------------------


def test_level1_encrypt_decrypt():
    params, alice_pk, alice_sk, _, _ = _make_world()

    ciphertext = prc.PRE1_level1_encrypt(params, MESSAGE, alice_pk)
    assert isinstance(ciphertext, prc.Ciphertext_PRE1)
    assert ciphertext.type == prc.CIPH_FIRST_LEVEL

    assert prc.PRE1_decrypt(params, ciphertext, alice_sk) == MESSAGE


def test_level2_reencrypt_decrypt():
    params, alice_pk, alice_sk, bob_pk, bob_sk = _make_world()

    # Second-level (re-encryptable) encryption to Alice.
    ciphertext = prc.PRE1_level2_encrypt(params, MESSAGE, alice_pk)
    assert ciphertext.type == prc.CIPH_SECOND_LEVEL

    # Alice can decrypt her own second-level ciphertext directly.
    assert prc.PRE1_decrypt(params, ciphertext, alice_sk) == MESSAGE

    # Alice delegates decryption rights to Bob.
    delegation_key = prc.PRE1_delegate(params, bob_pk, alice_sk)
    assert isinstance(delegation_key, bytes)
    assert len(delegation_key) > 0

    # The proxy re-encrypts Alice's ciphertext for Bob.
    reencrypted = prc.PRE1_reencrypt(params, ciphertext, delegation_key)
    assert reencrypted.type == prc.CIPH_REENCRYPTED

    # Bob decrypts the re-encrypted ciphertext with his own secret key.
    assert prc.PRE1_decrypt(params, reencrypted, bob_sk) == MESSAGE

    # The original ciphertext is untouched and still decryptable by Alice.
    assert ciphertext.type == prc.CIPH_SECOND_LEVEL
    assert prc.PRE1_decrypt(params, ciphertext, alice_sk) == MESSAGE


def test_wrong_key_does_not_decrypt():
    params, alice_pk, _, _, bob_sk = _make_world()
    ciphertext = prc.PRE1_level1_encrypt(params, MESSAGE, alice_pk)
    assert prc.PRE1_decrypt(params, ciphertext, bob_sk) != MESSAGE


def test_message_too_long_raises():
    params, alice_pk, _, _, _ = _make_world()

    # 63 bytes is the maximum plaintext size (plaintexts live in F_p with
    # |p| = 512 bits); 64 bytes must be rejected.
    ok = prc.PRE1_level1_encrypt(params, b"x" * 63, alice_pk)
    assert ok.type == prc.CIPH_FIRST_LEVEL

    for encrypt in (prc.PRE1_level1_encrypt, prc.PRE1_level2_encrypt):
        try:
            encrypt(params, b"x" * 64, alice_pk)
        except ValueError:
            pass
        else:
            raise AssertionError("expected ValueError for 64-byte message")


def test_reencrypt_requires_second_level():
    params, alice_pk, alice_sk, bob_pk, _ = _make_world()
    delegation_key = prc.PRE1_delegate(params, bob_pk, alice_sk)
    level1 = prc.PRE1_level1_encrypt(params, MESSAGE, alice_pk)
    try:
        prc.PRE1_reencrypt(params, level1, delegation_key)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError re-encrypting a level-1 ciphertext")


def test_serialization_roundtrips():
    params, alice_pk, alice_sk, bob_pk, bob_sk = _make_world()

    ciphertext = prc.PRE1_level2_encrypt(params, MESSAGE, alice_pk)
    delegation_key = prc.PRE1_delegate(params, bob_pk, alice_sk)
    reencrypted = prc.PRE1_reencrypt(params, ciphertext, delegation_key)

    # Round-trip every object through bytes.
    params2 = prc.CurveParams_from_bytes(params.to_bytes())
    assert isinstance(params2, prc.CurveParams)
    assert params2.to_bytes() == params.to_bytes()

    alice_pk2 = prc.PK_PRE1_from_bytes(alice_pk.to_bytes())
    assert alice_pk2.to_bytes() == alice_pk.to_bytes()

    alice_sk2 = prc.SK_PRE1_from_bytes(alice_sk.to_bytes())
    assert alice_sk2.to_bytes() == alice_sk.to_bytes()

    bob_sk2 = prc.SK_PRE1_from_bytes(bob_sk.to_bytes())

    ciphertext2 = prc.Ciphertext_PRE1_from_bytes(ciphertext.to_bytes())
    assert ciphertext2.type == ciphertext.type
    assert ciphertext2.to_bytes() == ciphertext.to_bytes()

    reencrypted2 = prc.Ciphertext_PRE1_from_bytes(reencrypted.to_bytes())
    assert reencrypted2.type == prc.CIPH_REENCRYPTED

    # The deserialized objects are fully functional.
    assert prc.PRE1_decrypt(params2, ciphertext2, alice_sk2) == MESSAGE
    assert prc.PRE1_decrypt(params2, reencrypted2, bob_sk2) == MESSAGE

    # A whole new encrypt/delegate/reencrypt/decrypt run using only
    # deserialized objects.
    ct = prc.PRE1_level2_encrypt(params2, MESSAGE, alice_pk2)
    rk = prc.PRE1_delegate(params2, prc.PK_PRE1_from_bytes(bob_pk.to_bytes()), alice_sk2)
    assert prc.PRE1_decrypt(params2, prc.PRE1_reencrypt(params2, ct, rk), bob_sk2) == MESSAGE


def test_malformed_inputs_raise():
    params, alice_pk, alice_sk, bob_pk, _ = _make_world()

    for from_bytes in (
        prc.CurveParams_from_bytes,
        prc.PK_PRE1_from_bytes,
        prc.SK_PRE1_from_bytes,
        prc.Ciphertext_PRE1_from_bytes,
    ):
        try:
            from_bytes(b"\x01\x02\x03")
        except ValueError:
            pass
        else:
            raise AssertionError("expected ValueError for %r" % from_bytes)

    ciphertext = prc.PRE1_level2_encrypt(params, MESSAGE, alice_pk)
    try:
        prc.PRE1_reencrypt(params, ciphertext, b"not a delegation key")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for a bogus delegation key")

    # Uninitialized params are rejected instead of crashing MIRACL.
    empty = prc.CurveParams()
    try:
        prc.PRE1_keygen(empty, prc.PK_PRE1(), prc.SK_PRE1())
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for empty CurveParams")


def test_ciphertext_type_is_read_only():
    params, alice_pk, _, _, _ = _make_world()
    ciphertext = prc.PRE1_level1_encrypt(params, MESSAGE, alice_pk)
    try:
        ciphertext.type = prc.CIPH_SECOND_LEVEL
    except AttributeError:
        pass
    else:
        raise AssertionError("expected Ciphertext_PRE1.type to be read-only")


# ---------------------------------------------------------------------------
# High-level API
# ---------------------------------------------------------------------------


def test_highlevel_message_roundtrip():
    params, alice_pk, alice_sk, _, _ = _shared_world()

    # Default level (2): re-encryptable.
    ct2 = prc.encrypt_message(params, alice_pk, MESSAGE)
    assert ct2.type == prc.CIPH_SECOND_LEVEL
    assert prc.decrypt_message(params, alice_sk, ct2) == MESSAGE

    # Level 1: not re-encryptable.
    ct1 = prc.encrypt_message(params, alice_pk, MESSAGE, level=1)
    assert ct1.type == prc.CIPH_FIRST_LEVEL
    assert prc.decrypt_message(params, alice_sk, ct1) == MESSAGE

    # Invalid level.
    try:
        prc.encrypt_message(params, alice_pk, MESSAGE, level=3)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for level=3")

    # generate_reencryption_key + reencrypt convenience wrappers.
    _, _, alice_sk, bob_pk, bob_sk = _shared_world()
    rekey = prc.generate_reencryption_key(params, bob_pk, alice_sk)
    assert isinstance(rekey, bytes)
    ct_bob = prc.reencrypt(params, ct2, rekey)
    assert ct_bob.type == prc.CIPH_REENCRYPTED
    assert prc.decrypt_message(params, bob_sk, ct_bob) == MESSAGE


def test_hybrid_share_flow():
    params, alice_pk, alice_sk, bob_pk, bob_sk = _shared_world()

    data = os.urandom(100_000)  # way beyond the 63-byte PRE1 limit

    # Alice encrypts for herself.
    capsule, payload = prc.encrypt_data(params, alice_pk, data)
    assert prc.decrypt_data(params, alice_sk, capsule, payload) == data

    # Alice delegates to Bob; the proxy transforms only the capsule.
    rekey = prc.generate_reencryption_key(params, bob_pk, alice_sk)
    capsule_bob = prc.reencrypt_capsule(params, capsule, rekey)

    # Bob decrypts with his own secret key and the *unchanged* payload.
    assert prc.decrypt_data(params, bob_sk, capsule_bob, payload) == data

    # The original capsule still works for Alice.
    assert prc.decrypt_data(params, alice_sk, capsule, payload) == data


def test_hybrid_gcm_tamper_detection():
    params, alice_pk, alice_sk, _, _ = _shared_world()
    capsule, payload = prc.encrypt_data(params, alice_pk, b"attack at dawn")

    # Flip one bit in the DEM ciphertext.
    tampered = bytearray(payload)
    tampered[-1] ^= 0x01
    try:
        prc.decrypt_data(params, alice_sk, capsule, bytes(tampered))
    except InvalidTag:
        pass
    else:
        raise AssertionError("expected InvalidTag for a tampered payload")

    # Truncated payload is rejected outright.
    try:
        prc.decrypt_data(params, alice_sk, capsule, payload[:10])
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for a truncated payload")


def test_hybrid_wrong_key_fails():
    params, alice_pk, alice_sk, _, bob_sk = _shared_world()
    capsule, payload = prc.encrypt_data(params, alice_pk, b"for alice only")

    # Bob has no delegation: decrypting Alice's capsule with his key yields
    # a garbage KEM secret and the GCM tag check fails.
    try:
        prc.decrypt_data(params, bob_sk, capsule, payload)
    except InvalidTag:
        pass
    else:
        raise AssertionError("expected InvalidTag when decrypting with the wrong key")

    # The right key still works.
    assert prc.decrypt_data(params, alice_sk, capsule, payload) == b"for alice only"


def test_hybrid_aad_mismatch_fails():
    params, alice_pk, alice_sk, _, _ = _shared_world()
    capsule, payload = prc.encrypt_data(params, alice_pk, b"bound to context", aad=b"ctx-1")

    # Correct aad decrypts.
    assert prc.decrypt_data(params, alice_sk, capsule, payload, aad=b"ctx-1") == b"bound to context"

    # Wrong or missing aad fails authentication.
    for bad_aad in (b"ctx-2", None):
        try:
            prc.decrypt_data(params, alice_sk, capsule, payload, aad=bad_aad)
        except InvalidTag:
            pass
        else:
            raise AssertionError("expected InvalidTag for aad=%r" % (bad_aad,))


def main():
    tests = [
        (name, fn)
        for name, fn in sorted(globals().items())
        if name.startswith("test_") and callable(fn)
    ]
    failures = 0
    for name, fn in tests:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print("FAIL %s: %r" % (name, exc))
        else:
            print("PASS %s" % name)
    print("%d/%d tests passed" % (len(tests) - failures, len(tests)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
