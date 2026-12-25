#include "proxy_recrypt.h"

#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define CHECK(condition) do { \
    if (!(condition)) { \
        fprintf(stderr, "Line %d failed: %s\n", __LINE__, #condition); \
        return 1; \
    } \
} while (0)

int main(void)
{
    const unsigned char key[PROXY_RECRYPT_KEY_BYTES] = {1};
    const unsigned char data[] = {0, 1, 2, 0, 255};
    unsigned char payload[sizeof(data) + PROXY_RECRYPT_OVERHEAD];
    unsigned char recovered[sizeof(data) + 1];
    size_t n = 7;

    CHECK(!proxy_recrypt_sealed_size(SIZE_MAX, &n));
    CHECK(!proxy_recrypt_opened_size(PROXY_RECRYPT_OVERHEAD - 1, &n));
    CHECK(n == 7);
    CHECK(!proxy_recrypt_sealed_size(1, NULL));
    CHECK(!proxy_recrypt_opened_size(sizeof(payload), NULL));
#if SIZE_MAX > UINT32_MAX
    CHECK(proxy_recrypt_sealed_size(UINT32_MAX, &n));
    CHECK(proxy_recrypt_opened_size(n, &n) && n == UINT32_MAX);
    CHECK(!proxy_recrypt_sealed_size(n + 1, &n));
#endif
    CHECK(proxy_recrypt_sealed_size(sizeof(data), &n) && n == sizeof(payload));
    CHECK(proxy_recrypt_opened_size(n, &n) && n == sizeof(data));
    CHECK(proxy_recrypt_seal(key, data, n, NULL, 0, payload, sizeof(payload)));
    memset(recovered, 0x55, sizeof(recovered));
    CHECK(!proxy_recrypt_open(key, payload, sizeof(payload), NULL, 0, recovered, n - 1));
    CHECK(recovered[0] == 0x55);
    CHECK(proxy_recrypt_open(key, payload, sizeof(payload), NULL, 0, recovered, n));
    CHECK(memcmp(data, recovered, n) == 0 && recovered[n] == 0x55);

    payload[sizeof(payload) - 1] ^= 1;
    CHECK(!proxy_recrypt_open(key, payload, sizeof(payload), NULL, 0, recovered, n));
    for (size_t i = 0; i < n; ++i)
        CHECK(recovered[i] == 0);
    CHECK(recovered[n] == 0x55);
    return 0;
}
