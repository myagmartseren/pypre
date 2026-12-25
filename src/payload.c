#include "proxy_recrypt.h"
#include <limits.h>
#include <openssl/crypto.h>
#include <openssl/evp.h>
#include <openssl/rand.h>

/* Keep the deployed proxy-recrypt v1 file format, including the KDF label. */
enum { NONCE = 12, TAG = 16, OVERHEAD = NONCE + TAG, KEY = 32 };

static int derive(const unsigned char *secret, unsigned char *key)
{
    static const char label[] = "proxy-recrypt-py/kem-v1";
    EVP_MD_CTX *ctx = EVP_MD_CTX_new();
    int ok = ctx && EVP_DigestInit_ex(ctx, EVP_sha256(), NULL) == 1 &&
             EVP_DigestUpdate(ctx, label, sizeof(label) - 1) == 1 &&
             EVP_DigestUpdate(ctx, secret, KEY) == 1 &&
             EVP_DigestFinal_ex(ctx, key, NULL) == 1;
    EVP_MD_CTX_free(ctx);
    return ok;
}

static int process(int seal, const unsigned char *secret, const unsigned char *input,
                   size_t length, const unsigned char *aad, size_t aad_length,
                   unsigned char *out, size_t capacity)
{
    if (!secret || !input || !out || (!aad && aad_length) || aad_length > INT_MAX ||
        length > INT_MAX || (!seal && length < OVERHEAD))
        return 0;
    size_t bytes = seal ? length : length - OVERHEAD;
    size_t required = seal ? bytes + OVERHEAD : bytes;
    if (capacity < required)
        return 0;

    unsigned char key[KEY], final[EVP_MAX_BLOCK_LENGTH];
    const unsigned char *nonce = seal ? out : input;
    const unsigned char *src = seal ? input : input + NONCE;
    unsigned char *dst = seal ? out + NONCE : out;
    EVP_CIPHER_CTX *ctx = EVP_CIPHER_CTX_new();
    int n = 0, tail = 0, ok = 0;
    if (!ctx || !derive(secret, key) || (seal && RAND_bytes(out, NONCE) != 1))
        goto done;
    if (EVP_CipherInit_ex(ctx, EVP_aes_256_gcm(), NULL, key, nonce, seal) != 1)
        goto done;
    if (aad_length && EVP_CipherUpdate(ctx, NULL, &n, aad, (int)aad_length) != 1)
        goto done;
    if (EVP_CipherUpdate(ctx, dst, &n, src, (int)bytes) != 1 || n != (int)bytes)
        goto done;
    if (!seal && EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_SET_TAG, TAG, (void *)(src + bytes)) != 1)
        goto done;
    if (EVP_CipherFinal_ex(ctx, final, &tail) != 1 || tail != 0)
        goto done;
    if (seal && EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_GET_TAG, TAG, dst + bytes) != 1)
        goto done;
    ok = 1;
done:
    if (!ok)
        OPENSSL_cleanse(out, required);
    OPENSSL_cleanse(key, sizeof key);
    OPENSSL_cleanse(final, sizeof final);
    EVP_CIPHER_CTX_free(ctx);
    return ok;
}

int proxy_recrypt_seal(const unsigned char secret[32], const unsigned char *input, size_t length,
                const unsigned char *aad, size_t aad_length, unsigned char *out, size_t capacity)
{
    return process(1, secret, input, length, aad, aad_length, out, capacity);
}

int proxy_recrypt_open(const unsigned char secret[32], const unsigned char *input, size_t length,
                const unsigned char *aad, size_t aad_length, unsigned char *out, size_t capacity)
{
    return process(0, secret, input, length, aad, aad_length, out, capacity);
}
