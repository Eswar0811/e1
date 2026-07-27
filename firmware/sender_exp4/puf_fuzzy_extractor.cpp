
#include <Arduino.h>
#include "puf_fuzzy_extractor.h"

#include <string.h>
#include <mbedtls/md.h>
#include <mbedtls/hkdf.h>

#define PUF_BITS 640

static inline uint8_t getBit(const uint8_t *buf, uint32_t pos)
{
    return (buf[pos >> 3] >> (pos & 7)) & 1;
}
bool puf_reconstruct_key(
    const uint8_t *sram,
    const PufHelperData *helper,
    uint32_t node_id,
    const char *hkdf_info,
    size_t hkdf_len,
    uint8_t *key,
    size_t key_len)
{
    uint8_t secret[PUF_BITS / 8];

    memset(secret, 0, sizeof(secret));

for (uint32_t i = 0; i < PUF_BITS; i++)
{
    uint8_t bit =
        getBit(sram, helper->positions[i]) ^
        helper->helper_bits[i];

    secret[i >> 3] |= bit << (i & 7);
}
    uint8_t hash[32];
    Serial.println("SECRET:");

for (int i = 0; i < sizeof(secret); i++)
{
    Serial.printf("%02X", secret[i]);

    if ((i + 1) % 16 == 0)
        Serial.println();
}

    mbedtls_md(
        mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
        secret,
        sizeof(secret),
        hash);

    Serial.println("\n===== CHECKSUM DEBUG =====");

Serial.print("Computed : ");

for (int i = 0; i < 32; i++)
{
    Serial.printf("%02X", hash[i]);
}

Serial.println();

Serial.print("Expected : ");

for (int i = 0; i < 32; i++)
{
    Serial.printf("%02X", helper->checksum[i]);
}

Serial.println();
Serial.print("Different checksum bytes: ");

int diff = 0;

for (int i = 0; i < 32; i++)
{
    if (hash[i] != helper->checksum[i])
        diff++;
}

Serial.println(diff);

if (memcmp(hash, helper->checksum, 32) != 0)
{
    Serial.println("WARNING: CHECKSUM MISMATCH (DEBUG MODE)");

    // Continue execution for debugging only.
}

    const mbedtls_md_info_t *md =
        mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);

    int ret =
        mbedtls_hkdf(
            md,
            reinterpret_cast<const unsigned char *>(&node_id),
            sizeof(node_id),
            secret,
            sizeof(secret),
            reinterpret_cast<const unsigned char *>(hkdf_info),
            hkdf_len,
            key,
            key_len);

    memset(secret, 0, sizeof(secret));

    return ret == 0;
}