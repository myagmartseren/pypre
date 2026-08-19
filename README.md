# pypre

Python bindings for the [JHU-MIT Proxy Re-encryption Library (proxylib)](http://spar.isi.jhu.edu/~mgreen/prl/),
exposing the AFGH **"PRE1"** unidirectional proxy re-encryption scheme
(Ateniese, Fu, Green, Hohenberger — NDSS'05) built on the MIRACL big-number
library.

Proxy re-encryption lets Alice publish a *re-encryption (delegation) key*
that allows a semi-trusted proxy to transform ciphertexts encrypted under
Alice's public key into ciphertexts decryptable by Bob — without the proxy
learning the plaintext and without sharing Alice's secret key.

## Repository layout

```
src/pypre.cpp        CPython extension module
setup.py             builds the extension (expects the static archives below)
build_native.sh      builds external/miracl/miracl.a, external/proxylib/proxylib.a
                     (both with -fPIC) and then the extension in-place
external/miracl/     vendored MIRACL sources
external/proxylib/   vendored JHU-MIT Proxy Re-encryption Library sources
tests/test_pypre.py  test suite (plain python or pytest)
example/example.py   end-to-end demo
```

## Building

Requirements: Linux x86-64, `g++`, `ar`, Python 3 with `setuptools` and the
CPython development headers.

```sh
./build_native.sh
```

This produces `pypre.cpython-*.so` in the repository root. It:

1. compiles the MIRACL sources from the `linux64` compile list into
   `external/miracl/miracl.a` — with `-fPIC` (the stock `linux64` script omits
   it, which breaks linking into a Python shared object). Because the vendored
   `mirdef.h` defines `MR_CPP`, the MIRACL C sources are compiled as C++ to
   keep symbol linkage consistent;
2. compiles proxylib into `external/proxylib/proxylib.a` (also `-fPIC`);
3. runs `python3 setup.py build_ext --inplace`.

`CXX`, `AR` and `PYTHON` can be overridden via the environment, e.g.
`PYTHON=python3.12 ./build_native.sh`.

If `Python.h` is not in your compiler's default include path, either export
`CPATH` (e.g. `export CPATH=$HOME/.local/include/python3.12`) before building,
or place the headers in `~/.local/include/pythonX.Y/` — `setup.py` picks that
directory up automatically when the default location has no headers.

Run the tests and the demo:

```sh
python3 tests/test_pypre.py     # or: pytest tests/test_pypre.py
python3 example/example.py
```

## Quick start

```python
import pypre

# One-time system setup: parameters shared by all users.
params = pypre.CurveParams()
pypre.PRE1_generate_params(params)

# Keypairs.
alice_pk, alice_sk = pypre.PK_PRE1(), pypre.SK_PRE1()
pypre.PRE1_keygen(params, alice_pk, alice_sk)
bob_pk, bob_sk = pypre.PK_PRE1(), pypre.SK_PRE1()
pypre.PRE1_keygen(params, bob_pk, bob_sk)

# Alice encrypts a message under her own key (re-encryptable form).
ct = pypre.PRE1_level2_encrypt(params, b"hello proxy world", alice_pk)

# Alice delegates to Bob; the proxy re-encrypts; Bob decrypts.
rk = pypre.PRE1_delegate(params, bob_pk, alice_sk)      # bytes
ct_bob = pypre.PRE1_reencrypt(params, ct, rk)
assert pypre.PRE1_decrypt(params, ct_bob, bob_sk) == b"hello proxy world"
```

## API reference

### Types

| Type | Description |
| --- | --- |
| `CurveParams` | Public curve parameters, shared by all users. |
| `PK_PRE1` | PRE1 public key. |
| `SK_PRE1` | PRE1 secret key. |
| `Ciphertext_PRE1` | PRE1 ciphertext. Read-only attribute `type` (see constants below). |

All four types have a `to_bytes() -> bytes` method (binary serialization) and
a matching module-level `*_from_bytes(data: bytes)` constructor. Delegation
keys are plain `bytes` at the API boundary.

### Functions

| Function | Description |
| --- | --- |
| `PRE1_generate_params(params) -> True` | Generate curve parameters into `params` (in place). |
| `PRE1_keygen(params, pk, sk) -> True` | Generate a keypair into `pk`/`sk` (in place). |
| `PRE1_level1_encrypt(params, message: bytes, pk) -> Ciphertext_PRE1` | First-level encryption — **not** re-encryptable. |
| `PRE1_level2_encrypt(params, message: bytes, pk) -> Ciphertext_PRE1` | Second-level encryption — re-encryptable. |
| `PRE1_delegate(params, delegatee_pk, delegator_sk) -> bytes` | Produce the unidirectional re-encryption key delegator→delegatee. |
| `PRE1_reencrypt(params, ciphertext, delegation_key: bytes) -> Ciphertext_PRE1` | Transform a second-level ciphertext for the delegatee. |
| `PRE1_decrypt(params, ciphertext, sk) -> bytes` | Decrypt any ciphertext type with the appropriate secret key. |
| `CurveParams_from_bytes(data) -> CurveParams` | Deserialize parameters. |
| `PK_PRE1_from_bytes(data) -> PK_PRE1` | Deserialize a public key.¹ |
| `SK_PRE1_from_bytes(data) -> SK_PRE1` | Deserialize a secret key. |
| `Ciphertext_PRE1_from_bytes(data) -> Ciphertext_PRE1` | Deserialize a ciphertext.¹ |

¹ Curve parameters must have been generated or deserialized first in the
current process (a `RuntimeError` is raised otherwise).

### Constants

`CIPH_FIRST_LEVEL = 0`, `CIPH_SECOND_LEVEL = 1`, `CIPH_REENCRYPTED = 2`
— the possible values of `Ciphertext_PRE1.type`.

### Errors

Invalid arguments and malformed serialized data raise `ValueError`
(including messages longer than 63 bytes); failures inside proxylib raise
`RuntimeError`; a failure to seed the RNG at import time raises
`ImportError`.

## Notes and limitations

* **Plaintext size**: plaintexts are embedded in the field F_p (|p| = 512
  bits), so a single ciphertext holds at most **63 bytes**. For larger data,
  use hybrid encryption: encrypt a random symmetric key with pypre and the
  payload with an AEAD cipher.
* **Leading zero bytes**: plaintexts are encoded as big integers, so leading
  `b"\x00"` bytes are not preserved by decrypt (`b"\x00abc"` decrypts to
  `b"abc"`). Length-prefix or pad your messages if that matters.
* **Single parameter set per process**: MIRACL keeps the active curve in
  global state; use one `CurveParams` instance at a time per process.
* **Not thread-safe**: proxylib/MIRACL use global state (`SAFESTATIC`),
  so keep all pypre calls on one thread.
* proxylib is a research library published in 2007 under a non-commercial
  research license (see the headers in `external/proxylib/`); this project
  inherits those constraints.
