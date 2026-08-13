/*
 * Public AEAD API for the vendored Ascon-128 v1.2 implementation
 * (ascon_ref.cpp). Function signature matches the standard SUPERCOP/
 * NIST-LWC crypto_aead_encrypt/decrypt contract that ascon-c's own
 * aead.c implements, so this header is the only thing
 * experiment2_sender.ino needs to include to call it.
 */
#ifndef CRYPTO_AEAD_H_
#define CRYPTO_AEAD_H_

// Ascon-128 v1.2 sizes (see ascon_ref.h for the internal constants
// these are derived from).
#define CRYPTO_KEYBYTES   16  // key
#define CRYPTO_NSECBYTES  0   // no secret nonce
#define CRYPTO_NPUBBYTES  16  // public nonce
#define CRYPTO_ABYTES     16  // authentication tag

int crypto_aead_encrypt(
    unsigned char *c, unsigned long long *clen,
    const unsigned char *m, unsigned long long mlen,
    const unsigned char *ad, unsigned long long adlen,
    const unsigned char *nsec,
    const unsigned char *npub,
    const unsigned char *k);

int crypto_aead_decrypt(
    unsigned char *m, unsigned long long *mlen,
    unsigned char *nsec,
    const unsigned char *c, unsigned long long clen,
    const unsigned char *ad, unsigned long long adlen,
    const unsigned char *npub,
    const unsigned char *k);

#endif /* CRYPTO_AEAD_H_ */
