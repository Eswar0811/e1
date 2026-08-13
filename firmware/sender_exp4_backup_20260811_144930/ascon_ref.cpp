/*
 * Ascon-128 v1.2 AEAD encrypt/decrypt -- a line-for-line port of the
 * public-domain (CC0) ascon-c reference implementation's aead.c
 * (https://github.com/ascon/ascon-c, tag v1.2.6.1,
 * crypto_aead/ascon128v12/ref/aead.c). The only changes from upstream:
 * the state-transition helpers now come from ascon_ref.h (renamed to
 * avoid polluting the global namespace) and the ASCON_PRINT_STATE debug
 * hooks (no-ops unless that macro is defined, which it never is here)
 * were dropped rather than carried over as dead code.
 */
#include "ascon_ref.h"
#include "crypto_aead.h"

int crypto_aead_encrypt(
    unsigned char *c, unsigned long long *clen,
    const unsigned char *m, unsigned long long mlen,
    const unsigned char *ad, unsigned long long adlen,
    const unsigned char *nsec,
    const unsigned char *npub,
    const unsigned char *k) {
    (void)nsec;

    // set ciphertext size
    *clen = mlen + CRYPTO_ABYTES;

    // load key and nonce
    const uint64_t K0 = ascon_loadbytes(k, 8);
    const uint64_t K1 = ascon_loadbytes(k + 8, 8);
    const uint64_t N0 = ascon_loadbytes(npub, 8);
    const uint64_t N1 = ascon_loadbytes(npub + 8, 8);

    // initialize
    ascon_state_t s;
    s.x[0] = ASCON_128_IV;
    s.x[1] = K0;
    s.x[2] = K1;
    s.x[3] = N0;
    s.x[4] = N1;
    ascon_p12(&s);
    s.x[3] ^= K0;
    s.x[4] ^= K1;

    if (adlen) {
        // full associated data blocks
        while (adlen >= ASCON_128_RATE) {
            s.x[0] ^= ascon_loadbytes(ad, 8);
            ascon_p6(&s);
            ad += ASCON_128_RATE;
            adlen -= ASCON_128_RATE;
        }
        // final associated data block
        s.x[0] ^= ascon_loadbytes(ad, adlen);
        s.x[0] ^= ASCON_PAD(adlen);
        ascon_p6(&s);
    }
    // domain separation
    s.x[4] ^= 1;

    // full plaintext blocks
    while (mlen >= ASCON_128_RATE) {
        s.x[0] ^= ascon_loadbytes(m, 8);
        ascon_storebytes(c, s.x[0], 8);
        ascon_p6(&s);
        m += ASCON_128_RATE;
        c += ASCON_128_RATE;
        mlen -= ASCON_128_RATE;
    }
    // final plaintext block
    s.x[0] ^= ascon_loadbytes(m, mlen);
    ascon_storebytes(c, s.x[0], mlen);
    s.x[0] ^= ASCON_PAD(mlen);
    c += mlen;

    // finalize
    s.x[1] ^= K0;
    s.x[2] ^= K1;
    ascon_p12(&s);
    s.x[3] ^= K0;
    s.x[4] ^= K1;

    // set tag
    ascon_storebytes(c, s.x[3], 8);
    ascon_storebytes(c + 8, s.x[4], 8);

    return 0;
}

int crypto_aead_decrypt(
    unsigned char *m, unsigned long long *mlen,
    unsigned char *nsec,
    const unsigned char *c, unsigned long long clen,
    const unsigned char *ad, unsigned long long adlen,
    const unsigned char *npub,
    const unsigned char *k) {
    (void)nsec;

    if (clen < CRYPTO_ABYTES) return -1;

    // set plaintext size
    *mlen = clen - CRYPTO_ABYTES;

    // load key and nonce
    const uint64_t K0 = ascon_loadbytes(k, 8);
    const uint64_t K1 = ascon_loadbytes(k + 8, 8);
    const uint64_t N0 = ascon_loadbytes(npub, 8);
    const uint64_t N1 = ascon_loadbytes(npub + 8, 8);

    // initialize
    ascon_state_t s;
    s.x[0] = ASCON_128_IV;
    s.x[1] = K0;
    s.x[2] = K1;
    s.x[3] = N0;
    s.x[4] = N1;
    ascon_p12(&s);
    s.x[3] ^= K0;
    s.x[4] ^= K1;

    if (adlen) {
        // full associated data blocks
        while (adlen >= ASCON_128_RATE) {
            s.x[0] ^= ascon_loadbytes(ad, 8);
            ascon_p6(&s);
            ad += ASCON_128_RATE;
            adlen -= ASCON_128_RATE;
        }
        // final associated data block
        s.x[0] ^= ascon_loadbytes(ad, adlen);
        s.x[0] ^= ASCON_PAD(adlen);
        ascon_p6(&s);
    }
    // domain separation
    s.x[4] ^= 1;

    // full ciphertext blocks
    clen -= CRYPTO_ABYTES;
    while (clen >= ASCON_128_RATE) {
        uint64_t c0 = ascon_loadbytes(c, 8);
        ascon_storebytes(m, s.x[0] ^ c0, 8);
        s.x[0] = c0;
        ascon_p6(&s);
        m += ASCON_128_RATE;
        c += ASCON_128_RATE;
        clen -= ASCON_128_RATE;
    }
    // final ciphertext block
    uint64_t c0 = ascon_loadbytes(c, clen);
    ascon_storebytes(m, s.x[0] ^ c0, clen);
    s.x[0] = ascon_clearbytes(s.x[0], clen);
    s.x[0] |= c0;
    s.x[0] ^= ASCON_PAD(clen);
    c += clen;

    // finalize
    s.x[1] ^= K0;
    s.x[2] ^= K1;
    ascon_p12(&s);
    s.x[3] ^= K0;
    s.x[4] ^= K1;

    // set tag
    uint8_t t[16];
    ascon_storebytes(t, s.x[3], 8);
    ascon_storebytes(t + 8, s.x[4], 8);

    // verify tag (should be constant time, check compiler output)
    int result = 0;
    for (int i = 0; i < CRYPTO_ABYTES; ++i) result |= c[i] ^ t[i];
    result = (((result - 1) >> 8) & 1) - 1;

    return result;
}
