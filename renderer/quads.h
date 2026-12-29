static BOOL set_points(Canvas *c, UINT count) {
    if (count <= c->cap)
        return TRUE;
    if (count > 131072)
        return FALSE;
    size_t cap = (count + 255u) & ~255u;
    Vertex *newbuf = realloc(c->points, cap * sizeof(Vertex));
    if (!newbuf)
        return FALSE;
    c->points = newbuf;
    c->cap = cap;
    return TRUE;
}
static float hd_texel(float u, UINT w) {
    float a = u * w;
    float b = floorf(a);
    return fabsf((a - b) - .5f) < .003f ? b / (float)w : u;
}
static void smooth_sampler(IDirect3DDevice9 *r, DWORD saved[2]) {
    saved[0] = saved[1] = 0;
    DWORD v = 0;
    if (SUCCEEDED(IDirect3DDevice9_GetSamplerState(r, 0, D3DSAMP_MAGFILTER, &v)) && v == D3DTEXF_POINT) {
        saved[0] = v;
        IDirect3DDevice9_SetSamplerState(r, 0, D3DSAMP_MAGFILTER, D3DTEXF_LINEAR);
    }
    if (SUCCEEDED(IDirect3DDevice9_GetSamplerState(r, 0, D3DSAMP_MINFILTER, &v)) && v == D3DTEXF_POINT) {
        saved[1] = v;
        IDirect3DDevice9_SetSamplerState(r, 0, D3DSAMP_MINFILTER, D3DTEXF_LINEAR);
    }
}
static void restore_sampler(IDirect3DDevice9 *r, DWORD saved[2]) {
    if (saved[0])
        IDirect3DDevice9_SetSamplerState(r, 0, D3DSAMP_MAGFILTER, saved[0]);
    if (saved[1])
        IDirect3DDevice9_SetSamplerState(r, 0, D3DSAMP_MINFILTER, saved[1]);
}
static HRESULT WINAPI d_DrawIndexedPrimitiveUP(IDirect3DDevice9 *i, D3DPRIMITIVETYPE p, UINT start, UINT n,
                                               UINT count, const void *indices, D3DFORMAT f, const void *data,
                                               UINT stride) {
    Device *d = (Device *)i;
    Canvas *c = d->render;
    IDirect3DDevice9 *r = d->real;
    if (!c || !data || p != D3DPT_TRIANGLELIST || stride != sizeof(Vertex) || start || n < 3 || n > 131072 ||
        (!c->scene && c->inputPlane < 0) || !set_points(c, n)) {
#ifdef MBA_RENDER_STATS
        record_draw(d, "DrawIndexedPrimitiveUP", data, stride, count);
#endif
        return IDirect3DDevice9_DrawIndexedPrimitiveUP(r, p, start, n, count, indices, f, data, stride);
    }
    Vertex *buf = c->points;
    memcpy(buf, data, n * stride);
    const BOOL scene = c->scene;
    const BOOL mainView = !scene && c->inputPlane >= 0 && n == 4 && count == 2 && fabsf(buf[0].u) < .002f &&
                          fabsf(buf[0].v) < .002f && fabsf(buf[1].u - (float)VIEW_W / STAGE_W) < .003f &&
                          fabsf(buf[2].v - (float)VIEW_H / STAGE_H) < .003f;
    const UINT w = c->src.Width, h = c->src.Height;
    const BOOL bitmap = w && h && !c->src.Usage;
    const BOOL actor = scene && bitmap && !c->useHD && c->src.Format == D3DFMT_A1R5G5B5 && w >= 8 && h >= 8;
    const BOOL menu =
        scene && bitmap && w == 2048 && (h == 2048 || h == 512) && c->src.Format == D3DFMT_A8R8G8B8;
    const BOOL bg = scene && bitmap && !c->useHD && !menu && w >= 512 && h >= 256;
    const BOOL filmLayer = scene && !c->useFilm && w == 1024 && h == 512 && c->src.Format == D3DFMT_X8R8G8B8 &&
                           (c->src.Usage & D3DUSAGE_RENDERTARGET);
    if (scene) {
        c->sceneDraws++;
        if (menu && !c->menu++)
            note(d->art, "canvas menu native labels %ux%u -> %ux%u", w, h, VIEW_W * c->scale,
                 VIEW_H * c->scale);
        if (bg)
            c->scenery++;
        if (c->useHD && w == 256 && h == 128)
            c->hdChars++;
        for (unsigned k = 0; k < n; k++) {
            buf[k].x = buf[k].x * c->scale - .5f;
            buf[k].y = buf[k].y * c->scale - .5f;
            if (c->useFilm) {
                buf[k].u = (buf[k].u < .002f ? 0.0f : buf[k].u * 1024.f / 640.f);
                buf[k].v = (buf[k].v < .002f ? 0.0f : buf[k].v * 512.f / 480.f);
            } else if ((bitmap && c->useHD) || filmLayer || menu) {
                buf[k].u = hd_texel(buf[k].u, w);
                buf[k].v = hd_texel(buf[k].v, h);
            } else if (actor) {
                if (buf[k].u < .5f / w)
                    buf[k].u = 0;
                if (buf[k].v < .5f / h)
                    buf[k].v = 0;
            }
        }
    } else if (mainView) {
        for (unsigned k = 0; k < n; k++) {
            buf[k].x -= .5f;
            buf[k].y -= .5f;
            buf[k].u = buf[k].u < .002f ? 0.f : (float)VIEW_W / STAGE_W;
            buf[k].v = buf[k].v < .002f ? 0.f : (float)VIEW_H / STAGE_H;
        }
        if (!c->passes++)
            note(d->art, "canvas composite %ux%u -> %.0fx%.0f screen=%ux%u", VIEW_W * c->scale,
                 VIEW_H * c->scale, fabsf(buf[1].x - buf[0].x), fabsf(buf[2].y - buf[0].y), c->width,
                 c->height);
    }
    DWORD state[2] = {0, 0};
    IDirect3DPixelShader9 *ps = NULL, *prev = NULL;
    float old[8] = {0}, conf[8] = {0};
    BOOL changed = FALSE;
    if (c->filter) {
        if (mainView && c->resolve) {
            float rw = STAGE_W * c->scale, rh = STAGE_H * c->scale;
            conf[0] = 1.f / rw;
            conf[1] = 1.f / rh;
            conf[2] = VIEW_W * c->scale / fmaxf(fabsf(buf[1].x - buf[0].x), 1.f);
            conf[3] = c->filter == 2 ? .28f : .12f;
            conf[4] = .5f / rw;
            conf[5] = .5f / rh;
            conf[6] = ((float)VIEW_W * c->scale - .5f) / rw;
            conf[7] = ((float)VIEW_H * c->scale - .5f) / rh;
            ps = c->resolve;
            smooth_sampler(r, state);
        } else if (actor && c->edge && c->filter == 2) {
            conf[0] = 1.f / w;
            conf[1] = 1.f / h;
            conf[4] = .5f / w;
            conf[5] = .5f / h;
            conf[6] = 1.f - .5f / w;
            conf[7] = 1.f - .5f / h;
            ps = c->edge;
            if (!c->spriteDraws++)
                note(d->art, "canvas fighter colour edge smoothing on");
        } else if (scene && (actor || bg || menu || c->useFilm || filmLayer || c->inputPlane >= 0 ||
                             (bitmap && !c->useHD &&
                              (c->src.Format == D3DFMT_A8R8G8B8 || c->src.Format == D3DFMT_X8R8G8B8)))) {
            smooth_sampler(r, state);
        }
        if (ps && SUCCEEDED(IDirect3DDevice9_GetPixelShader(r, &prev)) &&
            SUCCEEDED(IDirect3DDevice9_GetPixelShaderConstantF(r, 0, old, 2)) &&
            SUCCEEDED(IDirect3DDevice9_SetPixelShader(r, ps))) {
            changed = TRUE;
            IDirect3DDevice9_SetPixelShaderConstantF(r, 0, conf, 2);
        }
    }
#ifdef MBA_RENDER_STATS
    record_draw(d, "DrawIndexedPrimitiveUP", buf, stride, count);
#endif
    HRESULT hr = IDirect3DDevice9_DrawIndexedPrimitiveUP(r, p, start, n, count, indices, f, buf, stride);
    if (changed) {
        IDirect3DDevice9_SetPixelShader(r, prev);
        IDirect3DDevice9_SetPixelShaderConstantF(r, 0, old, 2);
    }
    if (prev)
        IDirect3DPixelShader9_Release(prev);
    restore_sampler(r, state);
    if (FAILED(hr)) {
        if (c->fail++ < 5)
            note(d->art, "canvas draw failure %08x frame=%u", (unsigned)hr, d->frame);
        if (changed)
            hr = IDirect3DDevice9_DrawIndexedPrimitiveUP(r, p, start, n, count, indices, f, buf, stride);
    }
    if (mainView && ((Art *)d->art)->logLevel >= 2 && c->passes % 900 == 0)
        note(d->art, "canvas frames=%u draws=%u sprites=%u menus=%u backgrounds=%u portraits=%u errors=%u",
             c->passes, c->sceneDraws, c->spriteDraws, c->menu, c->scenery, c->hdChars, c->fail);
    return hr;
}
