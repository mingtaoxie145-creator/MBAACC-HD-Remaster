/* Fingerprint the drawn rows of the first mip. Skip non-content pitch and power-of-two padding. */
#ifndef MBA_TEXTURE_ID_H
#define MBA_TEXTURE_ID_H
#include <stdint.h>
static unsigned pow2dim(unsigned v) {
    unsigned n = 1;
    while (n < v && n < 32768)
        n *= 2;
    return n;
}
static int scanlines(D3DFORMAT fmt, UINT width, UINT height, UINT *r, UINT *bytes) {
    switch (fmt) {
    case D3DFMT_A8R8G8B8:
    case D3DFMT_X8R8G8B8:
        *r = height;
        *bytes = width * 4;
        return 1;
    case D3DFMT_DXT2:
    case D3DFMT_DXT3:
    case D3DFMT_DXT4:
    case D3DFMT_DXT5:
        *r = (height + 3u) / 4;
        *bytes = ((width + 3u) / 4) * 16;
        return 1;
    case D3DFMT_DXT1:
        *r = (height + 3u) / 4;
        *bytes = ((width + 3u) / 4) * 8;
        return 1;
    default:
        return 0;
    }
}
/* Non-cryptographic pixel lookup key, verified against a full candidate set at build time. */
static uint64_t fingerprint(const D3DLOCKED_RECT *lock, UINT rows, UINT bytes) {
    uint64_t h = 14695981039346656037ULL;
    uint32_t a = 0x9e3779b1, b = 0x41c64e6d;
    if (!lock || !lock->pBits || lock->Pitch < (int)bytes)
        return 0;
    for (UINT y = 0; y < rows; y++) {
        const BYTE *p = (const BYTE *)lock->pBits + y * lock->Pitch;
        for (UINT x = 0; x < bytes; x += 4) {
            uint32_t u;
            memcpy(&u, p + x, 4);
            a = (a ^ u) * 0x01000193u;
            b = (b + u) * 0x85ebca6bu;
            b = (b << 15) | (b >> 17);
        }
        h = (h ^ (((uint64_t)a << 32) | b)) * 1099511628211ULL;
    }
    return h ? h : 1;
}
#endif
