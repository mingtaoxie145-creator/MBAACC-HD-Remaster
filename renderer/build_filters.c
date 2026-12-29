#define COBJMACROS
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3dcompiler.h>
#include <stdio.h>
int main(int argc, char **argv) {
    if (argc != 3)
        return 1;
    FILE *f = fopen(argv[1], "rb");
    if (!f)
        return 1;
    fseek(f, 0, SEEK_END);
    long count = ftell(f);
    rewind(f);
    char *b = malloc(count);
    if (!b || fread(b, 1, count, f) != (unsigned long)count)
        return 2;
    fclose(f);
    FILE *o = fopen(argv[2], "wb");
    if (!o)
        return 3;
    const char *funcs[] = {"sprite", "resolve"};
    for (unsigned i = 0; i < sizeof(funcs) / sizeof(*funcs); i++) {
        ID3DBlob *code = NULL, *messages = NULL;
        HRESULT hr = D3DCompile(b, count, "filters.hlsl", NULL, NULL, funcs[i], "ps_3_0",
                                D3DCOMPILE_OPTIMIZATION_LEVEL3, 0, &code, &messages);
        if (messages) {
            fprintf(stderr, "%s\n", (char *)ID3D10Blob_GetBufferPointer(messages));
            ID3D10Blob_Release(messages);
        }
        if (FAILED(hr) || !code)
            return 4;
        DWORD *p = ID3D10Blob_GetBufferPointer(code);
        SIZE_T n = ID3D10Blob_GetBufferSize(code) / 4;
        printf("ps_3_0 %s: %u words\n", funcs[i], (unsigned)n);
        fprintf(o, "static const DWORD program_%s[]={", funcs[i]);
        for (size_t j = 0; j < n; j++)
            fprintf(o, "%s0x%08lxu,", j % 8 ? "" : "\n", p[j]);
        fprintf(o, "\n};\n");
        ID3D10Blob_Release(code);
    }
    free(b);
    fclose(o);
    return 0;
}
