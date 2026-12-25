"""Median local API time. Excludes disk I/O and network transport."""
from statistics import median
from time import perf_counter_ns

from proxy_recrypt import PRE


def measure(fn, *args):
    fn(*args)
    samples = []
    for _ in range(10):
        start = perf_counter_ns()
        fn(*args)
        samples.append((perf_counter_ns() - start) / 1e6)
    return f"{median(samples):.3f}"


pre = PRE()
pk, sk = pre.keygen()
pub, secret = pre.keygen()
rk = pre.generate_rekey(sk, pub)
print("bytes,keygen_ms,encrypt_ms,delegate_ms,transform_ms,owner_open_ms,recipient_open_ms")
for size in (0, 1024, 1048576, 8388608):
    data = bytes(size)
    capsule, payload = pre.encrypt(pk, data)
    transformed = pre.reencrypt(rk, capsule)
    assert pre.decrypt(secret, transformed, payload) == data
    print(size, measure(pre.keygen), measure(pre.encrypt, pk, data),
          measure(pre.generate_rekey, sk, pub), measure(pre.reencrypt, rk, capsule),
          measure(pre.decrypt, sk, capsule, payload),
          measure(pre.decrypt, secret, transformed, payload), sep=",")
