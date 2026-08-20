"""proxy-recrypt demo: sharing an encrypted file via a semi-trusted proxy.

Scenario: Alice keeps an encrypted document in cloud storage.  Later she
decides to share it with Bob.  Instead of downloading, decrypting and
re-encrypting it herself, she hands the storage provider (the *proxy*) a
re-encryption key.  The proxy transforms the tiny key *capsule* so that Bob
can decrypt -- it never sees the document, the encryption key, or anybody's
secret key, and the (potentially huge) payload is never touched.

Run from the repository root after building (see README.md):

    python3 example/example.py
"""

import os
import sys

try:
    import proxy_recrypt as prc
except ImportError:  # not installed: use the in-place build from the repo
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    import proxy_recrypt as prc


def main():
    # ------------------------------------------------------------------
    # 1. One-time system setup: public curve parameters, shared by every
    #    user.  Distribute them as bytes (params.to_bytes()) and load them
    #    elsewhere with prc.CurveParams_from_bytes().
    # ------------------------------------------------------------------
    print("Generating curve parameters (this takes a few seconds) ...")
    params = prc.generate_params()

    # ------------------------------------------------------------------
    # 2. Everyone generates their own keypair.
    # ------------------------------------------------------------------
    alice_pk, alice_sk = prc.generate_keypair(params)
    bob_pk, bob_sk = prc.generate_keypair(params)
    print("Generated keypairs for Alice and Bob")

    # ------------------------------------------------------------------
    # 3. Alice encrypts a document of arbitrary size for HERSELF.
    #    encrypt_data() returns two byte strings:
    #      - capsule: a small re-encryptable encryption of a fresh data key
    #      - payload: the document, AES-256-GCM encrypted under that key
    #    Both go to cloud storage.
    # ------------------------------------------------------------------
    document = b"quarterly report: " + os.urandom(200_000)
    capsule, payload = prc.encrypt_data(params, alice_pk, document)
    print("Encrypted %d bytes -> capsule %d bytes + payload %d bytes"
          % (len(document), len(capsule), len(payload)))

    # Alice can read her own document back at any time.
    assert prc.decrypt_data(params, alice_sk, capsule, payload) == document
    print("Alice decrypts her own document: OK")

    # ------------------------------------------------------------------
    # 4. Alice decides to share with Bob.  She creates a re-encryption
    #    key from Bob's PUBLIC key and her own SECRET key, and gives it
    #    to the proxy.  It only works in the direction Alice -> Bob.
    # ------------------------------------------------------------------
    rekey = prc.generate_reencryption_key(params, bob_pk, alice_sk)
    print("Re-encryption key Alice->Bob: %d bytes (held by the proxy)" % len(rekey))

    # ------------------------------------------------------------------
    # 5. The PROXY transforms the capsule for Bob.  The payload is not
    #    touched, and the proxy learns nothing about the document.
    # ------------------------------------------------------------------
    capsule_for_bob = prc.reencrypt_capsule(params, capsule, rekey)
    print("Proxy re-encrypted the capsule for Bob")

    # ------------------------------------------------------------------
    # 6. Bob downloads the transformed capsule + the original payload and
    #    decrypts with his OWN secret key.
    # ------------------------------------------------------------------
    shared = prc.decrypt_data(params, bob_sk, capsule_for_bob, payload)
    assert shared == document
    print("Bob decrypts the shared document: OK (%d bytes)" % len(shared))

    # ------------------------------------------------------------------
    # 7. Short messages (up to 63 bytes) can also be encrypted directly,
    #    without the hybrid layer.
    # ------------------------------------------------------------------
    note = prc.encrypt_message(params, alice_pk, b"meet at noon")  # level=2
    note_for_bob = prc.reencrypt(params, note, rekey)
    assert prc.decrypt_message(params, bob_sk, note_for_bob) == b"meet at noon"
    print("Direct short-message share (encrypt_message/reencrypt): OK")

    print("\nAll steps completed successfully.")


if __name__ == "__main__":
    main()
