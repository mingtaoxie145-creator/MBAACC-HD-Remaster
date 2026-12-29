"""Generate an ordinary C implementation of the D3D9 COM interfaces from the SDK headers."""

import re
import sys
from pathlib import Path


def write_bindings(header, output):
    text = Path(header).read_text(encoding="utf-8")
    lines = ["/* The D3D9 and device methods defined by the Windows Direct3D 9 interfaces. */"]
    for interface, wrapper, prefix, num in (
        ("IDirect3D9", "Graphics", "g_", 17),
        ("IDirect3DDevice9", "Device", "d_", 119),
    ):
        start = text.index("DECLARE_INTERFACE_(" + interface + ",")
        api = text[start : text.index("};", start)]
        methods = re.findall(
            r"STDMETHOD(?:_\(([^,]+),\s*(\w+)\)|\((\w+)\))\(THIS(?:_\s+([^;]*))?\) PURE;", api, re.M
        )
        assert len(methods) == num
        names = []
        for r, n0, n1, args in methods:
            ret = r or "HRESULT"
            name = n0 or n1
            names.append(prefix + name)
            args = re.sub(r"\s+", " ", args)
            args = args.replace("D3DPRIMITIVETYPE,", "D3DPRIMITIVETYPE type,")
            if args.endswith("*"):
                args += " value"
            values = ", ".join(re.findall(r"(\w+)$", a)[0] for a in args.split(",") if a)
            signature = "static %s WINAPI %s%s(%s *iface%s)" % (
                ret,
                prefix,
                name,
                interface,
                (", " + args) if args else "",
            )
            if name in (
                "AddRef",
                "Release",
                "QueryInterface",
                "CreateDevice",
                "SetTexture",
                "Reset",
                "GetDirect3D",
                "Present",
                "CreateTexture",
                "GetTexture",
                "SetRenderTarget",
                "SetSamplerState",
                "DrawIndexedPrimitiveUP",
                "SetScissorRect",
                "SetViewport",
                "Clear",
                "StretchRect",
                "SetDepthStencilSurface",
                "CreateDepthStencilSurface",
                "GetRenderTargetData",
                "GetRenderTarget",
                "CreateRenderTarget",
                "ColorFill",
                "GetDepthStencilSurface",
                "SetPixelShader",
                "GetViewport",
                "GetScissorRect",
                "GetSamplerState",
            ):
                lines.append(signature + ";")
            else:
                lines += [signature + " {", f"    {interface} *inner=(({wrapper}*)iface)->real;"]
                if name in ("DrawPrimitiveUP", "DrawPrimitive", "DrawIndexedPrimitive"):
                    details = "data,stride" if "UP" in name else "NULL,0"
                    sz = {
                        "DrawPrimitiveUP": "primitive_count",
                        "DrawIndexedPrimitiveUP": "primitive_count",
                        "DrawPrimitive": "PrimitiveCount",
                        "DrawIndexedPrimitive": "primCount",
                    }[name]
                    lines += [
                        "#ifdef MBA_RENDER_STATS",
                        f'    record_draw((Device*)iface,"{name}",{details},{sz});',
                        "#endif",
                    ]
                lines += [
                    "    "
                    + ("return " if ret != "void" else "")
                    + "inner->lpVtbl->"
                    + name
                    + "(inner"
                    + ((", " + values) if args else "")
                    + ");",
                    "}",
                ]
        lines += [
            f"static {interface}Vtbl {prefix}table={{",
            ",\n".join("    " + n for n in names),
            "};",
        ]
    Path(output).write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: bindings.py D3D9_HEADER GENERATED_HEADER")
    write_bindings(*sys.argv[1:])
