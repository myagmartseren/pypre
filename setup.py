import glob
import os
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

module = Extension(
    "pypre",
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

setup(
    name="pypre",
    version="0.1.0",
    license="Apache",
    author="Myagmartseren",
    author_email="myagmartseren7@gmail.com",
    description="Proxy Re-encryption Python library",
    url="https://github.com/myagmartseren/pre_python",
    ext_modules=[module],
)
