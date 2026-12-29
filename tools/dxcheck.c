/* Reproduce the MBAACC texture decode on Windows x86. No game executable or saved data required. */
#define COBJMACROS
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <d3d9.h>
#include <d3dx9.h>
#include "texture_id.h"

int wmain(int argc, wchar_t **argv) {
    if (argc != 3)
        return 2;
    FILE *fi = _wfopen(argv[1], L"rb"), *fo = _wfopen(argv[2], L"wb");
    if (!fi || !fo)
        return 3;
    IDirect3D9 *api = Direct3DCreate9(D3D_SDK_VERSION);
    if (!api)
        return 4;
    HWND target = CreateWindowExW(0, L"STATIC", L"MBAACC texture validation", WS_POPUP, 0, 0, 32, 32, NULL,
                                  NULL, GetModuleHandleW(NULL), NULL);
    if (!target)
        return 5;
    D3DPRESENT_PARAMETERS pp = {0};
    pp.Windowed = TRUE;
    pp.SwapEffect = D3DSWAPEFFECT_DISCARD;
    pp.BackBufferWidth = pp.BackBufferHeight = 32;
    pp.hDeviceWindow = target;
    pp.PresentationInterval = D3DPRESENT_INTERVAL_IMMEDIATE;
    IDirect3DDevice9 *dev = NULL;
    HRESULT result =
        IDirect3D9_CreateDevice(api, 0, D3DDEVTYPE_HAL, target,
                                D3DCREATE_SOFTWARE_VERTEXPROCESSING | D3DCREATE_FPU_PRESERVE, &pp, &dev);
    if (FAILED(result)) {
        fprintf(stderr, "D3D HRESULT %08x\n", (unsigned)result);
        return 6;
    }
    char path[1024];
    unsigned count = 0, errors = 0;
    while (fgets(path, sizeof(path), fi)) {
        path[strcspn(path, "\n\r")] = 0;
        if (!*path)
            continue;
        BYTE *data = NULL;
        D3DXIMAGE_INFO info = {0};
        D3DSURFACE_DESC desc = {0};
        IDirect3DTexture9 *t = NULL;
        D3DLOCKED_RECT lock = {0};
        UINT rows = 0, bytes = 0;
        uint64_t full = 0, hash = 0;
        unsigned alpha = 0;
        DWORD amin = 255, amax = 0;
        WCHAR wide[1024];
        HRESULT hr = E_FAIL;
        FILE *f = NULL;
        if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, wide, 1024))
            goto finish;
        f = _wfopen(wide, L"rb");
        if (!f)
            goto finish;
        fseek(f, 0, SEEK_END);
        long size = ftell(f);
        rewind(f);
        if (size <= 0 || size > 80000000L)
            goto finish;
        data = malloc(size);
        if (!data || fread(data, 1, size, f) != (size_t)size)
            goto finish;
        hr = D3DXGetImageInfoFromFileInMemory(data, size, &info);
        if (FAILED(hr))
            goto finish;
        hr = D3DXCreateTextureFromFileInMemoryEx(dev, data, size, 0, 0, 1, 0, D3DFMT_UNKNOWN, D3DPOOL_MANAGED,
                                                 D3DX_FILTER_NONE, D3DX_FILTER_NONE, 0, &info, NULL, &t);
        if (FAILED(hr) || !t)
            goto finish;
        hr = IDirect3DTexture9_GetLevelDesc(t, 0, &desc);
        if (FAILED(hr))
            goto finish;
        if (!scanlines(desc.Format, desc.Width, desc.Height, &rows, &bytes))
            goto finish;
        hr = IDirect3DTexture9_LockRect(t, 0, &lock, NULL, D3DLOCK_READONLY);
        if (FAILED(hr))
            goto finish;
        full = fingerprint(&lock, rows, bytes);
        if (desc.Width == info.Width && desc.Height == info.Height)
            hash = full;
        else if (info.Width <= desc.Width && info.Height <= desc.Height &&
                 scanlines(desc.Format, info.Width, info.Height, &rows, &bytes))
            hash = fingerprint(&lock, rows, bytes);
        if ((desc.Format == D3DFMT_A8R8G8B8 || desc.Format == D3DFMT_X8R8G8B8) && hash) {
            for (UINT y = 0; y < info.Height; y++) {
                const BYTE *row = (BYTE *)lock.pBits + y * lock.Pitch;
                for (UINT x = 0; x < info.Width; x++) {
                    DWORD a = row[4 * x + 3];
                    if (a < amin)
                        amin = a;
                    if (a > amax)
                        amax = a;
                    if (a > 0 && a < 255)
                        alpha++;
                }
            }
        }
        IDirect3DTexture9_UnlockRect(t, 0);
    finish:
        if (f)
            fclose(f);
        if (t)
            IDirect3DTexture9_Release(t);
        if (data)
            free(data);
        fprintf(fo, "%u\t%08x\t%u\t%u\t%u\t%u\t%u\t%u\t%016llx\t%016llx\t%u\t%u\t%u\n", count, (unsigned)hr,
                info.Width, info.Height, (unsigned)info.Format, desc.Width, desc.Height, (unsigned)desc.Format,
                (unsigned long long)hash, (unsigned long long)full, (unsigned)amin, (unsigned)amax, alpha);
        if (!hash || FAILED(hr)) {
            if (errors < 20)
                fprintf(stderr, "skipped %s (%08x)\n", path, (unsigned)hr);
            errors++;
        }
        if ((++count % 500) == 0) {
            printf("D3D checked %u\n", count);
            fflush(stdout);
            fflush(fo);
        }
    }
    fclose(fi);
    fclose(fo);
    IDirect3DDevice9_Release(dev);
    IDirect3D9_Release(api);
    DestroyWindow(target);
    printf("verified %u skipped %u\n", count - errors, errors);
    return errors ? 7 : 0;
}
