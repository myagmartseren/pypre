# setup.py exists only to declare the C extension module; all package
# metadata lives in pyproject.toml (setuptools merges both).
import os
import subprocess
import sys
import sysconfig

from setuptools import Extension, setup
from setuptools.command.build_ext import build_ext

os.environ.setdefault("CXX", "g++")

include_dirs = ["external/miracl", "external/proxylib"]

# On systems where the CPython development headers are not installed in the
# default location, fall back to a user-local copy (e.g. headers extracted to
# ~/.local/include/python3.X).  Alternatively, export CPATH before building.
_default_include = sysconfig.get_paths()["include"]
if not os.path.exists(os.path.join(_default_include, "Python.h")):
    _local_include = os.path.expanduser(
        "~/.local/include/python%d.%d" % sys.version_info[:2]
    )
    if os.path.exists(os.path.join(_local_include, "Python.h")):
        include_dirs.append(_local_include)
        # Debian/Ubuntu multi-arch: pyconfig.h includes
        # <x86_64-linux-gnu/pythonX.Y/pyconfig.h>, resolved from the parent
        # include directory.
        include_dirs.append(os.path.dirname(_local_include))

class BuildNative(build_ext):
    """Defer compilation until wheel or in-place builds, never metadata queries."""

    def run(self):
        root = os.path.dirname(os.path.abspath(__file__))
        if not all(os.path.exists(os.path.join(root, path)) for path in module.extra_objects):
            subprocess.run(["bash", "build_native.sh", "--libs-only"], check=True, cwd=root)
        super().run()


module = Extension(
    "proxy_recrypt._native",
    language="c++",
    sources=["src/native.cpp"],
    include_dirs=include_dirs,
    # Static archives produced by ./build_native.sh.  Order matters:
    # proxylib.a references symbols from miracl.a.
    extra_objects=[
        "external/proxylib/proxylib.a",
        "external/miracl/miracl.a",
    ],
    extra_compile_args=["-fPIC"],
)

setup(cmdclass={"build_ext": BuildNative}, ext_modules=[module], cffi_modules=["bindings.py:builder"])
