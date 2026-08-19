"""Tests for the pypre extension module.

Runnable either directly (``python3 tests/test_pypre.py``) or with pytest
(``pytest tests/test_pypre.py``).  Requires the extension to be built first:
``./build_native.sh`` (or ``python3 setup.py build_ext --inplace`` if the
static archives already exist).
"""

import os
import sys

# Allow running from a source checkout where pypre.*.so sits in the repo root.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pypre  # noqa: E402

MESSAGE = b"hello proxy world"


def _make_world():
    """Generate params and two keypairs (Alice, Bob)."""
    params = pypre.CurveParams()
    assert pypre.PRE1_generate_params(params) is True

    alice_pk, alice_sk = pypre.PK_PRE1(), pypre.SK_PRE1()
    assert pypre.PRE1_keygen(params, alice_pk, alice_sk) is True

    bob_pk, bob_sk = pypre.PK_PRE1(), pypre.SK_PRE1()
    assert pypre.PRE1_keygen(params, bob_pk, bob_sk) is True

    return params, alice_pk, alice_sk, bob_pk, bob_sk


def test_level1_encrypt_decrypt():
    params, alice_pk, alice_sk, _, _ = _make_world()

    ciphertext = pypre.PRE1_level1_encrypt(params, MESSAGE, alice_pk)
    assert isinstance(ciphertext, pypre.Ciphertext_PRE1)
    assert ciphertext.type == pypre.CIPH_FIRST_LEVEL

    assert pypre.PRE1_decrypt(params, ciphertext, alice_sk) == MESSAGE


def test_level2_reencrypt_decrypt():
    params, alice_pk, alice_sk, bob_pk, bob_sk = _make_world()

    # Second-level (re-encryptable) encryption to Alice.
    ciphertext = pypre.PRE1_level2_encrypt(params, MESSAGE, alice_pk)
    assert ciphertext.type == pypre.CIPH_SECOND_LEVEL

    # Alice can decrypt her own second-level ciphertext directly.
    assert pypre.PRE1_decrypt(params, ciphertext, alice_sk) == MESSAGE

    # Alice delegates decryption rights to Bob.
    delegation_key = pypre.PRE1_delegate(params, bob_pk, alice_sk)
    assert isinstance(delegation_key, bytes)
    assert len(delegation_key) > 0

    # The proxy re-encrypts Alice's ciphertext for Bob.
    reencrypted = pypre.PRE1_reencrypt(params, ciphertext, delegation_key)
    assert reencrypted.type == pypre.CIPH_REENCRYPTED

    # Bob decrypts the re-encrypted ciphertext with his own secret key.
    assert pypre.PRE1_decrypt(params, reencrypted, bob_sk) == MESSAGE

    # The original ciphertext is untouched and still decryptable by Alice.
    assert ciphertext.type == pypre.CIPH_SECOND_LEVEL
    assert pypre.PRE1_decrypt(params, ciphertext, alice_sk) == MESSAGE


def test_wrong_key_does_not_decrypt():
    params, alice_pk, _, _, bob_sk = _make_world()
    ciphertext = pypre.PRE1_level1_encrypt(params, MESSAGE, alice_pk)
    assert pypre.PRE1_decrypt(params, ciphertext, bob_sk) != MESSAGE


def test_message_too_long_raises():
    params, alice_pk, _, _, _ = _make_world()

    # 63 bytes is the maximum plaintext size (plaintexts live in F_p with
    # |p| = 512 bits); 64 bytes must be rejected.
    ok = pypre.PRE1_level1_encrypt(params, b"x" * 63, alice_pk)
    assert ok.type == pypre.CIPH_FIRST_LEVEL

    for encrypt in (pypre.PRE1_level1_encrypt, pypre.PRE1_level2_encrypt):
        try:
            encrypt(params, b"x" * 64, alice_pk)
        except ValueError:
            pass
        else:
            raise AssertionError("expected ValueError for 64-byte message")


def test_reencrypt_requires_second_level():
    params, alice_pk, alice_sk, bob_pk, _ = _make_world()
    delegation_key = pypre.PRE1_delegate(params, bob_pk, alice_sk)
    level1 = pypre.PRE1_level1_encrypt(params, MESSAGE, alice_pk)
    try:
        pypre.PRE1_reencrypt(params, level1, delegation_key)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError re-encrypting a level-1 ciphertext")


def test_serialization_roundtrips():
    params, alice_pk, alice_sk, bob_pk, bob_sk = _make_world()

    ciphertext = pypre.PRE1_level2_encrypt(params, MESSAGE, alice_pk)
    delegation_key = pypre.PRE1_delegate(params, bob_pk, alice_sk)
    reencrypted = pypre.PRE1_reencrypt(params, ciphertext, delegation_key)

    # Round-trip every object through bytes.
    params2 = pypre.CurveParams_from_bytes(params.to_bytes())
    assert isinstance(params2, pypre.CurveParams)
    assert params2.to_bytes() == params.to_bytes()

    alice_pk2 = pypre.PK_PRE1_from_bytes(alice_pk.to_bytes())
    assert alice_pk2.to_bytes() == alice_pk.to_bytes()

    alice_sk2 = pypre.SK_PRE1_from_bytes(alice_sk.to_bytes())
    assert alice_sk2.to_bytes() == alice_sk.to_bytes()

    bob_sk2 = pypre.SK_PRE1_from_bytes(bob_sk.to_bytes())

    ciphertext2 = pypre.Ciphertext_PRE1_from_bytes(ciphertext.to_bytes())
    assert ciphertext2.type == ciphertext.type
    assert ciphertext2.to_bytes() == ciphertext.to_bytes()

    reencrypted2 = pypre.Ciphertext_PRE1_from_bytes(reencrypted.to_bytes())
    assert reencrypted2.type == pypre.CIPH_REENCRYPTED

    # The deserialized objects are fully functional.
    assert pypre.PRE1_decrypt(params2, ciphertext2, alice_sk2) == MESSAGE
    assert pypre.PRE1_decrypt(params2, reencrypted2, bob_sk2) == MESSAGE

    # A whole new encrypt/delegate/reencrypt/decrypt run using only
    # deserialized objects.
    ct = pypre.PRE1_level2_encrypt(params2, MESSAGE, alice_pk2)
    rk = pypre.PRE1_delegate(params2, pypre.PK_PRE1_from_bytes(bob_pk.to_bytes()), alice_sk2)
    assert pypre.PRE1_decrypt(params2, pypre.PRE1_reencrypt(params2, ct, rk), bob_sk2) == MESSAGE


def test_malformed_inputs_raise():
    params, alice_pk, alice_sk, bob_pk, _ = _make_world()

    for from_bytes in (
        pypre.CurveParams_from_bytes,
        pypre.PK_PRE1_from_bytes,
        pypre.SK_PRE1_from_bytes,
        pypre.Ciphertext_PRE1_from_bytes,
    ):
        try:
            from_bytes(b"\x01\x02\x03")
        except ValueError:
            pass
        else:
            raise AssertionError("expected ValueError for %r" % from_bytes)

    ciphertext = pypre.PRE1_level2_encrypt(params, MESSAGE, alice_pk)
    try:
        pypre.PRE1_reencrypt(params, ciphertext, b"not a delegation key")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for a bogus delegation key")

    # Uninitialized params are rejected instead of crashing MIRACL.
    empty = pypre.CurveParams()
    try:
        pypre.PRE1_keygen(empty, pypre.PK_PRE1(), pypre.SK_PRE1())
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for empty CurveParams")


def test_ciphertext_type_is_read_only():
    params, alice_pk, _, _, _ = _make_world()
    ciphertext = pypre.PRE1_level1_encrypt(params, MESSAGE, alice_pk)
    try:
        ciphertext.type = pypre.CIPH_SECOND_LEVEL
    except AttributeError:
        pass
    else:
        raise AssertionError("expected Ciphertext_PRE1.type to be read-only")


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
