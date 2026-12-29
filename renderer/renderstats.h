/* Developer-only Direct3D diagnostics: sizes of our render surfaces and submitted quads.
   Never included in the end-user build. */
static void record_draw(Device *d, const char *fn, const void *data, UINT stride, UINT count) {
    static LONG previous = -1;
    static int n = 0;
    static unsigned prevPhase = 0;
    Art *a = d->art;
    if (!a || !a->log)
        return;
    unsigned f = d->frame;
    if ((LONG)f != previous) {
        n = 0;
        previous = f;
    }
    unsigned phase = f / 240;
    if (f != 0 && f != 24 && f != 250 && f != 580 && f != 990 && f != 1040 && f % 240 > 0)
        return;
    if (phase != prevPhase) {
        prevPhase = phase;
        note(a, "-- milestone %u", f);
    }
    if (n++ > 260)
        return;
    D3DVIEWPORT9 v = {0};
    IDirect3DSurface9 *r = NULL;
    D3DSURFACE_DESC s = {0}, ts = {0}, old = {0};
    DWORD min = 0, mag = 0, alpha = 0, cut = 0, cmp = 0, blend = 0, lighting = 0, fmt = 0, addr = 0, aa = 0;
    IDirect3DDevice9 *c = d->real;
    IDirect3DDevice9_GetViewport(c, &v);
    if (SUCCEEDED(IDirect3DDevice9_GetRenderTarget(c, 0, &r)) && r) {
        IDirect3DSurface9_GetDesc(r, &s);
        IDirect3DSurface9_Release(r);
    }
    IDirect3DBaseTexture9 *t = NULL;
    if (SUCCEEDED(IDirect3DDevice9_GetTexture(c, 0, &t)) && t) {
        if (IDirect3DBaseTexture9_GetType(t) == D3DRTYPE_TEXTURE)
            IDirect3DTexture9_GetLevelDesc((IDirect3DTexture9 *)t, 0, &ts);
        IDirect3DBaseTexture9_Release(t);
    }
    if (d->bound[0])
        IDirect3DTexture9_GetLevelDesc((IDirect3DTexture9 *)d->bound[0], 0, &old);
    IDirect3DDevice9_GetSamplerState(c, 0, D3DSAMP_MINFILTER, &min);
    IDirect3DDevice9_GetSamplerState(c, 0, D3DSAMP_MAGFILTER, &mag);
    IDirect3DDevice9_GetSamplerState(c, 0, D3DSAMP_ADDRESSU, &addr);
    IDirect3DDevice9_GetRenderState(c, D3DRS_ALPHATESTENABLE, &alpha);
    IDirect3DDevice9_GetRenderState(c, D3DRS_ALPHAREF, &cut);
    IDirect3DDevice9_GetRenderState(c, D3DRS_ALPHAFUNC, &cmp);
    IDirect3DDevice9_GetRenderState(c, D3DRS_ALPHABLENDENABLE, &blend);
    IDirect3DDevice9_GetRenderState(c, D3DRS_LIGHTING, &lighting);
    IDirect3DDevice9_GetRenderState(c, D3DRS_MULTISAMPLEANTIALIAS, &aa);
    IDirect3DDevice9_GetFVF(c, &fmt);
    IDirect3DPixelShader9 *shader = NULL;
    IDirect3DVertexShader9 *vertex = NULL;
    IDirect3DDevice9_GetPixelShader(c, &shader);
    IDirect3DDevice9_GetVertexShader(c, &vertex);
    if (shader)
        IDirect3DPixelShader9_Release(shader);
    if (vertex)
        IDirect3DVertexShader9_Release(vertex);
    note(a,
         "Q f%u %s n%u st%u fvf%x vp%lu,%lu:%lux%lu rt%ux%u t%ux%u/%x/%lx orig%ux%u f%lu%lu a%lu,%lu,%lu b%lu "
         "l%lu addr%lu ms%lu ps%u vs%u",
         f, fn, count, stride, (unsigned)fmt, v.X, v.Y, v.Width, v.Height, s.Width, s.Height, ts.Width,
         ts.Height, (unsigned)ts.Format, ts.Usage, old.Width, old.Height, min, mag, alpha, cut, cmp, blend,
         lighting, addr, aa, !!shader, !!vertex);
    if (data && stride >= 20 && stride <= 64 && (n < 10 || ts.Usage || s.Width == 2560)) {
        const float *q = data, *w = (const float *)((const BYTE *)data + stride),
                    *e = (const float *)((const BYTE *)data + stride * 2);
        unsigned z = stride / 4;
        note(a, "  XY %.2f %.2f %.2f %.2f %.2f %.2f UV %.4f %.4f %.4f %.4f %.4f %.4f", q[0], q[1], w[0], w[1],
             e[0], e[1], q[z - 2], q[z - 1], w[z - 2], w[z - 1], e[z - 2], e[z - 1]);
    }
}
