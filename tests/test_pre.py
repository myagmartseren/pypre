import proxy_recrypt as legacy
import pytest

from proxy_recrypt import PRE
from proxy_recrypt._payload import ffi, lib


@pytest.fixture(scope="module")
def owner():
    return PRE()


@pytest.mark.parametrize("data", [b"", b"\x00bytes\x00", bytes(range(256)) * 4096])
def test_share(owner, data):
    reader = PRE(owner.params)
    proxy = PRE(owner.params)
    pk, sk = owner.keygen()
    pub, secret = reader.keygen()
    capsule, payload = owner.encrypt(pk, data, aad=b"notes")
    assert len(payload) == len(data) + 28
    assert owner.decrypt(sk, capsule, payload, aad=b"notes") == data
    share = proxy.reencrypt(owner.generate_rekey(sk, pub), capsule)
    assert reader.decrypt(secret, share, payload, aad=b"notes") == data
    with pytest.raises(ValueError):
        reader.decrypt(secret, share, payload, aad=b"other")


def test_interoperation(owner):
    pk, sk = owner.keygen()
    params = legacy.CurveParams_from_bytes(owner.params)
    capsule, payload = legacy.encrypt_data(params, legacy.PK_PRE1_from_bytes(pk), b"old", b"id")
    assert owner.decrypt(sk, capsule, payload, aad=b"id") == b"old"
    capsule, payload = owner.encrypt(pk, b"new", aad=b"id")
    params = legacy.CurveParams_from_bytes(owner.params)
    assert legacy.decrypt_data(params, legacy.SK_PRE1_from_bytes(sk), capsule, payload, b"id") == b"new"


def test_restore_leading_zeroes(owner, monkeypatch):
    pk, sk = owner.keygen()
    monkeypatch.setattr("proxy_recrypt.api.secrets.token_bytes", lambda n: b"\0" * (n - 1) + b"\x01")
    assert owner.decrypt(sk, *owner.encrypt(pk, b"data")) == b"data"


def test_authentication(owner):
    pk, sk = owner.keygen()
    cap, data = owner.encrypt(pk, b"content")
    for bad in (data[:20], data[:-1] + bytes([data[-1] ^ 1])):
        with pytest.raises(ValueError):
            owner.decrypt(sk, cap, bad)
    with pytest.raises(TypeError):
        owner.encrypt(pk, "text")


def test_small_c_buffer():
    out = ffi.new("unsigned char[]", 4)
    assert lib.proxy_recrypt_seal(bytes(32), b"abc", 3, b"", 0, out, 4) == 0


def test_independent_parameters(owner):
    pk, sk = owner.keygen()
    other = PRE()
    cap, data = owner.encrypt(pk, b"first")
    pk2, sk2 = other.keygen()
    cap2, data2 = other.encrypt(pk2, b"second")
    assert owner.decrypt(sk, cap, data) == b"first"
    assert other.decrypt(sk2, cap2, data2) == b"second"


@pytest.mark.parametrize("size", [2**20 - 1, 2**20, 2**20 + 1, 3 * 2**20 + 7])
def test_chunked_payload_matches_v1(owner, size):
    data = b"x" * size
    aad = b"a" * (2**20 + 3)
    pk, sk = owner.keygen()
    capsule, payload = owner.encrypt(pk, data, aad=aad)
    assert len(payload) == size + lib.PROXY_RECRYPT_OVERHEAD
    params = legacy.CurveParams_from_bytes(owner.params)
    assert legacy.decrypt_data(params, legacy.SK_PRE1_from_bytes(sk), capsule, payload, aad) == data
    assert owner.decrypt(sk, capsule, payload, aad=aad) == data
