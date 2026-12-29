/* MBAACC native scene rendering. Keep the game's 640 x 480 coordinate space in
   the game, then submit its transformed quads at the display's pixel density.
   The four off-screen textures are spatial buffers, distinct from video or HUD art. */
#include "shaders.h"
#include "film.h"
#define STAGE_W 2048u
#define STAGE_H 1024u
#define VIEW_W 640u
#define VIEW_H 480u
#define TRGT_COUNT 4
typedef struct {
    IDirect3DTexture9 *app, *scaled;
    IDirect3DSurface9 *src, *dst;
} Plane;
typedef struct {
    float x, y, z, w;
    DWORD tint, add;
    float u, v;
} Vertex;
_Static_assert(sizeof(Vertex) == 32, "MBAACC vertex layout");
typedef struct {
    Plane planes[TRGT_COUNT];
    IDirect3DSurface9 *appDepth, *scaledDepth, *sceneDepth;
    UINT depthCount, count;
    UINT scale, width, height, filter;
    BOOL scene, active, linear, tracedDepth;
    IDirect3DPixelShader9 *edge, *resolve;
    IDirect3DBaseTexture9 *bound;
    int inputPlane;
    D3DSURFACE_DESC src;
    BOOL useFilm, useHD;
    Vertex *points;
    size_t cap;
    Film *film;
    unsigned sceneDraws, spriteDraws, passes, menu, scenery, hdChars, fail;
} Canvas;
static int plane_texture(Canvas *c, IDirect3DBaseTexture9 *t) {
    if (!c || !t)
        return -1;
    for (unsigned k = 0; k < c->count; k++)
        if ((IDirect3DBaseTexture9 *)c->planes[k].app == t)
            return (int)k;
    return -1;
}
static int plane_surface(Canvas *c, IDirect3DSurface9 *s, BOOL dest) {
    if (!c || !s)
        return -1;
    for (unsigned k = 0; k < c->count; k++)
        if ((dest ? c->planes[k].dst : c->planes[k].src) == s)
            return (int)k;
    return -1;
}
static void release_planes(Canvas *c) {
    for (int i = 0; i < TRGT_COUNT; i++) {
        Plane *q = &c->planes[i];
        if (q->dst)
            IDirect3DSurface9_Release(q->dst);
        if (q->src)
            IDirect3DSurface9_Release(q->src);
        if (q->scaled)
            IDirect3DTexture9_Release(q->scaled);
        if (q->app)
            IDirect3DTexture9_Release(q->app);
        ZeroMemory(q, sizeof(*q));
    }
    if (c->sceneDepth)
        IDirect3DSurface9_Release(c->sceneDepth);
    c->sceneDepth = NULL;
    if (c->appDepth)
        IDirect3DSurface9_Release(c->appDepth);
    if (c->scaledDepth)
        IDirect3DSurface9_Release(c->scaledDepth);
    c->appDepth = c->scaledDepth = NULL;
    c->count = 0;
    c->depthCount = 0;
    c->active = FALSE;
    c->scene = FALSE;
}
static BOOL allocate_scene(Device *d, Canvas *c, unsigned scale) {
    if (scale < 2 || scale > 4)
        return FALSE;
    Art *a = d->art;
    if (a->maxW < STAGE_W * scale || a->maxH < STAGE_H * scale)
        return FALSE;
    for (int i = 0; i < TRGT_COUNT; i++) {
        Plane *q = &c->planes[i];
        if (FAILED(IDirect3DDevice9_CreateTexture(d->real, STAGE_W * scale, STAGE_H * scale, 1,
                                                  D3DUSAGE_RENDERTARGET, D3DFMT_X8R8G8B8, D3DPOOL_DEFAULT,
                                                  &q->scaled, NULL)) ||
            FAILED(IDirect3DTexture9_GetSurfaceLevel(q->scaled, 0, &q->dst)))
            goto bad;
    }
    if (FAILED(IDirect3DDevice9_CreateDepthStencilSurface(d->real, STAGE_W * scale, STAGE_H * scale, D3DFMT_D16,
                                                          D3DMULTISAMPLE_NONE, 0, TRUE, &c->scaledDepth, NULL)))
        goto bad;
    c->scale = scale;
    c->active = TRUE;
    return TRUE;
bad:
    release_planes(c);
    return FALSE;
}
static void canvas_start(Device *d, D3DPRESENT_PARAMETERS *pp) {
    if (!d || !d->art || d->render)
        return;
    Canvas *c = calloc(1, sizeof(Canvas));
    if (!c)
        return;
    Art *a = d->art;
    d->render = c;
    c->inputPlane = -1;
    c->scale = 1;
    c->width = pp->BackBufferWidth;
    c->height = pp->BackBufferHeight;
    WCHAR path[MAX_PATH + 4];
    if (!makepath(path, L"MBAACC_HD\\settings.ini"))
        return;
    int mode = GetPrivateProfileIntW(L"HD", L"RenderScale", 3, path);
    if (mode == 0)
        mode = pp->BackBufferHeight > 1440 ? 4 : 3;
    if (mode > 4)
        mode = 4;
    c->filter = GetPrivateProfileIntW(L"HD", L"AntiAlias", 2, path);
    if (c->filter > 2)
        c->filter = 2;
    c->linear = a->linear;
    for (int k = mode; k >= 2; k--)
        if (allocate_scene(d, c, (unsigned)k))
            break;
    if (c->filter) {
        IDirect3DDevice9_CreatePixelShader(d->real, program_sprite, &c->edge);
        IDirect3DDevice9_CreatePixelShader(d->real, program_resolve, &c->resolve);
    }
    if (GetPrivateProfileIntW(L"HD", L"OpeningHD", 1, path))
        c->film = film_start(a);
    note(a, "canvas internal=%ux%u multiplier=%u AA=%u sprite=%d resolve=%d", VIEW_W * c->scale,
         VIEW_H * c->scale, c->scale, c->filter, !!c->edge, !!c->resolve);
}
static void canvas_stop(Device *d) {
    Canvas *c = d->render;
    if (!c)
        return;
    note(d->art, "canvas end draws=%u frames=%u sprites=%u menus=%u backgrounds=%u portraits=%u errors=%u",
         c->sceneDraws, c->passes, c->spriteDraws, c->menu, c->scenery, c->hdChars, c->fail);
    film_stop(c->film);
    for (unsigned j = 0; j < 16; j++)
        if (d->bound[j])
            IDirect3DDevice9_SetTexture(d->real, j, NULL);
    if (c->scene) {
        IDirect3DSurface9 *bb = NULL;
        if (SUCCEEDED(IDirect3DDevice9_GetBackBuffer(d->real, 0, 0, D3DBACKBUFFER_TYPE_MONO, &bb))) {
            IDirect3DDevice9_SetRenderTarget(d->real, 0, bb);
            IDirect3DSurface9_Release(bb);
        }
        IDirect3DDevice9_SetDepthStencilSurface(d->real, NULL);
    }
    if (c->count)
        for (unsigned j = 1; j < 3; j++)
            IDirect3DDevice9_SetRenderTarget(d->real, j, NULL);
    if (c->edge)
        IDirect3DPixelShader9_Release(c->edge);
    if (c->resolve)
        IDirect3DPixelShader9_Release(c->resolve);
    release_planes(c);
    free(c->points);
    free(c);
    d->render = NULL;
}
static void canvas_created(Device *d, UINT w, UINT h, D3DFORMAT fmt, IDirect3DTexture9 *t) {
    Canvas *c = d->render;
    if (!c || !c->active || w != STAGE_W || h != STAGE_H || fmt != D3DFMT_X8R8G8B8 || c->count >= TRGT_COUNT)
        return;
    Plane *p = &c->planes[c->count];
    if (FAILED(IDirect3DTexture9_GetSurfaceLevel(t, 0, &p->src)))
        return;
    p->app = t;
    IDirect3DTexture9_AddRef(t);
    c->count++;
    if (c->count == 4)
        note(d->art, "canvas linked 4 targets, depth source=%s", c->depthCount ? "custom" : "automatic");
}
/* At 1440p the game may share the auto depth buffer with the original offscreen
   target. D3D9 must see a depth surface at least as big as the colour target.
   Keep the logical depth reference while a 3x plane is bound. */
static void remember_depth(Canvas *c, IDirect3DSurface9 *s) {
    if (s == c->sceneDepth)
        return;
    if (s)
        IDirect3DSurface9_AddRef(s);
    if (c->sceneDepth)
        IDirect3DSurface9_Release(c->sceneDepth);
    c->sceneDepth = s;
}
static HRESULT canvas_target(Device *d, DWORD n, IDirect3DSurface9 *surf) {
    Canvas *c = d->render;
    int k = plane_surface(c, surf, FALSE);
    IDirect3DSurface9 *real = k >= 0 ? c->planes[k].dst : surf;
    BOOL entering = c && !n && !c->scene && k >= 0, leaving = c && !n && c->scene && k < 0;
    if (entering) {
        IDirect3DSurface9 *current = NULL;
        if (SUCCEEDED(IDirect3DDevice9_GetDepthStencilSurface(d->real, &current)) && current) {
            remember_depth(c, current);
            if (!c->tracedDepth) {
                D3DSURFACE_DESC ds = {0};
                IDirect3DSurface9_GetDesc(current, &ds);
                note(d->art, "canvas depth %ux%u -> %ux%u", ds.Width, ds.Height, STAGE_W * c->scale,
                     STAGE_H * c->scale);
                c->tracedDepth = TRUE;
            }
            IDirect3DSurface9_Release(current);
            IDirect3DDevice9_SetDepthStencilSurface(d->real, c->scaledDepth);
        }
    }
    HRESULT hr = IDirect3DDevice9_SetRenderTarget(d->real, n, real);
    if ((leaving && SUCCEEDED(hr)) || (entering && FAILED(hr))) {
        IDirect3DDevice9_SetDepthStencilSurface(d->real, c->sceneDepth);
        remember_depth(c, NULL);
    }
    if (SUCCEEDED(hr) && !n && c)
        c->scene = k >= 0;
    if (FAILED(hr) && k >= 0 && c && c->fail++ < 6)
        note(d->art, "canvas target failure n%lu %08x", n, (unsigned)hr);
    return hr;
}
static HRESULT WINAPI d_GetRenderTarget(IDirect3DDevice9 *i, DWORD n, IDirect3DSurface9 **s) {
    Device *d = (Device *)i;
    Canvas *c = d->render;
    HRESULT hr = IDirect3DDevice9_GetRenderTarget(d->real, n, s);
    if (FAILED(hr) || !s || !*s)
        return hr;
    int k = plane_surface(c, *s, TRUE);
    if (k >= 0) {
        IDirect3DSurface9_Release(*s);
        *s = c->planes[k].src;
        IDirect3DSurface9_AddRef(*s);
    }
    return hr;
}
static HRESULT WINAPI d_CreateDepthStencilSurface(IDirect3DDevice9 *i, UINT w, UINT h, D3DFORMAT f,
                                                  D3DMULTISAMPLE_TYPE m, DWORD q, BOOL b, IDirect3DSurface9 **s,
                                                  HANDLE *p) {
    Device *d = (Device *)i;
    Canvas *c = d->render;
    HRESULT hr = IDirect3DDevice9_CreateDepthStencilSurface(d->real, w, h, f, m, q, b, s, p);
    if (SUCCEEDED(hr) && s && *s && c && c->active && w == STAGE_W && h == STAGE_H && f == D3DFMT_D16 &&
        !c->appDepth) {
        c->appDepth = *s;
        IDirect3DSurface9_AddRef(*s);
        c->depthCount++;
    }
    return hr;
}
static HRESULT WINAPI d_CreateRenderTarget(IDirect3DDevice9 *i, UINT w, UINT h, D3DFORMAT f,
                                           D3DMULTISAMPLE_TYPE m, DWORD q, BOOL b, IDirect3DSurface9 **s,
                                           HANDLE *p) {
    Device *d = (Device *)i;
    return IDirect3DDevice9_CreateRenderTarget(d->real, w, h, f, m, q, b, s, p);
}
static HRESULT WINAPI d_SetDepthStencilSurface(IDirect3DDevice9 *i, IDirect3DSurface9 *s) {
    Device *d = (Device *)i;
    Canvas *c = d->render;
    if (!c || !c->scene)
        return IDirect3DDevice9_SetDepthStencilSurface(d->real, s);
    HRESULT hr = IDirect3DDevice9_SetDepthStencilSurface(d->real, s ? c->scaledDepth : NULL);
    if (SUCCEEDED(hr))
        remember_depth(c, s);
    return hr;
}
static HRESULT WINAPI d_GetDepthStencilSurface(IDirect3DDevice9 *i, IDirect3DSurface9 **s) {
    Device *d = (Device *)i;
    Canvas *c = d->render;
    HRESULT hr = IDirect3DDevice9_GetDepthStencilSurface(d->real, s);
    if (SUCCEEDED(hr) && s && *s && c && *s == c->scaledDepth && c->sceneDepth) {
        IDirect3DSurface9_Release(*s);
        *s = c->sceneDepth;
        IDirect3DSurface9_AddRef(*s);
    }
    return hr;
}
static IDirect3DBaseTexture9 *canvas_sample(Device *d, DWORD stage, IDirect3DBaseTexture9 *t) {
    Canvas *c = d->render;
    if (!c)
        return NULL;
    Art *a = d->art;
    int k = plane_texture(c, t);
    if (k >= 0) {
        a->filters[stage].willFilter = c->linear || c->filter;
        return (IDirect3DBaseTexture9 *)c->planes[k].scaled;
    }
    if (!stage && c->film && c->scene && IDirect3DBaseTexture9_GetType(t) == D3DRTYPE_TEXTURE) {
        D3DSURFACE_DESC desc;
        if (SUCCEEDED(IDirect3DTexture9_GetLevelDesc((IDirect3DTexture9 *)t, 0, &desc)) &&
            desc.Format == D3DFMT_X8R8G8B8 && desc.Width == 1024 && desc.Height == 512 &&
            (desc.Usage & D3DUSAGE_RENDERTARGET)) {
            IDirect3DBaseTexture9 *out = film_choose(d, c->film, t);
            if (out) {
                a->filters[stage].willFilter = TRUE;
                return out;
            }
        }
    }
    return NULL;
}
static void canvas_bound(Device *d, DWORD stage, IDirect3DBaseTexture9 *t, IDirect3DBaseTexture9 *hd) {
    Canvas *c = d->render;
    if (!c || stage)
        return;
    c->bound = t;
    c->inputPlane = plane_texture(c, t);
    c->useFilm = hd && c->film && hd == (IDirect3DBaseTexture9 *)c->film->target;
    c->useHD = hd && c->inputPlane < 0 && !c->useFilm;
    ZeroMemory(&c->src, sizeof(c->src));
    if (t && IDirect3DBaseTexture9_GetType(t) == D3DRTYPE_TEXTURE)
        IDirect3DTexture9_GetLevelDesc((IDirect3DTexture9 *)t, 0, &c->src);
}
static HRESULT WINAPI d_GetSamplerState(IDirect3DDevice9 *i, DWORD stage, D3DSAMPLERSTATETYPE type,
                                        DWORD *out) {
    Device *d = (Device *)i;
    Art *a = d->art;
    if (stage < 16 && out && a && a->filters[stage].active &&
        (type == D3DSAMP_MINFILTER || type == D3DSAMP_MAGFILTER)) {
        *out = type == D3DSAMP_MINFILTER ? a->filters[stage].origMin : a->filters[stage].origMag;
        return D3D_OK;
    }
    return IDirect3DDevice9_GetSamplerState(d->real, stage, type, out);
}
static HRESULT WINAPI d_SetPixelShader(IDirect3DDevice9 *i, IDirect3DPixelShader9 *p) {
    return IDirect3DDevice9_SetPixelShader(((Device *)i)->real, p);
}
static UINT multiplier(Device *d) {
    Canvas *c = d->render;
    return c && c->scene ? c->scale : 1;
}
static RECT scale_rect(RECT a, LONG n) {
    return (RECT){a.left * n, a.top * n, a.right * n, a.bottom * n};
}
static HRESULT WINAPI d_SetScissorRect(IDirect3DDevice9 *i, const RECT *r) {
    Device *d = (Device *)i;
    UINT s = multiplier(d);
    RECT x;
    if (s > 1 && r) {
        x = scale_rect(*r, s);
        r = &x;
    }
    return IDirect3DDevice9_SetScissorRect(d->real, r);
}
static HRESULT WINAPI d_GetScissorRect(IDirect3DDevice9 *i, RECT *r) {
    Device *d = (Device *)i;
    LONG s = (LONG)multiplier(d);
    HRESULT hr = IDirect3DDevice9_GetScissorRect(d->real, r);
    if (SUCCEEDED(hr) && s > 1 && r) {
        r->left /= s;
        r->top /= s;
        r->right /= s;
        r->bottom /= s;
    }
    return hr;
}
static HRESULT WINAPI d_SetViewport(IDirect3DDevice9 *i, const D3DVIEWPORT9 *v) {
    Device *d = (Device *)i;
    UINT s = multiplier(d);
    D3DVIEWPORT9 x;
    if (s > 1 && v) {
        x = *v;
        x.X *= s;
        x.Y *= s;
        x.Width *= s;
        x.Height *= s;
        v = &x;
    }
    return IDirect3DDevice9_SetViewport(d->real, v);
}
static HRESULT WINAPI d_GetViewport(IDirect3DDevice9 *i, D3DVIEWPORT9 *v) {
    Device *d = (Device *)i;
    UINT s = multiplier(d);
    HRESULT hr = IDirect3DDevice9_GetViewport(d->real, v);
    if (SUCCEEDED(hr) && s > 1 && v) {
        v->X /= s;
        v->Y /= s;
        v->Width /= s;
        v->Height /= s;
    }
    return hr;
}
static HRESULT WINAPI d_Clear(IDirect3DDevice9 *i, DWORD n, const D3DRECT *r, DWORD flags, D3DCOLOR color,
                              float z, DWORD st) {
    Device *d = (Device *)i;
    LONG s = (LONG)multiplier(d);
    D3DRECT tmp[64];
    if (r && n > 0 && n <= 64 && s > 1) {
        for (unsigned j = 0; j < n; j++)
            tmp[j] = (D3DRECT){r[j].x1 * s, r[j].y1 * s, r[j].x2 * s, r[j].y2 * s};
        r = tmp;
    }
    return IDirect3DDevice9_Clear(d->real, n, r, flags, color, z, st);
}
static HRESULT WINAPI d_GetRenderTargetData(IDirect3DDevice9 *i, IDirect3DSurface9 *a, IDirect3DSurface9 *b) {
    Device *d = (Device *)i;
    Canvas *c = d->render;
    int k = plane_surface(c, a, FALSE);
    if (k >= 0)
        IDirect3DDevice9_StretchRect(d->real, c->planes[k].dst, NULL, a, NULL, D3DTEXF_LINEAR);
    return IDirect3DDevice9_GetRenderTargetData(d->real, a, b);
}
static HRESULT WINAPI d_StretchRect(IDirect3DDevice9 *i, IDirect3DSurface9 *a, const RECT *r,
                                    IDirect3DSurface9 *b, const RECT *s, D3DTEXTUREFILTERTYPE f) {
    Device *d = (Device *)i;
    Canvas *c = d->render;
    int x = plane_surface(c, a, FALSE), y = plane_surface(c, b, FALSE);
    RECT ra, rb;
    if (x >= 0) {
        a = c->planes[x].dst;
        if (r) {
            ra = scale_rect(*r, c->scale);
            r = &ra;
        }
    }
    if (y >= 0) {
        b = c->planes[y].dst;
        if (s) {
            rb = scale_rect(*s, c->scale);
            s = &rb;
        }
    }
    if ((x >= 0) != (y >= 0) && c->filter)
        f = D3DTEXF_LINEAR;
    return IDirect3DDevice9_StretchRect(d->real, a, r, b, s, f);
}
static HRESULT WINAPI d_ColorFill(IDirect3DDevice9 *i, IDirect3DSurface9 *a, const RECT *r, D3DCOLOR color) {
    Device *d = (Device *)i;
    Canvas *c = d->render;
    int k = plane_surface(c, a, FALSE);
    RECT ra;
    if (k >= 0) {
        a = c->planes[k].dst;
        if (r) {
            ra = scale_rect(*r, c->scale);
            r = &ra;
        }
    }
    return IDirect3DDevice9_ColorFill(d->real, a, r, color);
}
#include "quads.h"
