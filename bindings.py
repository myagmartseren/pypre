from pathlib import Path

from cffi import FFI

builder = FFI()
header = Path("include/proxy_recrypt.h").read_text()
builder.cdef(header.split("/* BEGIN CFFI */")[1].split("/* END CFFI */")[0])
builder.set_source(
    "proxy_recrypt._payload",
    '#include "proxy_recrypt.h"',
    sources=["src/payload.c"],
    include_dirs=["include"],
    libraries=["crypto"],
    extra_compile_args=["-std=c11"],
)
