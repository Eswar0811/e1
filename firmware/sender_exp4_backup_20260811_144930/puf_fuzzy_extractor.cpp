
#include <Arduino.h>
#include "puf_fuzzy_extractor.h"

#include <string.h>
#include <mbedtls/md.h>
#include <mbedtls/hkdf.h>

// provisioning_data.h's 640 positions/helper_bits are a repetition-coded
// CODEWORD (PUF_SECRET_LENGTH_BITS * PUF_REPETITION_FACTOR), matching
// firmware/shared/ehclap_protocol/puf_fuzzy_extractor.h and
// experiment1.config's default ECC (repetition, factor 5). The enrolled
// checksum was computed over the *decoded* 128-bit secret
// (experiment1.enrollment.HelperGenerator.generate() hashes secret_bits,
// not the codeword) -- so reconstruction must majority-vote decode the
// codeword down to 128 bits before hashing/HKDF-ing it, or the checksum
// can never match regardless of SRAM stability.
#define PUF_REPETITION_FACTOR    5
#define PUF_SECRET_LENGTH_BITS   128
#define PUF_CODEWORD_LENGTH_BITS (PUF_SECRET_LENGTH_BITS * PUF_REPETITION_FACTOR)
#define PUF_BITS PUF_CODEWORD_LENGTH_BITS
static_assert(PUF_BITS == 640, "PUF_BITS mismatch");

// MSB-first bit read, matching puf_simulation.core.models.SRAMImage's
// documented convention ("flat 0/1 uint8 array ... MSB-first within each
// byte") that provisioning_data.h's positions[] was computed against --
// same convention as firmware/experiment4_sender/puf_fuzzy_extractor.h's
// puf_get_bit(). Reading LSB-first here (as this used to) fetches the wrong
// physical bit for any non-symmetric byte, corrupting ~half the codeword in
// a way the repetition code's noise tolerance can't absorb -- the enrolled
// and reconstructed secrets end up uncorrelated, so every checksum byte
// differs regardless of how stable the real SRAM is.
static inline uint8_t getBit(const uint8_t *buf, uint32_t pos)
{
    return (buf[pos >> 3] >> (7 - (pos & 7))) & 1;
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
    uint8_t codeword_bits[PUF_CODEWORD_LENGTH_BITS];
    uint8_t secret[PUF_SECRET_LENGTH_BITS / 8];

    memset(secret, 0, sizeof(secret));
    if (!sram || !helper || !helper->positions || !helper->helper_bits || !helper->checksum || !hkdf_info || !key)
{
    Serial.println("Invalid PUF inputs");
    return false;
}

// puf_sram_region (sender_exp4.ino) is 1024 bytes -- every helper position
// must index within it, or a corrupted/mismatched provisioning_data.h
// would read out of bounds.
#define PUF_SRAM_REGION_BITS (1024u * 8u)
for (uint32_t i = 0; i < PUF_BITS; i++) {
    if (helper->positions[i] >= PUF_SRAM_REGION_BITS) {
        Serial.printf("Invalid PUF position: %lu\n", (unsigned long)helper->positions[i]);
        return false;
    }
}
for (uint32_t i = 0; i < PUF_CODEWORD_LENGTH_BITS; i++)
{
    uint32_t pos = helper->positions[i];

    uint8_t sram_bit = getBit(sram, pos);
    uint8_t helper_bit = helper->helper_bits[i] & 1;

    codeword_bits[i] = sram_bit ^ helper_bit;
}

// Majority-vote (repetition-code) decode: PUF_REPETITION_FACTOR noisy
// codeword bits collapse to one enrolled secret bit. This is what gives
// the fuzzy extractor its noise tolerance -- skipping it hashes the raw
// noisy codeword directly, which can never match a checksum computed
// over the decoded secret.
//
// Bit-packing order matters here: puf_simulation.core.math_utils
// .bits_to_bytes() (the Python enrollment tool's packer, used to hash
// secret_bits before this checksum was baked into provisioning_data.h)
// uses np.packbits' default MSB-first order -- bit i goes into bit
// (7 - i%8) of byte i/8, matching firmware/shared/ehclap_protocol
// /puf_fuzzy_extractor.h's puf_bits_to_bytes() (0x80 >> (i%8)). Packing
// LSB-first here instead would silently reintroduce a checksum mismatch.
// This repo's only implemented ECC backend is the repetition code (see
// puf_simulation.helper_data.ecc -- BCH/Reed-Solomon are documented
// placeholders, never wired up here or on the enrollment side), so there is
// no BCH decoder to report on. Its equivalent diagnostic is the per-bit
// majority-vote margin: a 5-0/4-1 split is a confident bit, a 3-2 split
// means this boot's SRAM noise nearly flipped that bit. Counting these
// margins (not the bit values) reveals how *noisy* this boot's reading was
// without exposing the reconstructed secret itself.
int margin_bits = 0; // 3-2 or 2-3 splits: won by a single vote
for (int i = 0; i < PUF_SECRET_LENGTH_BITS; i++)
{
    int ones = 0;
    for (int j = 0; j < PUF_REPETITION_FACTOR; j++) {
        ones += codeword_bits[i * PUF_REPETITION_FACTOR + j];
    }
    if (ones == 2 || ones == 3) {
        margin_bits++;
    }
    if (ones > PUF_REPETITION_FACTOR / 2) {
        secret[i >> 3] |= (uint8_t)(0x80 >> (i & 7));
    }
}
    // Never print `secret` -- it's the reconstructed key material, and this
    // runs on every normal boot, not just during enrollment debugging.
    uint8_t hash[32];
    mbedtls_md(
        mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
        secret,
        sizeof(secret),
        hash);

    bool checksum_ok = memcmp(hash, helper->checksum, 32) == 0;
    int diff = 0;
    if (!checksum_ok) {
        for (int i = 0; i < 32; i++) {
            if (hash[i] != helper->checksum[i]) diff++;
        }
    }

    Serial.println("========== PUF REPORT ==========");
    Serial.printf("SRAM region      : %u bytes (.noinit)\n", (unsigned)1024);
    Serial.printf("Codeword bits    : %d (repetition factor %d)\n", PUF_CODEWORD_LENGTH_BITS, PUF_REPETITION_FACTOR);
    Serial.printf("Margin bits      : %d/%d (single-vote-won majority -- higher means noisier this boot)\n",
                  margin_bits, PUF_SECRET_LENGTH_BITS);
    Serial.printf("Checksum         : %s%s\n", checksum_ok ? "PASS" : "FAIL",
                  checksum_ok ? "" : (String(" (") + diff + "/32 bytes differ)").c_str());
    Serial.println("=================================");

    if (!checksum_ok)
    {
        Serial.println("PUF reconstruction checksum mismatch -- this boot's SRAM "
                        "reading did not reconstruct to the enrolled secret; aborting.");

        memset(secret, 0, sizeof(secret));
        memset(codeword_bits, 0, sizeof(codeword_bits));
        return false;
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
    memset(codeword_bits, 0, sizeof(codeword_bits));

    return ret == 0;
}