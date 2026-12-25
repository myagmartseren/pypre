#ifndef PROXY_RECRYPT_H
#define PROXY_RECRYPT_H
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

/* BEGIN CFFI */
enum {
    PROXY_RECRYPT_KEY_BYTES = 32,
    PROXY_RECRYPT_NONCE_BYTES = 12,
    PROXY_RECRYPT_TAG_BYTES = 16,
    PROXY_RECRYPT_OVERHEAD = PROXY_RECRYPT_NONCE_BYTES + PROXY_RECRYPT_TAG_BYTES
};

/* All functions return 1 on success and 0 on failure. Sizes are in bytes.
 * Size helpers leave the result untouched for unsupported lengths. */
int proxy_recrypt_sealed_size(size_t plaintext_size, size_t *result);
int proxy_recrypt_opened_size(size_t payload_size, size_t *result);

/* Use a fresh 32-byte secret per file. Supply disjoint input and output
 * buffers. AAD may be NULL when aad_length is zero. Input and out must
 * always be non-NULL. Do not read out unless the operation succeeded.
 * Wire format: nonce || ciphertext || authentication tag. */
int proxy_recrypt_seal(const unsigned char secret[PROXY_RECRYPT_KEY_BYTES],
                       const unsigned char *input, size_t length,
                       const unsigned char *aad, size_t aad_length,
                       unsigned char *out, size_t capacity);
int proxy_recrypt_open(const unsigned char secret[PROXY_RECRYPT_KEY_BYTES],
                       const unsigned char *input, size_t length,
                       const unsigned char *aad, size_t aad_length,
                       unsigned char *out, size_t capacity);
/* END CFFI */

#ifdef __cplusplus
}
#endif
#endif
