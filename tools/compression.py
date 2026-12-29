"""Offline block compression matching the game's Windows x86 runtime."""

import threading
from ctypes import (
    POINTER,
    WinDLL,
    WinError,
    byref,
    c_int,
    c_size_t,
    c_uint,
    c_void_p,
    create_string_buffer,
    get_last_error,
)

api = WinDLL("cabinet.dll", use_last_error=True, winmode=0x800)
handler = c_void_p
size = c_size_t
for n, args in {
    "CreateCompressor": [c_uint, c_void_p, POINTER(handler)],
    "CreateDecompressor": [c_uint, c_void_p, POINTER(handler)],
    "Compress": [handler, c_void_p, size, c_void_p, size, POINTER(size)],
    "Decompress": [handler, c_void_p, size, c_void_p, size, POINTER(size)],
    "CloseCompressor": [handler],
    "CloseDecompressor": [handler],
    "ResetCompressor": [handler],
    "ResetDecompressor": [handler],
}.items():
    f = getattr(api, n)
    f.argtypes = args
    f.restype = c_int


class Context:
    def __init__(self, algo):
        self.enc = handler()
        self.dec = handler()
        if not api.CreateCompressor(algo, None, byref(self.enc)) or not api.CreateDecompressor(
            algo, None, byref(self.dec)
        ):
            raise WinError(get_last_error())

    def __del__(self):
        if self.enc:
            api.CloseCompressor(self.enc)
        if self.dec:
            api.CloseDecompressor(self.dec)

    def compress(self, data):
        n = size()
        dest = create_string_buffer(len(data) + len(data) // 16 + 4096)
        if not api.Compress(self.enc, data, len(data), dest, len(dest), byref(n)):
            raise WinError(get_last_error())
        return dest[: n.value]

    def decompress(self, data, length):
        n = size()
        dest = create_string_buffer(length)
        if not api.Decompress(self.dec, data, len(data), dest, length, byref(n)):
            raise WinError(get_last_error())
        if n.value != length:
            raise ValueError("Incorrect decoded length")
        return dest.raw


local = threading.local()


def coder(algo=4):
    cs = local.__dict__
    if algo not in cs:
        cs[algo] = Context(algo)
    return cs[algo]
