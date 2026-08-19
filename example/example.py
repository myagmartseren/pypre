"""pypre demo: unidirectional proxy re-encryption (AFGH "PRE1" scheme).

Scenario: Alice wants a semi-trusted proxy to be able to transform
ciphertexts encrypted under *her* public key into ciphertexts that *Bob*
can decrypt -- without the proxy ever learning the plaintext, and without
giving the proxy (or Bob) Alice's secret key.

Run from the repository root after building (see README.md):

    python3 example/example.py
"""

import os
import sys

# Allow running from a source checkout where pypre.*.so sits in the repo root.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pypre  # noqa: E402


def main():
    # ------------------------------------------------------------------
    # 1. System setup: generate the public curve parameters.
    #    These are shared by every user of the deployment; generate them
    #    once and distribute them (e.g. via params.to_bytes()).
    # ------------------------------------------------------------------
    print("Generating curve parameters (this takes a few seconds) ...")
    params = pypre.CurveParams()
    pypre.PRE1_generate_params(params)

    # ------------------------------------------------------------------
    # 2. Key generation: one keypair for Alice, one for Bob.
    # ------------------------------------------------------------------
    alice_pk, alice_sk = pypre.PK_PRE1(), pypre.SK_PRE1()
    pypre.PRE1_keygen(params, alice_pk, alice_sk)

    bob_pk, bob_sk = pypre.PK_PRE1(), pypre.SK_PRE1()
    pypre.PRE1_keygen(params, bob_pk, bob_sk)
    print("Generated keypairs for Alice and Bob")

    message = b"hello proxy world"  # max 63 bytes per ciphertext

    # ------------------------------------------------------------------
    # 3. First-level encryption: NOT re-encryptable.  Use this for data
    #    that must only ever be readable by the recipient.
    # ------------------------------------------------------------------
    ct1 = pypre.PRE1_level1_encrypt(params, message, alice_pk)
    assert ct1.type == pypre.CIPH_FIRST_LEVEL
    assert pypre.PRE1_decrypt(params, ct1, alice_sk) == message
    print("Level-1 encrypt/decrypt (Alice -> Alice): OK")

    # ------------------------------------------------------------------
    # 4. Second-level encryption: re-encryptable.  Alice can later allow
    #    a proxy to transform this for a delegatee of her choice.
    # ------------------------------------------------------------------
    ct2 = pypre.PRE1_level2_encrypt(params, message, alice_pk)
    assert ct2.type == pypre.CIPH_SECOND_LEVEL
    # Alice can of course still decrypt it herself:
    assert pypre.PRE1_decrypt(params, ct2, alice_sk) == message
    print("Level-2 encrypt/decrypt (Alice -> Alice): OK")

    # ------------------------------------------------------------------
    # 5. Delegation: Alice (delegator) produces a re-encryption key for
    #    Bob (delegatee) from Bob's PUBLIC key and her own SECRET key.
    #    The delegation key is plain bytes -- hand it to the proxy.
    #    NOTE: it transforms Alice->Bob only (unidirectional).
    # ------------------------------------------------------------------
    delegation_key = pypre.PRE1_delegate(params, bob_pk, alice_sk)
    print("Delegation key Alice->Bob: %d bytes" % len(delegation_key))

    # ------------------------------------------------------------------
    # 6. Re-encryption: the proxy transforms Alice's second-level
    #    ciphertext into one for Bob.  The proxy learns nothing about
    #    the plaintext and never sees a secret key.
    # ------------------------------------------------------------------
    ct_bob = pypre.PRE1_reencrypt(params, ct2, delegation_key)
    assert ct_bob.type == pypre.CIPH_REENCRYPTED

    # ------------------------------------------------------------------
    # 7. Bob decrypts the re-encrypted ciphertext with his own key.
    # ------------------------------------------------------------------
    recovered = pypre.PRE1_decrypt(params, ct_bob, bob_sk)
    assert recovered == message
    print("Re-encrypted decrypt (proxy -> Bob):", recovered)

    # ------------------------------------------------------------------
    # 8. Serialization: every object converts to/from bytes, so params,
    #    keys and ciphertexts can be stored or sent over the network.
    #    Always load CurveParams first in a fresh process.
    # ------------------------------------------------------------------
    params_blob = params.to_bytes()
    pk_blob = alice_pk.to_bytes()
    sk_blob = alice_sk.to_bytes()
    ct_blob = ct1.to_bytes()

    params2 = pypre.CurveParams_from_bytes(params_blob)
    alice_pk2 = pypre.PK_PRE1_from_bytes(pk_blob)
    alice_sk2 = pypre.SK_PRE1_from_bytes(sk_blob)
    ct1_again = pypre.Ciphertext_PRE1_from_bytes(ct_blob)
    assert pypre.PRE1_decrypt(params2, ct1_again, alice_sk2) == message
    print("Serialization roundtrip (params/pk/sk/ciphertext): OK")

    print("\nAll steps completed successfully.")


if __name__ == "__main__":
    main()
