/* MBAACC HD 2.0.1 - bounded, read-only D3D9 texture streaming. */
#include <stdarg.h>
#include <emmintrin.h>
#define UNIT_MB 1048576u
#define ART_VERSION 3u
#define ENTRY_LIMIT 8192u
#define TOTAL_BUCKETS 256
#define INVALID_SLOT 0xffffffffu
#define NOMATCH 0u

#pragma pack(push, 1)
typedef struct {
    char magic[8];
    uint32_t version, count, stride, check, bytes, compression;
} ArtHeader;
typedef struct {
    uint32_t format;
    uint16_t width, height, w, h, drawW, drawH, gpuW, gpuH;
    uint64_t full, crop;
    uint32_t offset, packed, crc, flags, index;
    char label[72];
} ArtEntry;
#pragma pack(pop)
_Static_assert(sizeof(ArtEntry) == 128, "Incorrect MBAACC HD table size");
_Static_assert(sizeof(ArtHeader) == 32, "Incorrect MBAACC HD header size");
typedef struct {
    uint32_t used, bytes, nextTry;
    IDirect3DTexture9 *tex;
    unsigned char ever;
} Loaded;
typedef struct {
    uint32_t fmt;
    uint16_t w, h, lo, hi;
    uint16_t cw[12], ch[12], n;
} Bucket;
typedef struct {
    DWORD origMin, origMag;
    BOOL active, willFilter;
} Filter;
typedef struct {
    HANDLE file;
    FILE *log;
    ArtHeader head;
    ArtEntry *rows;
    Loaded *cache;
    unsigned groupCount;
    Bucket groups[TOTAL_BUCKETS];
    uint32_t crcTable[256];
    uint32_t limit, mem, peak, drawCount, loadCount, hits, misses, failed, evicted, highWater;
    uint32_t maxW, maxH;
    int logLevel;
    BOOL linear;
    Filter filters[16];
    DECOMPRESSOR_HANDLE decoder;
    BYTE *scratch, *packed;
    uint32_t rawCap, packedCap;
    uint32_t lastLoad;
    BOOL canDynamic;
    DWORD start;
} Art;

static void note(Art *a, const char *fmt, ...) {
    if (!a || !a->log)
        return;
    va_list args;
    va_start(args, fmt);
    vfprintf(a->log, fmt, args);
    va_end(args);
    fputc('\n', a->log);
    fflush(a->log);
}
static void init_crc(Art *a) {
    for (uint32_t i = 0; i < 256; i++) {
        uint32_t t = i;
        for (int j = 0; j < 8; j++)
            t = (t >> 1) ^ ((t & 1) ? 0xedb88320u : 0);
        a->crcTable[i] = t;
    }
}
static uint32_t crc_bytes(const Art *a, const void *ptr, size_t n) {
    const BYTE *p = (const BYTE *)ptr;
    uint32_t c = 0xffffffffu;
    while (n--)
        c = a->crcTable[(c ^ *p++) & 255] ^ (c >> 8);
    return ~c;
}
static BOOL get_data(HANDLE file, uint32_t offset, void *out, DWORD n) {
    DWORD got = 0;
    LARGE_INTEGER off;
    off.QuadPart = offset;
    return SetFilePointerEx(file, off, NULL, FILE_BEGIN) && ReadFile(file, out, n, &got, NULL) && got == n;
}
static BOOL pack_index(Art *a) {
    LARGE_INTEGER len;
    if (!GetFileSizeEx(a->file, &len) || len.QuadPart < 32 || len.QuadPart > 0x7fffffff)
        return FALSE;
    ArtHeader *h = &a->head;
    if (!get_data(a->file, 0, h, sizeof(*h)))
        return FALSE;
    if (memcmp(h->magic, "MBAHD03\0", 8) || h->version != ART_VERSION || h->count == 0 ||
        h->count > ENTRY_LIMIT || h->stride != sizeof(ArtEntry) || h->bytes != len.LowPart ||
        h->compression != COMPRESS_ALGORITHM_XPRESS_HUFF)
        return FALSE;
    uint32_t length = h->count * h->stride;
    a->rows = (ArtEntry *)malloc(length);
    a->cache = (Loaded *)calloc(h->count, sizeof(Loaded));
    if (!a->rows || !a->cache || !get_data(a->file, sizeof(*h), a->rows, length) ||
        crc_bytes(a, a->rows, length) != h->check)
        return FALSE;
    Bucket *b = NULL;
    for (uint32_t i = 0; i < h->count; i++) {
        ArtEntry *e = &a->rows[i];
        if (!e->full || !e->crop || e->index != i || e->label[71] || e->packed == 0 ||
            e->packed > 20u * UNIT_MB || e->offset < length + sizeof(*h) || e->offset >= h->bytes ||
            e->packed > h->bytes - e->offset || !e->w || !e->h || e->w > 2048 || e->h > 2048 ||
            pow2dim(e->w) != e->width || pow2dim(e->h) != e->height || e->gpuW > 4096 || e->gpuH > 4096 ||
            e->drawW < e->w || e->drawH < e->h || e->drawW > e->gpuW || e->drawH > e->gpuH ||
            (uint32_t)e->gpuW * e->gpuH > 6144u * 1024u || e->drawW * e->h != e->drawH * e->w ||
            abs(e->drawW * e->width - e->w * e->gpuW) > e->width ||
            abs(e->drawH * e->height - e->h * e->gpuH) > e->height)
            return FALSE;
        if (!b || b->fmt != e->format || b->w != e->width || b->h != e->height) {
            if (a->groupCount >= TOTAL_BUCKETS)
                return FALSE;
            b = &a->groups[a->groupCount++];
            b->fmt = e->format;
            b->w = e->width;
            b->h = e->height;
            b->lo = i;
        } else if (a->rows[i - 1].full >= e->full)
            return FALSE;
        b->hi = i + 1;
        if (e->w != b->w || e->h != b->h) {
            unsigned j;
            for (j = 0; j < b->n; j++)
                if (b->cw[j] == e->w && b->ch[j] == e->h)
                    break;
            if (j == b->n) {
                if (j >= 12)
                    return FALSE;
                b->cw[j] = e->w;
                b->ch[j] = e->h;
                b->n++;
            }
        }
    }
    return TRUE;
}
static void scratch_clear(Art *a) {
    free(a->scratch);
    free(a->packed);
    a->scratch = a->packed = NULL;
    a->rawCap = a->packedCap = 0;
}
static void forget(Art *a, Loaded *s) {
    if (s->tex) {
        IDirect3DTexture9_Release(s->tex);
        s->tex = NULL;
        a->mem -= s->bytes;
        s->bytes = 0;
    }
}
static void art_flush(Device *d) {
    Art *a = d->art;
    if (!a)
        return;
    if (a->cache)
        for (unsigned i = 0; i < a->head.count; i++) {
            forget(a, &a->cache[i]);
            a->cache[i].nextTry = 0;
        }
    ZeroMemory(a->filters, sizeof(a->filters));
    scratch_clear(a);
}
static void art_close(Device *d) {
    Art *a = d->art;
    if (!a)
        return;
    if (a->log) {
        note(a, "exit frames=%u textures=%u uploads=%u draws=%u failed=%u peakMiB=%.1f", d->frame, a->hits,
             a->loadCount, a->drawCount, a->failed, a->peak / (double)UNIT_MB);
        fclose(a->log);
    }
    if (a->file != INVALID_HANDLE_VALUE)
        CloseHandle(a->file);
    if (a->decoder)
        CloseDecompressor(a->decoder);
    free(a->rows);
    free(a->cache);
    free(a);
    d->art = NULL;
}
static BOOL makepath(WCHAR *path, const WCHAR *suffix) {
    DWORD n = GetModuleFileNameW(NULL, path, MAX_PATH);
    if (!n || n >= MAX_PATH)
        return FALSE;
    while (n && path[n - 1] != L'\\')
        --n;
    if (!n || n + (DWORD)lstrlenW(suffix) >= MAX_PATH)
        return FALSE;
    lstrcpyW(path + n, suffix);
    return TRUE;
}
static void art_reset(Device *d, D3DPRESENT_PARAMETERS *pp) {
    Art *a = d->art;
    note(a, "display %ux%u windowed=%d", pp->BackBufferWidth, pp->BackBufferHeight, (int)pp->Windowed);
}
static int art_open(Device *d, D3DPRESENT_PARAMETERS *pp) {
    WCHAR path[MAX_PATH + 4];
    if (!makepath(path, L"MBAACC_HD\\settings.ini") || !GetPrivateProfileIntW(L"HD", L"Enabled", 1, path))
        return 0;
    Art *a = calloc(1, sizeof(*a));
    if (!a)
        return 0;
    d->art = a;
    a->file = INVALID_HANDLE_VALUE;
    a->logLevel = GetPrivateProfileIntW(L"HD", L"Log", 1, path);
    a->linear = GetPrivateProfileIntW(L"HD", L"Smooth", 1, path) != 0;
    UINT mb = GetPrivateProfileIntW(L"HD", L"CacheMB", 160, path);
    if (mb > 320)
        mb = 320;
    if (mb < 48)
        mb = 48;
    a->limit = mb * UNIT_MB;
    if (a->logLevel && makepath(path, L"MBAACC_HD\\display.log"))
        a->log = _wfopen(path, L"wb");
    if (!makepath(path, L"MBAACC_HD\\artwork.mbh"))
        goto bad;
    a->file = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING,
                          FILE_ATTRIBUTE_NORMAL | FILE_FLAG_RANDOM_ACCESS, NULL);
    DWORD openError = a->file == INVALID_HANDLE_VALUE ? GetLastError() : ERROR_SUCCESS;
    init_crc(a); // also used by the optional video reader
    if (a->file != INVALID_HANDLE_VALUE) {
        if (!pack_index(a) || !CreateDecompressor(COMPRESS_ALGORITHM_XPRESS_HUFF, NULL, &a->decoder))
            goto bad;
    } else if (openError == ERROR_FILE_NOT_FOUND || openError == ERROR_PATH_NOT_FOUND) {
        note(a, "No artwork.mbh supplied, rendering with original textures.");
    } else
        goto bad;
    D3DCAPS9 caps = {0};
    if (FAILED(IDirect3DDevice9_GetDeviceCaps(d->real, &caps)))
        goto bad;
    a->maxW = caps.MaxTextureWidth;
    a->maxH = caps.MaxTextureHeight;
    a->canDynamic = (caps.Caps2 & D3DCAPS2_DYNAMICTEXTURES) != 0;
    a->start = GetTickCount();
    note(a, "MBAACC HD v2.0.1 ready rows=%u cache=%uMiB smooth=%d GPUlimit=%ux%u dynamic=%d", a->head.count, mb,
         (int)a->linear, a->maxW, a->maxH, (int)a->canDynamic);
    art_reset(d, pp);
    return 1;
bad:
    note(a, "HD unavailable: unreadable/invalid artwork or graphics support, using the game's own textures.");
    art_close(d);
    return 0;
}
static uint32_t find_key(const Art *a, const Bucket *b, uint64_t key) {
    unsigned l = b->lo, h = b->hi;
    while (l < h) {
        unsigned m = l + (h - l) / 2;
        if (a->rows[m].full < key)
            l = m + 1;
        else
            h = m;
    }
    return l < b->hi && a->rows[l].full == key ? l + 1 : 0;
}
static uint32_t identify(Device *d, IDirect3DBaseTexture9 *base) {
    Art *a = d->art;
    if (IDirect3DBaseTexture9_GetType(base) != D3DRTYPE_TEXTURE)
        return 0;
    IDirect3DTexture9 *t = (IDirect3DTexture9 *)base;
    D3DSURFACE_DESC s = {0};
    if (FAILED(IDirect3DTexture9_GetLevelDesc(t, 0, &s)) || s.Usage || s.Pool != D3DPOOL_MANAGED)
        return 0;
    const Bucket *b = NULL;
    for (unsigned g = 0; g < a->groupCount; g++) {
        const Bucket *v = &a->groups[g];
        if (v->fmt == (uint32_t)s.Format && v->w == s.Width && v->h == s.Height) {
            b = v;
            break;
        }
    }
    if (!b)
        return 0;
    UINT lines, bytes;
    if (!scanlines(s.Format, s.Width, s.Height, &lines, &bytes))
        return 0;
    D3DLOCKED_RECT l = {0};
    if (FAILED(IDirect3DTexture9_LockRect(t, 0, &l, NULL, D3DLOCK_READONLY)))
        return INVALID_SLOT;
    uint64_t full = fingerprint(&l, lines, bytes);
    uint32_t key = find_key(a, b, full);
    /* Some driver versions leave padding undefined. Try only the authored rectangle. */
    if (!key)
        for (unsigned j = 0; j < b->n && !key; j++) {
            if (!scanlines(s.Format, b->cw[j], b->ch[j], &lines, &bytes))
                break;
            uint64_t crop = fingerprint(&l, lines, bytes);
            for (unsigned i = b->lo; i < b->hi; i++) {
                const ArtEntry *e = &a->rows[i];
                if (e->w == b->cw[j] && e->h == b->ch[j] && e->crop == crop) {
                    key = i + 1;
                    break;
                }
            }
        }
    IDirect3DTexture9_UnlockRect(t, 0);
    if (!key) {
        a->misses++;
        if (a->logLevel >= 2 && a->misses < 220)
            note(a, "unlisted %ux%u fmt=%u %016llx", s.Width, s.Height, (unsigned)s.Format,
                 (unsigned long long)full);
    }
    return key;
}
static void trim(Art *a, uint32_t need, uint32_t frame) {
    while (a->mem + need > a->limit) {
        Loaded *victim = NULL;
        uint32_t oldest = 0;
        for (unsigned i = 0; i < a->head.count; i++) {
            Loaded *s = &a->cache[i];
            if (!s->tex)
                continue;
            unsigned age = frame - s->used;
            if (age > oldest) {
                victim = s;
                oldest = age;
            }
        }
        if (!victim)
            break;
        forget(a, victim);
        a->evicted++;
    }
}
static BOOL have_bytes(BYTE **p, uint32_t *cap, uint32_t need) {
    if (need <= *cap)
        return TRUE;
    free(*p);
    *p = malloc(need);
    *cap = *p ? need : 0;
    return *p != NULL;
}
static inline void restore_up(BYTE *out, const BYTE *src, const BYTE *above, uint32_t bytes) {
    unsigned i = 0;
    for (; i + 16 <= bytes; i += 16) {
        __m128i current = _mm_loadu_si128((const __m128i *)(src + i));
        __m128i prev = _mm_loadu_si128((const __m128i *)(above + i));
        _mm_storeu_si128((__m128i *)(out + i), _mm_add_epi8(current, prev));
    }
    for (; i < bytes; i++)
        out[i] = (BYTE)(src[i] + above[i]);
}
static BOOL decompress_image(Art *a, const ArtEntry *e) {
    unsigned stride = e->drawW * 4u;
    unsigned raw = stride * e->drawH;
    if (!have_bytes(&a->packed, &a->packedCap, e->packed) || !have_bytes(&a->scratch, &a->rawCap, raw))
        return FALSE;
    if (!get_data(a->file, e->offset, a->packed, e->packed) || crc_bytes(a, a->packed, e->packed) != e->crc)
        return FALSE;
    SIZE_T n = 0;
    if (!Decompress(a->decoder, a->packed, e->packed, a->scratch, raw, &n) || n != raw)
        return FALSE;
    BYTE *p = a->scratch + stride;
    for (unsigned y = 1; y < e->drawH; y++, p += stride)
        restore_up(p, p, p - stride, stride);
    return TRUE;
}
static HRESULT new_texture(Art *a, IDirect3DDevice9 *device, const ArtEntry *e, BOOL dyn,
                           IDirect3DTexture9 **out) {
    IDirect3DTexture9 *tex = NULL;
    HRESULT hr =
        IDirect3DDevice9_CreateTexture(device, e->gpuW, e->gpuH, 1, dyn ? D3DUSAGE_DYNAMIC : 0, D3DFMT_A8R8G8B8,
                                       dyn ? D3DPOOL_DEFAULT : D3DPOOL_MANAGED, &tex, NULL);
    if (FAILED(hr) || !tex)
        return FAILED(hr) ? hr : E_FAIL;
    D3DLOCKED_RECT l = {0};
    hr = IDirect3DTexture9_LockRect(tex, 0, &l, NULL, dyn ? D3DLOCK_DISCARD : 0);
    if (FAILED(hr)) {
        IDirect3DTexture9_Release(tex);
        return hr;
    }
    unsigned bytes = e->drawW * 4;
    if (l.Pitch < (int)e->gpuW * 4) {
        IDirect3DTexture9_UnlockRect(tex, 0);
        IDirect3DTexture9_Release(tex);
        return E_FAIL;
    }
    for (unsigned y = 0; y < e->gpuH; y++) {
        BYTE *dst = (BYTE *)l.pBits + y * l.Pitch;
        if (y < e->drawH) {
            const BYTE *src = a->scratch + y * bytes;
            memcpy(dst, src, bytes);
            if (e->gpuW > e->drawW) {
                memset(dst + bytes, 0, (e->gpuW - e->drawW) * 4u);
                memcpy(dst + bytes, src + bytes - 4, 4);
            }
        } else if (y == e->drawH) {
            const BYTE *src = a->scratch + (e->drawH - 1u) * bytes;
            memcpy(dst, src, bytes);
            if (e->gpuW > e->drawW) {
                memset(dst + bytes, 0, (e->gpuW - e->drawW) * 4u);
                memcpy(dst + bytes, src + bytes - 4, 4);
            }
        } else
            memset(dst, 0, e->gpuW * 4u);
    }
    hr = IDirect3DTexture9_UnlockRect(tex, 0);
    if (FAILED(hr)) {
        IDirect3DTexture9_Release(tex);
        return hr;
    }
    *out = tex;
    return D3D_OK;
}
static BOOL stream(Device *d, const ArtEntry *e, Loaded *s) {
    Art *a = d->art;
    uint32_t cost = (uint32_t)e->gpuW * e->gpuH * 4u;
    if (e->gpuW > a->maxW || e->gpuH > a->maxH || s->nextTry > d->frame)
        return FALSE;
    trim(a, cost, d->frame);
    if (a->mem + cost > a->limit)
        return FALSE;
    a->lastLoad = d->frame;
    if (!decompress_image(a, e)) {
        if (a->failed++ < 16)
            note(a, "Bad block %u %s, using original", e->index, e->label);
        s->nextTry = INVALID_SLOT;
        return FALSE;
    }
    HRESULT hr = a->canDynamic ? new_texture(a, d->real, e, TRUE, &s->tex) : E_FAIL;
    if (FAILED(hr))
        hr = new_texture(a, d->real, e, FALSE, &s->tex);
    if (FAILED(hr)) {
        if (a->failed++ < 16)
            note(a, "Graphics allocation failed for %s 0x%08x, using original", e->label, (unsigned)hr);
        s->nextTry = d->frame + 300;
        return FALSE;
    }
    s->bytes = cost;
    a->mem += cost;
    if (a->mem > a->peak)
        a->peak = a->mem;
    a->loadCount++;
    if (!s->ever) {
        s->ever = 1;
        a->hits++;
        if (a->logLevel >= 2 || a->hits <= 16)
            note(a, "HD %04u %s %ux%u -> %ux%u frame=%u", e->index, e->label, e->w, e->h, e->drawW, e->drawH,
                 d->frame);
    }
    return TRUE;
}
static IDirect3DBaseTexture9 *art_draw(Device *d, DWORD stage, IDirect3DBaseTexture9 *base) {
    Art *a = d->art;
    if (!a->head.count)
        return NULL;
    uint32_t key = 0;
    DWORD length = sizeof(key);
    if (FAILED(IDirect3DBaseTexture9_GetPrivateData(base, &guid_art, &key, &length))) {
        key = identify(d, base);
        if (key == INVALID_SLOT)
            return NULL;
        IDirect3DBaseTexture9_SetPrivateData(base, &guid_art, &key, sizeof(key), 0);
    }
    if (!key || key > a->head.count)
        return NULL;
    Loaded *s = &a->cache[key - 1];
    const ArtEntry *e = &a->rows[key - 1];
    if (!s->tex && !stream(d, e, s))
        return NULL;
    s->used = d->frame;
    a->drawCount++;
    a->filters[stage].willFilter = a->linear && !(e->flags & 1u);
    return (IDirect3DBaseTexture9 *)s->tex;
}
static HRESULT art_sampler(Device *d, DWORD stage, D3DSAMPLERSTATETYPE t, DWORD val) {
    Art *a = d->art;
    if (stage < 16 && a->filters[stage].active && (t == D3DSAMP_MINFILTER || t == D3DSAMP_MAGFILTER)) {
        Filter *s = &a->filters[stage];
        if (t == D3DSAMP_MINFILTER)
            s->origMin = val;
        else
            s->origMag = val;
        if (val == D3DTEXF_POINT)
            val = D3DTEXF_LINEAR;
    }
    return IDirect3DDevice9_SetSamplerState(d->real, stage, t, val);
}
static void art_bound(Device *d, DWORD stage, BOOL use) {
    Art *a = d->art;
    Filter *s = &a->filters[stage];
    use = use && s->willFilter;
    if (s->active == use)
        return;
    if (use) {
        if (FAILED(IDirect3DDevice9_GetSamplerState(d->real, stage, D3DSAMP_MINFILTER, &s->origMin)) ||
            FAILED(IDirect3DDevice9_GetSamplerState(d->real, stage, D3DSAMP_MAGFILTER, &s->origMag)))
            return;
    }
    if (s->origMin == D3DTEXF_POINT)
        IDirect3DDevice9_SetSamplerState(d->real, stage, D3DSAMP_MINFILTER, use ? D3DTEXF_LINEAR : s->origMin);
    if (s->origMag == D3DTEXF_POINT)
        IDirect3DDevice9_SetSamplerState(d->real, stage, D3DSAMP_MAGFILTER, use ? D3DTEXF_LINEAR : s->origMag);
    s->active = use;
}
static void art_target(Device *d, DWORD idx, IDirect3DSurface9 *s) {
}
static void art_present(Device *d) {
    Art *a = d->art;
    if (d->frame - a->lastLoad == 240)
        scratch_clear(a);
    if (a->logLevel >= 2 && d->frame % 900u == 0)
        note(a,
             "frames=%u textures=%u uploads=%u evicted=%u draws=%u original=%u failed=%u resident=%.1fMiB "
             "peak=%.1fMiB",
             d->frame, a->hits, a->loadCount, a->evicted, a->drawCount, a->misses, a->failed,
             a->mem / (double)UNIT_MB, a->peak / (double)UNIT_MB);
}
