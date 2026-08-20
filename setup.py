# setup.py exists only to declare the C extension module; all package
# metadata lives in pyproject.toml (setuptools merges both).
import glob
import os
import subprocess
import sys
import sysconfig

from setuptools import Extension, setup

# The whole stack (MIRACL, proxylib, the extension) is C++; make sure the
# same compiler front-end is used for compiling and linking.  Values already
# present in the environment win, so they can be overridden.
os.environ.setdefault("CC", "g++")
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

# When installing from an sdist (e.g. `pip install proxy-recrypt`), the static
# archives don't exist yet — build them from the vendored sources first.
_here = os.path.dirname(os.path.abspath(__file__))
_archives = [
    os.path.join(_here, "external", "proxylib", "proxylib.a"),
    os.path.join(_here, "external", "miracl", "miracl.a"),
]
if not all(os.path.exists(a) for a in _archives):
    script = os.path.join(_here, "build_native.sh")
    if os.path.exists(script):
        subprocess.run(["bash", script, "--libs-only"], check=True, cwd=_here)

module = Extension(
    "proxy_recrypt._native",
    language="c++",
    sources=sorted(glob.glob("src/*.cpp")),
    include_dirs=include_dirs,
    # Static archives produced by ./build_native.sh.  Order matters:
    # proxylib.a references symbols from miracl.a.
    extra_objects=[
        "external/proxylib/proxylib.a",
        "external/miracl/miracl.a",
    ],
    extra_compile_args=["-fPIC"],
)

setup(ext_modules=[module])
