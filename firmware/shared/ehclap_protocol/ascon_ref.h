/*
 * Ascon-128 v1.2 -- internal permutation/state definitions.
 *
 * This is a line-for-line port of the public-domain (CC0) ascon-c
 * reference implementation's ascon.h + constants.h + round.h +
 * permutations.h + word.h (https://github.com/ascon/ascon-c, tag
 * v1.2.6.1, path crypto_aead/ascon128v12/ref), merged into one header and
 * with every identifier renamed with an ascon_/ASCON_ prefix so nothing
 * here can collide with Arduino/ESP-IDF globals -- the round constants,
 * rotation amounts, and state transitions are otherwise untouched.
 * ascon_ref.cpp's crypto_aead_encrypt()/crypto_aead_decrypt() (itself a
 * verbatim port of that repo's aead.c) is what actually uses these.
 *
 * Only included by ascon_ref.cpp -- experiment2_sender.ino only sees the
 * public crypto_aead_encrypt() declaration in crypto_aead.h.
 */
#ifndef ASCON_REF_H_
#define ASCON_REF_H_

#include <stdint.h>

typedef struct {
    uint64_t x[5];
} ascon_state_t;

#define ASCON_128_KEYBYTES  16
#define ASCON_128_RATE      8
#define ASCON_128_PA_ROUNDS 12
#define ASCON_128_PB_ROUNDS 6

#define ASCON_128_IV                                 \
    (((uint64_t)(ASCON_128_KEYBYTES * 8) << 56) |     \
     ((uint64_t)(ASCON_128_RATE * 8) << 48)     |     \
     ((uint64_t)(ASCON_128_PA_ROUNDS) << 40)    |     \
     ((uint64_t)(ASCON_128_PB_ROUNDS) << 32))

// -- byte <-> 64-bit word helpers (word.h) --
#define ASCON_GETBYTE(x, i) ((uint8_t)((uint64_t)(x) >> (56 - 8 * (i))))
#define ASCON_SETBYTE(b, i) ((uint64_t)(b) << (56 - 8 * (i)))
#define ASCON_PAD(i)        ASCON_SETBYTE(0x80, i)

static inline uint64_t ascon_loadbytes(const uint8_t *bytes, int n) {
    uint64_t x = 0;
    for (int i = 0; i < n; ++i) x |= ASCON_SETBYTE(bytes[i], i);
    return x;
}

static inline void ascon_storebytes(uint8_t *bytes, uint64_t x, int n) {
    for (int i = 0; i < n; ++i) bytes[i] = ASCON_GETBYTE(x, i);
}

static inline uint64_t ascon_clearbytes(uint64_t x, int n) {
    for (int i = 0; i < n; ++i) x &= ~ASCON_SETBYTE(0xff, i);
    return x;
}

// -- round function (round.h) --
static inline uint64_t ascon_ror(uint64_t x, int n) {
    return x >> n | x << (-n & 63);
}

static inline void ascon_round(ascon_state_t *s, uint8_t C) {
    ascon_state_t t;
    // addition of round constant
    s->x[2] ^= C;
    // substitution layer
    s->x[0] ^= s->x[4];
    s->x[4] ^= s->x[3];
    s->x[2] ^= s->x[1];
    // start of keccak s-box
    t.x[0] = s->x[0] ^ (~s->x[1] & s->x[2]);
    t.x[1] = s->x[1] ^ (~s->x[2] & s->x[3]);
    t.x[2] = s->x[2] ^ (~s->x[3] & s->x[4]);
    t.x[3] = s->x[3] ^ (~s->x[4] & s->x[0]);
    t.x[4] = s->x[4] ^ (~s->x[0] & s->x[1]);
    // end of keccak s-box
    t.x[1] ^= t.x[0];
    t.x[0] ^= t.x[4];
    t.x[3] ^= t.x[2];
    t.x[2] = ~t.x[2];
    // linear diffusion layer
    s->x[0] = t.x[0] ^ ascon_ror(t.x[0], 19) ^ ascon_ror(t.x[0], 28);
    s->x[1] = t.x[1] ^ ascon_ror(t.x[1], 61) ^ ascon_ror(t.x[1], 39);
    s->x[2] = t.x[2] ^ ascon_ror(t.x[2], 1)  ^ ascon_ror(t.x[2], 6);
    s->x[3] = t.x[3] ^ ascon_ror(t.x[3], 10) ^ ascon_ror(t.x[3], 17);
    s->x[4] = t.x[4] ^ ascon_ror(t.x[4], 7)  ^ ascon_ror(t.x[4], 41);
}

// -- permutations (permutations.h) --
static inline void ascon_p12(ascon_state_t *s) {
    ascon_round(s, 0xf0);
    ascon_round(s, 0xe1);
    ascon_round(s, 0xd2);
    ascon_round(s, 0xc3);
    ascon_round(s, 0xb4);
    ascon_round(s, 0xa5);
    ascon_round(s, 0x96);
    ascon_round(s, 0x87);
    ascon_round(s, 0x78);
    ascon_round(s, 0x69);
    ascon_round(s, 0x5a);
    ascon_round(s, 0x4b);
}

static inline void ascon_p6(ascon_state_t *s) {
    ascon_round(s, 0x96);
    ascon_round(s, 0x87);
    ascon_round(s, 0x78);
    ascon_round(s, 0x69);
    ascon_round(s, 0x5a);
    ascon_round(s, 0x4b);
}

#endif /* ASCON_REF_H_ */
