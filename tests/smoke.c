/* A disposable x86 test host for the compiled DLL. No game files are needed.
   The host name in build/smoke exercises the renderer's application-name guard. */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <d3d9.h>
#include <stdio.h>
#include <string.h>

#define CHECK(x)                                                                                               \
    do {                                                                                                       \
        if (!(x)) {                                                                                            \
            fprintf(stderr, "Check at line %d failed: %s\n", __LINE__, #x);                                    \
            return 1;                                                                                          \
        }                                                                                                      \
    } while (0)
#define OK(x) CHECK(SUCCEEDED(x))

typedef struct {
    float x, y, z, w;
    DWORD tint, add;
    float u, v;
} Point;
static HRESULT draw(IDirect3DDevice9 *dev, IDirect3DTexture9 *t, float w, float h, float u, float v) {
    HRESULT hr = IDirect3DDevice9_SetTexture(dev, 0, (IDirect3DBaseTexture9 *)t);
    if (FAILED(hr))
        return hr;
    Point vertices[] = {{0, 0, .3f, 1, 0xffffffff, 0, 0, 0},
                        {w, 0, .3f, 1, 0xffffffff, 0, u, 0},
                        {0, h, .3f, 1, 0xffffffff, 0, 0, v},
                        {w, h, .3f, 1, 0xffffffff, 0, u, v}};
    WORD indices[] = {0, 1, 2, 2, 1, 3};
    return IDirect3DDevice9_DrawIndexedPrimitiveUP(dev, D3DPT_TRIANGLELIST, 0, 4, 2, indices, D3DFMT_INDEX16,
                                                   vertices, sizeof(Point));
}

int main(void) {
    WCHAR path[MAX_PATH];
    CHECK(GetModuleFileNameW(NULL, path, MAX_PATH) < MAX_PATH);
    WCHAR *name = wcsrchr(path, L'\\');
    CHECK(name && name - path < MAX_PATH - 35);
    *name = 0;
    CHECK(SetCurrentDirectoryW(path));
    HMODULE module = LoadLibraryW(L".\\d3d9.dll");
    CHECK(module);
    IDirect3D9 *(WINAPI * factory)(UINT) = (void *)GetProcAddress(module, "Direct3DCreate9");
    CHECK(factory);
    IDirect3D9 *api = factory(D3D_SDK_VERSION);
    CHECK(api);
    HWND window = CreateWindowExW(0, L"STATIC", L"HD smoke test", WS_POPUP, 0, 0, 32, 32, NULL, NULL,
                                  GetModuleHandleW(NULL), NULL);
    CHECK(window);
    D3DPRESENT_PARAMETERS pp = {0};
    pp.Windowed = TRUE;
    pp.SwapEffect = D3DSWAPEFFECT_DISCARD;
    pp.BackBufferWidth = 2560;
    pp.BackBufferHeight = 1440;
    pp.hDeviceWindow = window;
    pp.PresentationInterval = D3DPRESENT_INTERVAL_IMMEDIATE;
    pp.EnableAutoDepthStencil = TRUE;
    pp.AutoDepthStencilFormat = D3DFMT_D16;
    IDirect3DDevice9 *dev = NULL;
    OK(IDirect3D9_CreateDevice(api, 0, D3DDEVTYPE_HAL, window,
                               D3DCREATE_SOFTWARE_VERTEXPROCESSING | D3DCREATE_FPU_PRESERVE, &pp, &dev));
    IDirect3DSurface9 *bb = NULL, *plane = NULL, *logical = NULL;
    IDirect3DTexture9 *rt[4], *sprite = NULL;
    OK(IDirect3DDevice9_GetRenderTarget(dev, 0, &bb));
    for (int i = 0; i < 4; i++)
        OK(IDirect3DDevice9_CreateTexture(dev, 2048, 1024, 1, D3DUSAGE_RENDERTARGET, D3DFMT_X8R8G8B8,
                                          D3DPOOL_DEFAULT, &rt[i], NULL));
    OK(IDirect3DTexture9_GetSurfaceLevel(rt[0], 0, &plane));
    OK(IDirect3DDevice9_CreateTexture(dev, 32, 32, 1, 0, D3DFMT_A1R5G5B5, D3DPOOL_MANAGED, &sprite, NULL));
    D3DLOCKED_RECT rect = {0};
    OK(IDirect3DTexture9_LockRect(sprite, 0, &rect, NULL, 0));
    for (int y = 0; y < 32; y++)
        for (int x = 0; x < 32; x++)
            ((WORD *)((BYTE *)rect.pBits + y * rect.Pitch))[x] = x >= y ? 0xffff : 0x8000;
    OK(IDirect3DTexture9_UnlockRect(sprite, 0));
    OK(IDirect3DDevice9_SetFVF(dev, D3DFVF_XYZRHW | D3DFVF_DIFFUSE | D3DFVF_SPECULAR | D3DFVF_TEX1));
    OK(IDirect3DDevice9_SetRenderState(dev, D3DRS_CULLMODE, D3DCULL_NONE));
    OK(IDirect3DDevice9_SetRenderState(dev, D3DRS_LIGHTING, FALSE));
    OK(IDirect3DDevice9_SetRenderState(dev, D3DRS_ZENABLE, FALSE));
    OK(IDirect3DDevice9_SetRenderTarget(dev, 0, plane));
    OK(IDirect3DDevice9_GetRenderTarget(dev, 0, &logical));
    CHECK(logical == plane);
    IDirect3DSurface9_Release(logical);
    D3DVIEWPORT9 viewport = {0};
    OK(IDirect3DDevice9_GetViewport(dev, &viewport));
    CHECK(viewport.Width == 2048 && viewport.Height == 1024);
    OK(IDirect3DDevice9_Clear(dev, 0, NULL, D3DCLEAR_TARGET, 0xff224466, 1, 0));
    OK(IDirect3DDevice9_BeginScene(dev));
    OK(draw(dev, sprite, 640, 480, 1, 1));
    OK(IDirect3DDevice9_SetTexture(dev, 0, NULL));
    OK(IDirect3DDevice9_SetRenderTarget(dev, 0, bb));
    OK(draw(dev, rt[0], 1920, 1440, 640.f / 2048, 480.f / 1024));
    OK(IDirect3DDevice9_EndScene(dev));
    D3DSURFACE_DESC desc = {0};
    OK(IDirect3DSurface9_GetDesc(bb, &desc));
    IDirect3DSurface9 *copy = NULL;
    OK(IDirect3DDevice9_CreateOffscreenPlainSurface(dev, 2560, 1440, desc.Format, D3DPOOL_SYSTEMMEM, &copy,
                                                    NULL));
    OK(IDirect3DDevice9_GetRenderTargetData(dev, bb, copy));
    OK(IDirect3DSurface9_LockRect(copy, &rect, NULL, D3DLOCK_READONLY));
    CHECK(((BYTE *)rect.pBits)[200 * rect.Pitch + 1600 * 4] > 230);
    CHECK(((BYTE *)rect.pBits)[1200 * rect.Pitch + 200 * 4] < 20);
    OK(IDirect3DSurface9_UnlockRect(copy));
    IDirect3DSurface9_Release(copy);
    OK(IDirect3DDevice9_Present(dev, NULL, NULL, NULL, NULL));
    OK(IDirect3DDevice9_SetTexture(dev, 0, NULL));
    IDirect3DTexture9_Release(sprite);
    IDirect3DSurface9_Release(plane);
    IDirect3DSurface9_Release(bb);
    for (int i = 0; i < 4; i++)
        IDirect3DTexture9_Release(rt[i]);
    OK(IDirect3DDevice9_Reset(dev, &pp));
    IDirect3DDevice9_Release(dev);
    IDirect3D9_Release(api);
    DestroyWindow(window);
    FILE *log = fopen("MBAACC_HD/display.log", "rb");
    CHECK(log);
    char status[8192] = {0};
    CHECK(fread(status, 1, sizeof(status) - 1, log) > 0);
    fclose(log);
    puts(status);
    CHECK(strstr(status, "internal=1920x1440 multiplier=3 AA=2 sprite=1 resolve=1"));
    CHECK(strstr(status, "canvas linked 4 targets") && strstr(status, "fighter colour edge smoothing on"));
    CHECK(strstr(status, "composite 1920x1440") && strstr(status, "errors=0") &&
          !strstr(status, "draw failure"));
    puts("PASS: 3x canvas, 2560x1440 backbuffer, sprite shader, composite readback and reset.");
    return 0;
}
