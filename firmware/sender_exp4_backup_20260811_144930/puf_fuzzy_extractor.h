#ifndef PUF_FUZZY_EXTRACTOR_H
#define PUF_FUZZY_EXTRACTOR_H

#include <stdint.h>
#include <stddef.h>

struct PufHelperData
{
    const uint32_t *positions;
    const uint8_t *helper_bits;
    const uint8_t *checksum;
};

bool puf_reconstruct_key(
    const uint8_t *sram,
    const PufHelperData *helper,
    uint32_t node_id,
    const char *hkdf_info,
    size_t hkdf_len,
    uint8_t *key,
    size_t key_len);

#endif