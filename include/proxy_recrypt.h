#ifndef PROXY_RECRYPT_H
#define PROXY_RECRYPT_H
#include <stddef.h>

/* Input and output buffers must be disjoint. Returns 1 on success, 0 on
 * failure. Output length is input length plus 28 for seal, minus 28 for open.
 * The secret must be 32 random bytes and unique to the file. */
int proxy_recrypt_seal(const unsigned char secret[32],
                const unsigned char *input, size_t length,
                const unsigned char *aad, size_t aad_length,
                unsigned char *out, size_t capacity);
int proxy_recrypt_open(const unsigned char secret[32],
                const unsigned char *input, size_t length,
                const unsigned char *aad, size_t aad_length,
                unsigned char *out, size_t capacity);
#endif
