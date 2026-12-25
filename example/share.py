from proxy_recrypt import PRE

owner = PRE()
proxy = PRE(owner.params)
recipient = PRE(owner.params)

alice_pk, alice_sk = owner.keygen()
bob_pk, bob_sk = recipient.keygen()
capsule, payload = owner.encrypt(alice_pk, b"Shared thesis notes")
rekey = owner.generate_rekey(alice_sk, bob_pk)
transformed = proxy.reencrypt(rekey, capsule)
assert owner.decrypt(alice_sk, capsule, payload) == recipient.decrypt(bob_sk, transformed, payload)
print("Owner and recipient recovered the same file.")
