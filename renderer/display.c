/* MBAACC HD - local Windows D3D9 display adapter for this game's pre-rendered artwork.
   The application owns the original textures. Replacement artwork is used only to draw.
   It never edits game code, archives, save data, controller input or the Steam client. */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0602
#endif
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <d3d9.h>
#include <compressapi.h>
#include "texture_id.h"

static HMODULE system9;
static INIT_ONCE once9 = INIT_ONCE_STATIC_INIT;
static BOOL CALLBACK init9(PINIT_ONCE once, PVOID param, PVOID *ctx) {
    WCHAR s[MAX_PATH + 24];
    UINT n = GetSystemDirectoryW(s, MAX_PATH);
    if (!n || n >= MAX_PATH)
        return FALSE;
    lstrcatW(s, L"\\d3d9.dll");
    system9 = LoadLibraryExW(s, NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
    return system9 != NULL;
}
static FARPROC lookup9(LPCSTR name) {
    if (!InitOnceExecuteOnce(&once9, init9, NULL, NULL))
        return NULL;
    return GetProcAddress(system9, name);
}
HRESULT WINAPI Direct3DCreate9Ex(UINT v, IDirect3D9Ex **r) {
    HRESULT(WINAPI * f)(UINT, IDirect3D9Ex **) = (void *)lookup9("Direct3DCreate9Ex");
    return f ? f(v, r) : D3DERR_NOTAVAILABLE;
}
void *WINAPI Direct3DShaderValidatorCreate9(void) {
    void *(WINAPI * f)(void) = (void *)lookup9("Direct3DShaderValidatorCreate9");
    return f ? f() : NULL;
}
int WINAPI D3DPERF_BeginEvent(D3DCOLOR c, LPCWSTR n) {
    int(WINAPI * f)(D3DCOLOR, LPCWSTR) = (void *)lookup9("D3DPERF_BeginEvent");
    return f ? f(c, n) : -1;
}
int WINAPI D3DPERF_EndEvent(void) {
    int(WINAPI * f)(void) = (void *)lookup9("D3DPERF_EndEvent");
    return f ? f() : -1;
}
DWORD WINAPI D3DPERF_GetStatus(void) {
    DWORD(WINAPI * f)(void) = (void *)lookup9("D3DPERF_GetStatus");
    return f ? f() : 0;
}
BOOL WINAPI D3DPERF_QueryRepeatFrame(void) {
    BOOL(WINAPI * f)(void) = (void *)lookup9("D3DPERF_QueryRepeatFrame");
    return f ? f() : FALSE;
}
void WINAPI D3DPERF_SetMarker(D3DCOLOR c, LPCWSTR n) {
    void(WINAPI * f)(D3DCOLOR, LPCWSTR) = (void *)lookup9("D3DPERF_SetMarker");
    if (f)
        f(c, n);
}
void WINAPI D3DPERF_SetRegion(D3DCOLOR c, LPCWSTR n) {
    void(WINAPI * f)(D3DCOLOR, LPCWSTR) = (void *)lookup9("D3DPERF_SetRegion");
    if (f)
        f(c, n);
}
void WINAPI D3DPERF_SetOptions(DWORD c) {
    void(WINAPI * f)(DWORD) = (void *)lookup9("D3DPERF_SetOptions");
    if (f)
        f(c);
}

typedef struct {
    IDirect3D9 base;
    IDirect3D9 *real;
    LONG refs;
} Graphics;
typedef struct {
    IDirect3DDevice9 base;
    IDirect3DDevice9 *real;
    LONG refs;
    Graphics *parent;
    IDirect3DBaseTexture9 *bound[16];
    unsigned frame;
    DWORD target_count;
    void *art, *render;
} Device;
#ifdef MBA_RENDER_STATS
static void record_draw(Device *, const char *, const void *, UINT, UINT);
#endif
#include "device_api.h"

static const GUID guid_unknown = {0, 0, 0, {0xc0, 0, 0, 0, 0, 0, 0, 0x46}};
static const GUID guid_api = {0x81BDCBCA, 0x64D4, 0x426D, {0xAE, 0x8D, 0xAD, 0x01, 0x47, 0xF4, 0x27, 0x5C}};
static const GUID guid_device = {0xD0223B96, 0xBF7A, 0x43FD, {0x92, 0xBD, 0xA4, 0x3B, 0x0D, 0x82, 0xB9, 0xEB}};
static const GUID guid_art = {0xcac1f53b, 0x45d4, 0x4639, {0xb1, 0xd3, 0xa2, 0xa9, 0xdc, 0x62, 0x18, 0x02}};

#include "draw.h"
#ifdef MBA_RENDER_STATS
#include "renderstats.h"
#endif
#include "canvas.h"

IDirect3D9 *WINAPI Direct3DCreate9(UINT v) {
    IDirect3D9 *(WINAPI * f)(UINT) = (void *)lookup9("Direct3DCreate9");
    IDirect3D9 *r = f ? f(v) : NULL;
    if (!r)
        return NULL;
    WCHAR name[MAX_PATH + 2];
    DWORD n = GetModuleFileNameW(NULL, name, MAX_PATH);
    if (n < 9 || n >= MAX_PATH || lstrcmpiW(name + n - 9, L"\\MBAA.exe"))
        return r;
    Graphics *g = calloc(1, sizeof(*g));
    if (!g)
        return r;
    g->base.lpVtbl = &g_table;
    g->real = r;
    g->refs = 1;
    return &g->base;
}
static HRESULT WINAPI g_QueryInterface(IDirect3D9 *iface, REFIID id, void **out) {
    Graphics *g = (Graphics *)iface;
    if (!out)
        return E_POINTER;
    if (IsEqualIID(id, &guid_unknown) || IsEqualIID(id, &guid_api)) {
        *out = iface;
        g_AddRef(iface);
        return S_OK;
    }
    return IDirect3D9_QueryInterface(g->real, id, out);
}
static ULONG WINAPI g_AddRef(IDirect3D9 *iface) {
    return InterlockedIncrement(&((Graphics *)iface)->refs);
}
static ULONG WINAPI g_Release(IDirect3D9 *iface) {
    Graphics *g = (Graphics *)iface;
    LONG n = InterlockedDecrement(&g->refs);
    if (!n) {
        IDirect3D9_Release(g->real);
        free(g);
    }
    return n;
}
static HRESULT WINAPI g_CreateDevice(IDirect3D9 *iface, UINT a, D3DDEVTYPE t, HWND w, DWORD flags,
                                     D3DPRESENT_PARAMETERS *pp, IDirect3DDevice9 **out) {
    Graphics *g = (Graphics *)iface;
    HRESULT hr = IDirect3D9_CreateDevice(g->real, a, t, w, flags, pp, out);
    if (FAILED(hr) || !out || !*out)
        return hr;
    Device *d = calloc(1, sizeof(*d));
    if (!d)
        return hr;
    d->base.lpVtbl = &d_table;
    d->real = *out;
    d->refs = 1;
    d->parent = g;
    if (!art_open(d, pp)) {
        free(d);
        return hr;
    }
    canvas_start(d, pp);
    g_AddRef(iface);
    *out = &d->base;
    return hr;
}
static HRESULT WINAPI d_QueryInterface(IDirect3DDevice9 *iface, REFIID id, void **out) {
    Device *d = (Device *)iface;
    if (!out)
        return E_POINTER;
    if (IsEqualIID(id, &guid_unknown) || IsEqualIID(id, &guid_device)) {
        *out = iface;
        d_AddRef(iface);
        return S_OK;
    }
    return IDirect3DDevice9_QueryInterface(d->real, id, out);
}
static HRESULT WINAPI d_GetDirect3D(IDirect3DDevice9 *iface, IDirect3D9 **out) {
    Device *d = (Device *)iface;
    if (!out)
        return D3DERR_INVALIDCALL;
    *out = &d->parent->base;
    g_AddRef(*out);
    return D3D_OK;
}
static ULONG WINAPI d_AddRef(IDirect3DDevice9 *iface) {
    return InterlockedIncrement(&((Device *)iface)->refs);
}
static void unbind(Device *d) {
    canvas_stop(d);
    for (unsigned i = 0; i < 16; i++)
        if (d->bound[i]) {
            IDirect3DDevice9_SetTexture(d->real, i, NULL);
            IDirect3DBaseTexture9_Release(d->bound[i]);
            d->bound[i] = NULL;
        }
    art_flush(d);
}
static ULONG WINAPI d_Release(IDirect3DDevice9 *iface) {
    Device *d = (Device *)iface;
    LONG n = InterlockedDecrement(&d->refs);
    if (!n) {
        unbind(d);
        art_close(d);
        IDirect3DDevice9_Release(d->real);
        g_Release(&d->parent->base);
        free(d);
    }
    return n;
}
static HRESULT WINAPI d_Reset(IDirect3DDevice9 *iface, D3DPRESENT_PARAMETERS *pp) {
    Device *d = (Device *)iface;
    unbind(d);
    HRESULT hr = IDirect3DDevice9_Reset(d->real, pp);
    if (SUCCEEDED(hr)) {
        art_reset(d, pp);
        canvas_start(d, pp);
    }
    return hr;
}
static HRESULT WINAPI d_Present(IDirect3DDevice9 *iface, const RECT *src, const RECT *dest, HWND win,
                                const RGNDATA *reg) {
    Device *d = (Device *)iface;
    d->frame++;
    art_present(d);
    Canvas *c = d->render;
    if (c && !c->useFilm)
        film_idle(c->film, d->frame);
    return IDirect3DDevice9_Present(d->real, src, dest, win, reg);
}
static HRESULT WINAPI d_CreateTexture(IDirect3DDevice9 *iface, UINT w, UINT h, UINT levels, DWORD usage,
                                      D3DFORMAT fmt, D3DPOOL pool, IDirect3DTexture9 **out, HANDLE *share) {
    Device *d = (Device *)iface;
    HRESULT hr = IDirect3DDevice9_CreateTexture(d->real, w, h, levels, usage, fmt, pool, out, share);
    if (SUCCEEDED(hr) && out && *out && (usage & D3DUSAGE_RENDERTARGET))
        canvas_created(d, w, h, fmt, *out);
    return hr;
}
static HRESULT WINAPI d_SetRenderTarget(IDirect3DDevice9 *iface, DWORD n, IDirect3DSurface9 *surf) {
    return canvas_target((Device *)iface, n, surf);
}
static HRESULT WINAPI d_SetSamplerState(IDirect3DDevice9 *iface, DWORD n, D3DSAMPLERSTATETYPE type, DWORD val) {
    Device *d = (Device *)iface;
    return art_sampler(d, n, type, val);
}
static HRESULT WINAPI d_SetTexture(IDirect3DDevice9 *iface, DWORD stage, IDirect3DBaseTexture9 *t) {
    Device *d = (Device *)iface;
    if (stage >= 16)
        return IDirect3DDevice9_SetTexture(d->real, stage, t);
    IDirect3DBaseTexture9 *hd = t ? canvas_sample(d, stage, t) : NULL;
    if (!hd && t)
        hd = art_draw(d, stage, t);
    HRESULT hr = IDirect3DDevice9_SetTexture(d->real, stage, hd ? hd : t);
    if (FAILED(hr) && hd) {
        hd = NULL;
        hr = IDirect3DDevice9_SetTexture(d->real, stage, t);
    }
    if (SUCCEEDED(hr)) {
        art_bound(d, stage, hd != NULL);
        canvas_bound(d, stage, t, hd);
        IDirect3DBaseTexture9 *b = hd ? t : NULL, *old = d->bound[stage];
        if (old != b) {
            if (b)
                IDirect3DBaseTexture9_AddRef(b);
            d->bound[stage] = b;
            if (old)
                IDirect3DBaseTexture9_Release(old);
        }
    }
    return hr;
}
static HRESULT WINAPI d_GetTexture(IDirect3DDevice9 *iface, DWORD stage, IDirect3DBaseTexture9 **out) {
    Device *d = (Device *)iface;
    if (stage < 16 && out && d->bound[stage]) {
        *out = d->bound[stage];
        IDirect3DBaseTexture9_AddRef(*out);
        return D3D_OK;
    }
    return IDirect3DDevice9_GetTexture(d->real, stage, out);
}
