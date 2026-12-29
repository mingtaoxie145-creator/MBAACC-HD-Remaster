/* Opening movie enhancement. The game continues to own decoding, audio, timing and skip controls.
   Only display a frame when the texture's own luma samples match a local opening. */
#include <wincodec.h>
#include <math.h>
#include <process.h>
#define F_W 1920u
#define F_H 1440u
#define FCNT 5
static const char *const film_name[FCNT] = {"muji", "mbac", "mbaa", "ttl", "vs"};
#define DOTS 300
#define QUEUE_LEN 5
#define INVALID_FRAME (-1)

#pragma pack(push, 1)
typedef struct {
    char header[8];
    uint32_t count, w, h, stride, length, crc;
} ReelHeader;
typedef struct {
    uint32_t pos, size, crc;
    BYTE dots[DOTS];
} Shot;
#pragma pack(pop)
_Static_assert(sizeof(Shot) == 312, "Bad frame header");
typedef struct {
    HANDLE h;
    Shot *idx;
    int count;
} Reel;
typedef struct {
    int reel, idx;
    unsigned seq;
    BYTE *buf;
    BOOL busy, uploading;
} Decoded;
typedef struct {
    Reel file[FCNT];
    unsigned available;
    IDirect3DSurface9 *readback;
    IDirect3DTexture9 *target;
    DWORD lastTick, lastFrame, lastHit;
    IDirect3DBaseTexture9 *source;
    int known, at, loadedReel, loadedShot;
    unsigned attempts, matched, displayed, updates, miss;
    unsigned sampled[FCNT], sameSource;
    BYTE last[DOTS];
    BOOL hasLast;
    int lastPick;
    HANDLE wake, thread;
    volatile LONG quit;
    CRITICAL_SECTION lock;
    int requestedReel, requestedIdx;
    unsigned reqSeq;
    Decoded queue[QUEUE_LEN];
    Art *a;
    LONG decoded, bad;
} Film;
static const GUID hd_wic_class = {0xcacaf262, 0x9370, 0x4615, {0xa1, 0x3b, 0x9f, 0x55, 0x39, 0xda, 0x4c, 0x0a}};
static const GUID hd_wic_iface = {0xec5ec8a9, 0xc395, 0x4314, {0x9c, 0x77, 0x54, 0xd7, 0xa9, 0x35, 0xff, 0x70}};
static const GUID hd_fmt_bgra = {0x6fddc324, 0x4e03, 0x4bfe, {0xb1, 0x85, 0x3d, 0x77, 0x76, 0x8d, 0xc9, 0x0f}};
static BOOL film_file(Art *a, Reel *r, const WCHAR *rel, int n) {
    WCHAR path[MAX_PATH + 4];
    if (!makepath(path, rel))
        return FALSE;
    HANDLE h = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING,
                           FILE_ATTRIBUTE_NORMAL | FILE_FLAG_SEQUENTIAL_SCAN, NULL);
    if (h == INVALID_HANDLE_VALUE)
        return FALSE;
    ReelHeader header = {0};
    LARGE_INTEGER size;
    Shot *p = NULL;
    if (!GetFileSizeEx(h, &size) || size.QuadPart < 32 || size.QuadPart >= 0x80000000LL ||
        !get_data(h, 0, &header, 32) || memcmp(header.header, "MBOP01\0\0", 8) || header.count != (unsigned)n ||
        header.w != F_W || header.h != F_H || header.length != size.LowPart || header.stride != sizeof(Shot))
        goto fail;
    uint32_t bytes = n * sizeof(Shot);
    p = malloc(bytes);
    if (!p || !get_data(h, 32, p, bytes) || crc_bytes(a, p, bytes) != header.crc)
        goto fail;
    for (int i = 0; i < n; i++)
        if (!p[i].size || p[i].size > 8 * UNIT_MB || p[i].pos < 32 + bytes || p[i].pos >= size.LowPart ||
            p[i].size > size.LowPart - p[i].pos)
            goto fail;
    r->h = h;
    r->idx = p;
    r->count = n;
    return TRUE;
fail:
    CloseHandle(h);
    free(p);
    return FALSE;
}
static BOOL film_decode(IWICImagingFactory *fac, BYTE *buf, UINT bytes, BYTE *out) {
    IWICStream *stream = NULL;
    IWICBitmapDecoder *decoder = NULL;
    IWICBitmapFrameDecode *frame = NULL;
    IWICFormatConverter *conv = NULL;
    UINT w = 0, h = 0;
    BOOL ok = FALSE;
    if (FAILED(IWICImagingFactory_CreateStream(fac, &stream)) ||
        FAILED(IWICStream_InitializeFromMemory(stream, buf, bytes)) ||
        FAILED(IWICImagingFactory_CreateDecoderFromStream(fac, (IStream *)stream, NULL,
                                                          WICDecodeMetadataCacheOnDemand, &decoder)) ||
        FAILED(IWICBitmapDecoder_GetFrame(decoder, 0, &frame)) ||
        FAILED(IWICBitmapFrameDecode_GetSize(frame, &w, &h)) || w != F_W || h != F_H ||
        FAILED(IWICImagingFactory_CreateFormatConverter(fac, &conv)) ||
        FAILED(IWICFormatConverter_Initialize(conv, (IWICBitmapSource *)frame, &hd_fmt_bgra,
                                              WICBitmapDitherTypeNone, NULL, 0, WICBitmapPaletteTypeCustom)))
        goto done;
    ok = SUCCEEDED(IWICFormatConverter_CopyPixels(conv, NULL, F_W * 4, F_W * F_H * 4, out));
done:
    if (conv)
        IWICFormatConverter_Release(conv);
    if (frame)
        IWICBitmapFrameDecode_Release(frame);
    if (decoder)
        IWICBitmapDecoder_Release(decoder);
    if (stream)
        IWICStream_Release(stream);
    return ok;
}
static BOOL shot_same(Film *f, int r, int a, int b) {
    return a == b || (a >= 0 && b >= 0 && f->file[r].idx[a].pos == f->file[r].idx[b].pos);
}
static unsigned __stdcall film_worker(void *arg) {
    Film *f = arg;
    IWICImagingFactory *fac = NULL;
    HRESULT hr = CoInitializeEx(NULL, COINIT_MULTITHREADED);
    if (FAILED(hr))
        return 1;
    BYTE *block = NULL;
    uint32_t cap = 0;
    if (FAILED(CoCreateInstance(&hd_wic_class, NULL, CLSCTX_INPROC_SERVER, &hd_wic_iface, (void **)&fac))) {
        InterlockedIncrement(&f->bad);
        goto done;
    }
    unsigned seen = 0;
    while (!InterlockedCompareExchange(&f->quit, 0, 0)) {
        WaitForSingleObject(f->wake, 500);
        if (InterlockedCompareExchange(&f->quit, 0, 0))
            break;
        EnterCriticalSection(&f->lock);
        int r = f->requestedReel, idx = f->requestedIdx;
        unsigned seq = f->reqSeq;
        LeaveCriticalSection(&f->lock);
        if (seen == seq || r < 0 || idx < 0)
            continue;
        seen = seq;
        for (int j = idx; j < idx + QUEUE_LEN - 1 && j < f->file[r].count; j++) {
            EnterCriticalSection(&f->lock);
            if (f->quit || f->requestedReel != r || f->requestedIdx > j + 1 || f->requestedIdx < idx - 1) {
                LeaveCriticalSection(&f->lock);
                break;
            }
            Decoded *slot = NULL;
            BOOL found = FALSE;
            for (unsigned k = 0; k < QUEUE_LEN; k++) {
                Decoded *s = &f->queue[k];
                if ((!s->busy || s->uploading) && s->reel == r && shot_same(f, r, j, s->idx)) {
                    found = TRUE;
                    s->seq = seq;
                    break;
                }
                if (!s->busy && (!slot || s->seq < slot->seq))
                    slot = s;
            }
            if (found || !slot) {
                LeaveCriticalSection(&f->lock);
                continue;
            }
            slot->busy = TRUE;
            LeaveCriticalSection(&f->lock);
            Shot *m = &f->file[r].idx[j];
            if (!slot->buf)
                slot->buf = malloc(F_W * F_H * 4u);
            BOOL ok = slot->buf && have_bytes(&block, &cap, m->size) &&
                      get_data(f->file[r].h, m->pos, block, m->size) &&
                      crc_bytes(f->a, block, m->size) == m->crc && film_decode(fac, block, m->size, slot->buf);
            if (ok)
                InterlockedIncrement(&f->decoded);
            else
                InterlockedIncrement(&f->bad);
            EnterCriticalSection(&f->lock);
            slot->reel = ok ? r : -1;
            slot->idx = ok ? j : -1;
            slot->busy = FALSE;
            slot->seq = seq;
            LeaveCriticalSection(&f->lock);
            if (!ok)
                break;
        }
    }
done:
    free(block);
    if (fac)
        IWICImagingFactory_Release(fac);
    CoUninitialize();
    return 0;
}
static void film_release_gpu(Film *f) {
    if (f->target)
        IDirect3DTexture9_Release(f->target);
    if (f->readback)
        IDirect3DSurface9_Release(f->readback);
    f->target = NULL;
    f->readback = NULL;
    f->loadedReel = -1;
    f->loadedShot = -1;
}
static void film_stop(Film *f) {
    if (!f)
        return;
    if (f->thread) {
        InterlockedExchange(&f->quit, 1);
        SetEvent(f->wake);
        WaitForSingleObject(f->thread, INFINITE);
        CloseHandle(f->thread);
    }
    if (f->wake)
        CloseHandle(f->wake);
    note(f->a, "movie close sampled=%u matching=%u shown=%u uploads=%u decoded=%ld errors=%ld", f->attempts,
         f->matched, f->displayed, f->updates, f->decoded, f->bad);
    film_release_gpu(f);
    for (int j = 0; j < QUEUE_LEN; j++)
        free(f->queue[j].buf);
    for (int j = 0; j < FCNT; j++) {
        if (f->file[j].h)
            CloseHandle(f->file[j].h);
        free(f->file[j].idx);
    }
    DeleteCriticalSection(&f->lock);
    free(f);
}
static Film *film_start(Art *a) {
    Film *f = calloc(1, sizeof(Film));
    if (!f)
        return NULL;
    InitializeCriticalSection(&f->lock);
    f->a = a;
    f->known = -1;
    f->at = -1;
    f->loadedReel = f->loadedShot = f->requestedReel = f->requestedIdx = -1;
    for (unsigned j = 0; j < QUEUE_LEN; j++)
        f->queue[j].reel = f->queue[j].idx = -1;
    f->available = film_file(a, &f->file[0], L"MBAACC_HD\\muji.mbv", 2592) +
                   film_file(a, &f->file[1], L"MBAACC_HD\\mbac.mbv", 1050) +
                   film_file(a, &f->file[2], L"MBAACC_HD\\mbaa.mbv", 1951) +
                   film_file(a, &f->file[3], L"MBAACC_HD\\ttl.mbv", 420) +
                   film_file(a, &f->file[4], L"MBAACC_HD\\vs.mbv", 300);
    if (!f->available || !(f->wake = CreateEventW(NULL, FALSE, FALSE, NULL))) {
        film_stop(f);
        return NULL;
    }
    f->thread = (HANDLE)_beginthreadex(NULL, 0, film_worker, f, 0, NULL);
    if (!f->thread) {
        film_stop(f);
        return NULL;
    }
    note(a, "movie ready streams=%u 1920x1440 sync=source", f->available);
    return f;
}
static unsigned film_cost(const BYTE *a, const BYTE *b) {
    __m128i sums = _mm_setzero_si128();
    for (int x = 0; x < 288; x += 16) {
        __m128i u = _mm_loadu_si128((const __m128i *)(a + x)), v = _mm_loadu_si128((const __m128i *)(b + x));
        sums = _mm_add_epi32(sums, _mm_sad_epu8(u, v));
    }
    unsigned diff = (unsigned)_mm_cvtsi128_si32(sums) + (unsigned)_mm_cvtsi128_si32(_mm_srli_si128(sums, 8));
    for (int x = 288; x < DOTS; x++)
        diff += abs(a[x] - b[x]);
    return diff;
}
static int film_match(Film *f, const BYTE *dots, DWORD now) {
    if (f->hasLast && !memcmp(dots, f->last, DOTS))
        return f->lastPick;
    memcpy(f->last, dots, DOTS);
    f->hasLast = TRUE;
    f->lastPick = -1;
    unsigned lo = 255, hi = 0, luma = 0;
    for (int i = 0; i < DOTS; i++) {
        unsigned q = dots[i];
        luma += q;
        if (q < lo)
            lo = q;
        if (q > hi)
            hi = q;
    }
    if (hi - lo < 9)
        return -1;
    int r = -1, idx = -1;
    unsigned best = DOTS * 6, age = now - f->lastTick;
    if (f->known >= 0 && age < 600) {
        Reel *reel = &f->file[f->known];
        int expect = f->at + (int)((age * 30u + 500) / 1000);
        int begin = expect - 4, end = expect + 7;
        if (begin < 0)
            begin = 0;
        if (end > reel->count)
            end = reel->count;
        if (begin < f->at - 1)
            begin = f->at - 1;
        for (int k = begin; k < end; k++) {
            unsigned cost = film_cost(dots, reel->idx[k].dots) + abs(k - expect) * 14u;
            if (cost < best) {
                r = f->known;
                idx = k;
                best = cost;
            }
        }
    }
    BOOL reacquire = r < 0;
    if (reacquire) {
        if (hi - lo < 18)
            return -1;
        best = DOTS * 4;
        for (int j = 0; j < FCNT; j++)
            for (int k = 0; k < f->file[j].count; k++) {
                unsigned cost = film_cost(dots, f->file[j].idx[k].dots);
                if (cost < best) {
                    r = j;
                    idx = k;
                    best = cost;
                }
            }
    }
    if (r < 0)
        return -1;
    /* A nearly black frame must not claim another movie's fade, title or menu.
       Accept only if the candidate beats the texture's own flat-colour baseline. */
    unsigned residual = film_cost(dots, f->file[r].idx[idx].dots);
    int avg = (int)((luma + DOTS / 2) / DOTS);
    unsigned spread = 0;
    const BYTE *ref = f->file[r].idx[idx].dots;
    unsigned refMin = 255, refMax = 0;
    for (int i = 0; i < DOTS; i++) {
        spread += (unsigned)abs((int)dots[i] - avg);
        if (ref[i] < refMin)
            refMin = ref[i];
        if (ref[i] > refMax)
            refMax = ref[i];
    }
    if (refMax - refMin < 8 || (reacquire && (spread < DOTS * 4 || residual * 3u > spread)) ||
        (!reacquire && residual * 2u > spread + DOTS))
        return -1;
    f->known = r;
    f->at = idx;
    f->lastTick = now;
    f->lastPick = idx;
    return idx;
}
static void film_request(Film *f, int r, int idx) {
    EnterCriticalSection(&f->lock);
    if (f->requestedReel != r || f->requestedIdx != idx) {
        f->requestedReel = r;
        f->requestedIdx = idx;
        f->reqSeq++;
        SetEvent(f->wake);
    }
    LeaveCriticalSection(&f->lock);
}
static BOOL film_upload(Film *f, Device *d, int r, int idx) {
    if (f->target && f->loadedReel == r && shot_same(f, r, f->loadedShot, idx))
        return TRUE;
    film_request(f, r, idx);
    Decoded *s = NULL;
    EnterCriticalSection(&f->lock);
    for (unsigned j = 0; j < QUEUE_LEN; j++) {
        Decoded *q = &f->queue[j];
        if (!q->busy && q->reel == r && shot_same(f, r, q->idx, idx)) {
            s = q;
            q->busy = q->uploading = TRUE;
            break;
        }
    }
    LeaveCriticalSection(&f->lock);
    if (!s)
        return FALSE;
    BOOL ok = FALSE;
    if (!f->target)
        IDirect3DDevice9_CreateTexture(d->real, F_W, F_H, 1, D3DUSAGE_DYNAMIC, D3DFMT_X8R8G8B8, D3DPOOL_DEFAULT,
                                       &f->target, NULL);
    D3DLOCKED_RECT l = {0};
    if (f->target && SUCCEEDED(IDirect3DTexture9_LockRect(f->target, 0, &l, NULL, D3DLOCK_DISCARD))) {
        if (l.Pitch == F_W * 4u)
            memcpy(l.pBits, s->buf, F_W * F_H * 4);
        else if (l.Pitch >= (int)(F_W * 4u))
            for (unsigned y = 0; y < F_H; y++)
                memcpy((BYTE *)l.pBits + y * l.Pitch, s->buf + y * F_W * 4u, F_W * 4u);
        ok = SUCCEEDED(IDirect3DTexture9_UnlockRect(f->target, 0)) && l.Pitch >= (int)(F_W * 4u);
    }
    EnterCriticalSection(&f->lock);
    s->busy = s->uploading = FALSE;
    LeaveCriticalSection(&f->lock);
    if (ok) {
        f->loadedReel = r;
        f->loadedShot = idx;
        f->updates++;
    }
    return ok;
}
static IDirect3DBaseTexture9 *film_choose(Device *d, Film *f, IDirect3DBaseTexture9 *src) {
    if (!f || !src)
        return NULL;
    if (src != f->source || d->frame - f->lastFrame > 6) {
        f->source = src;
        f->known = f->at = -1;
        f->hasLast = FALSE;
        f->sameSource = 0;
        f->miss = 0;
    }
    f->lastFrame = d->frame;
    f->sameSource++;
    // Unrelated textures stay untouched and are sampled only infrequently.
    if (f->miss > 20 && f->sameSource % (f->sameSource < 240 ? 3u : 20u) != 0)
        return NULL;
    if (!f->readback && FAILED(IDirect3DDevice9_CreateOffscreenPlainSurface(
                            d->real, 1024, 512, D3DFMT_X8R8G8B8, D3DPOOL_SYSTEMMEM, &f->readback, NULL)))
        return NULL;
    IDirect3DSurface9 *surface = NULL;
    if (FAILED(IDirect3DTexture9_GetSurfaceLevel((IDirect3DTexture9 *)src, 0, &surface)))
        return NULL;
    HRESULT hr = IDirect3DDevice9_GetRenderTargetData(d->real, surface, f->readback);
    IDirect3DSurface9_Release(surface);
    if (FAILED(hr))
        return NULL;
    D3DLOCKED_RECT lr = {0};
    if (FAILED(IDirect3DSurface9_LockRect(f->readback, &lr, NULL, D3DLOCK_READONLY)))
        return NULL;
    BYTE dots[DOTS];
    int n = 0;
    for (int y = 16; y < 480; y += 32)
        for (int x = 16; x < 640; x += 32) {
            const BYTE *p = (const BYTE *)lr.pBits + y * lr.Pitch + x * 4;
            dots[n++] = (BYTE)((p[2] * 77u + p[1] * 150u + p[0] * 29u) >> 8);
        }
    IDirect3DSurface9_UnlockRect(f->readback);
    f->attempts++;
    int idx = film_match(f, dots, GetTickCount());
    int r = f->known;
    if (idx < 0 || r < 0) {
        f->miss++;
        return NULL;
    }
    f->miss = 0;
    f->matched++;
    f->lastHit = d->frame;
    if (!film_upload(f, d, r, idx))
        return NULL;
    if (!f->sampled[r]++)
        note(d->art, "movie HD %s frame=%d 1920x1440", film_name[r], idx);
    f->displayed++;
    if (f->a->logLevel >= 2 && f->displayed % 600 == 0)
        note(d->art, "movie idx=%d matched=%u shown=%u loaded=%u", idx, f->matched, f->displayed, f->updates);
    return (IDirect3DBaseTexture9 *)f->target;
}
/* Retire all working frames after the movie has ended. Only small file indices stay loaded. */
static void film_idle(Film *f, DWORD frame) {
    if (!f || !f->lastHit || frame - f->lastHit < 150)
        return;
    EnterCriticalSection(&f->lock);
    f->requestedReel = f->requestedIdx = -1;
    BOOL pending = FALSE;
    for (unsigned i = 0; i < QUEUE_LEN; i++) {
        Decoded *q = &f->queue[i];
        if (q->busy) {
            pending = TRUE;
            continue;
        }
        free(q->buf);
        q->buf = NULL;
        q->reel = q->idx = -1;
        q->seq = 0;
    }
    LeaveCriticalSection(&f->lock);
    if (!pending) {
        f->lastHit = 0;
        f->at = f->known = -1;
        f->hasLast = FALSE;
        film_release_gpu(f);
        if (f->a->logLevel >= 2)
            note(f->a, "movie idle shown=%u decoded=%ld errors=%ld", f->displayed, f->decoded, f->bad);
    }
}
