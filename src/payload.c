#include "proxy_recrypt.h"

#include <limits.h>
#include <stdint.h>
#include <string.h>
#include <openssl/crypto.h>
#include <openssl/evp.h>
#include <openssl/rand.h>

enum {
    KEY = PROXY_RECRYPT_KEY_BYTES,
    NONCE = PROXY_RECRYPT_NONCE_BYTES,
    TAG = PROXY_RECRYPT_TAG_BYTES,
    OVERHEAD = PROXY_RECRYPT_OVERHEAD,
    CHUNK = 1024 * 1024
};
_Static_assert(CHUNK <= INT_MAX, "EVP update must accept a complete chunk");

int proxy_recrypt_sealed_size(size_t plaintext_size, size_t *result)
{
    if (!result || plaintext_size > UINT32_MAX || plaintext_size > SIZE_MAX - OVERHEAD)
        return 0;
    *result = plaintext_size + OVERHEAD;
    return 1;
}

int proxy_recrypt_opened_size(size_t payload_size, size_t *result)
{
    if (!result || payload_size < OVERHEAD || payload_size - OVERHEAD > UINT32_MAX)
        return 0;
    *result = payload_size - OVERHEAD;
    return 1;
}

/* Keep the exact v1 domain label, excluding its terminating NUL. */
static int derive_key(const unsigned char secret[KEY], unsigned char key[KEY])
{
    static const unsigned char label[] = "proxy-recrypt-py/kem-v1";
    unsigned char material[sizeof(label) - 1 + KEY];
    memcpy(material, label, sizeof(label) - 1);
    memcpy(material + sizeof(label) - 1, secret, KEY);
    const int ok = EVP_Digest(material, sizeof(material), key, NULL, EVP_sha256(), NULL);
    OPENSSL_cleanse(material, sizeof(material));
    return ok == 1;
}

/* GCM emits exactly one byte per input byte. A NULL destination means AAD.
 * Only bounded lengths cross OpenSSL's signed-int API boundary. */
static int update(EVP_CIPHER_CTX *ctx, const unsigned char *src, size_t left,
                  unsigned char *dst)
{
    while (left) {
        const int count = left > CHUNK ? CHUNK : (int)left;
        int written = 0;
        if (EVP_CipherUpdate(ctx, dst, &written, src, count) != 1)
            return 0;
        if (dst) {
            if (written != count)
                return 0;
            dst += count;
        }
        src += count;
        left -= (size_t)count;
    }
    return 1;
}

static EVP_CIPHER_CTX *begin(const unsigned char secret[KEY],
                             const unsigned char nonce[NONCE], int encrypt,
                             const unsigned char *aad, size_t aad_length)
{
    EVP_CIPHER_CTX *ctx = EVP_CIPHER_CTX_new();
    unsigned char key[KEY];
    const int ready = ctx && derive_key(secret, key) &&
        EVP_CipherInit_ex(ctx, EVP_aes_256_gcm(), NULL, key, nonce, encrypt) == 1;
    OPENSSL_cleanse(key, sizeof(key));
    if (!ready || !update(ctx, aad, aad_length, NULL)) {
        EVP_CIPHER_CTX_free(ctx);
        return NULL;
    }
    return ctx;
}

static int finish(EVP_CIPHER_CTX *ctx)
{
    unsigned char tail[EVP_MAX_BLOCK_LENGTH];
    int written = 0;
    const int ok = EVP_CipherFinal_ex(ctx, tail, &written);
    OPENSSL_cleanse(tail, sizeof(tail));
    return ok == 1 && written == 0;
}

int proxy_recrypt_seal(const unsigned char secret[KEY],
                       const unsigned char *input, size_t length,
                       const unsigned char *aad, size_t aad_length,
                       unsigned char *out, size_t capacity)
{
    size_t required;
    if (!secret || !input || !out || (!aad && aad_length) || aad_length > UINT32_MAX ||
        !proxy_recrypt_sealed_size(length, &required) || capacity < required)
        return 0;

    if (RAND_bytes(out, NONCE) != 1)
        return 0;
    EVP_CIPHER_CTX *ctx = begin(secret, out, 1, aad, aad_length);
    unsigned char *ciphertext = out + NONCE;
    const int ok = ctx && update(ctx, input, length, ciphertext) && finish(ctx) &&
        EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_GET_TAG, TAG, ciphertext + length) == 1;
    EVP_CIPHER_CTX_free(ctx);
    if (!ok)
        OPENSSL_cleanse(out, required);
    return ok;
}

int proxy_recrypt_open(const unsigned char secret[KEY],
                       const unsigned char *input, size_t length,
                       const unsigned char *aad, size_t aad_length,
                       unsigned char *out, size_t capacity)
{
    size_t required;
    if (!secret || !input || !out || (!aad && aad_length) || aad_length > UINT32_MAX ||
        !proxy_recrypt_opened_size(length, &required) || capacity < required)
        return 0;

    const unsigned char *ciphertext = input + NONCE;
    unsigned char tag[TAG];
    memcpy(tag, ciphertext + required, TAG);
    EVP_CIPHER_CTX *ctx = begin(secret, input, 0, aad, aad_length);
    const int ok = ctx && EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_SET_TAG, TAG, tag) == 1 &&
        update(ctx, ciphertext, required, out) && finish(ctx);
    EVP_CIPHER_CTX_free(ctx);
    /* EVP may write plaintext before it authenticates the final tag. */
    if (!ok)
        OPENSSL_cleanse(out, required);
    return ok;
}
