#!/usr/bin/env bash
#
# build_native.sh: build the native dependencies (MIRACL and proxylib) as
# static archives with -fPIC, then build the proxy_recrypt._native Python
# extension in-place (into the proxy_recrypt/ package directory).
#
# Why not just run the stock build scripts?
#   * miracl's `linux64` script compiles WITHOUT -fPIC.  Those objects cannot
#     be linked into a Python shared object (R_X86_64_32S relocation errors),
#     so this script replicates the linux64 compile list with -fPIC added.
#   * The vendored external/miracl/mirdef.h defines MR_CPP, which makes big.h
#     include miracl.h WITHOUT an extern "C" wrapper.  To keep symbol linkage
#     consistent across miracl.a, proxylib.a and the extension module, the
#     MIRACL C sources are compiled as C++ here (g++ -x c++).  For the same
#     reason we intentionally do NOT run `cp mirdef.h64 mirdef.h` from the
#     linux64 script: that would clobber the vendored configuration.
#   * The linux64 script also builds a number of demo/test programs; none of
#     them are needed for miracl.a, so they are skipped entirely.
#
# Requirements: g++, ar, python3 with setuptools and the CPython development
# headers (see README.md if Python.h is not in the default include path).
#
# Usage: ./build_native.sh [--libs-only]
#   --libs-only  build miracl.a and proxylib.a but skip the Python extension
#                (used by setup.py when installing from an sdist).

set -euo pipefail

LIBS_ONLY=0
[ "${1:-}" = "--libs-only" ] && LIBS_ONLY=1

ROOT="$(cd "$(dirname "$0")" && pwd)"
CXX="${CXX:-g++}"
AR="${AR:-ar}"
PYTHON="${PYTHON:-python3}"
FLAGS="-m64 -O2 -fPIC"

MIRACL_DIR="$ROOT/external/miracl"
PROXYLIB_DIR="$ROOT/external/proxylib"

# The .c compile list from miracl's linux64 script (order preserved).
MIRACL_C_SOURCES="mrcore mrarth0 mrarth1 mrarth2 mralloc mrsmall mrio1 mrio2 \
mrgcd mrjack mrxgcd mrarth3 mrbits mrrand mrprime mrcrt mrscrt mrmonty \
mrpower mrsroot mrcurve mrfast mrshs mrshs256 mrshs512 mrsha3 mrfpe mraes \
mrgcm mrlucas mrzzn2 mrzzn2b mrzzn3 mrzzn4 mrecn2 mrstrong mrbrick mrebrick \
mrec2m mrgf2m mrflash mrfrnd mrdouble mrround mrbuild mrflsh1 mrpi mrflsh2 \
mrflsh3 mrflsh4 mrmuldv"

# The C++ wrapper classes that proxylib's Makefile links into proxylib.a.
MIRACL_CPP_SOURCES="big zzn zzn2 ecn"

echo "== [1/3] Building MIRACL (miracl.a) with -fPIC =="
cd "$MIRACL_DIR"
# Note: mirdef.h is already the 64-bit configuration (mirdef.h64 + MR_CPP)
# and mrmuldv.c is already mrmuldv.g64, so no `cp` steps are needed.
objs=""
for f in $MIRACL_C_SOURCES; do
    $CXX -x c++ -c $FLAGS "$f.c" -o "$f.o"
    objs="$objs $f.o"
done
rm -f miracl.a
$AR rcs miracl.a $objs
rm -f $objs
for f in $MIRACL_CPP_SOURCES; do
    $CXX -c $FLAGS "$f.cpp" -o "$f.o"
done

echo "== [2/3] Building proxylib (proxylib.a) with -fPIC =="
cd "$PROXYLIB_DIR"
for f in proxylib_utilities proxylib_pre1 proxylib_pre2 proxylib_benchmark; do
    $CXX -c $FLAGS -I"$MIRACL_DIR" "$f.cpp" -o "$f.o"
done
rm -f proxylib.a
$AR rcs proxylib.a \
    proxylib_utilities.o proxylib_pre1.o proxylib_pre2.o proxylib_benchmark.o \
    "$MIRACL_DIR/zzn.o" "$MIRACL_DIR/zzn2.o" "$MIRACL_DIR/big.o" "$MIRACL_DIR/ecn.o"

if [ "$LIBS_ONLY" = "1" ]; then
    echo "== Done (libs only) =="
    exit 0
fi

echo "== [3/3] Building the proxy_recrypt._native extension (in-place) =="
cd "$ROOT"
# Drops _native*.so into the proxy_recrypt/ package directory.
$PYTHON setup.py build_ext --inplace

echo "== Import check =="
# Import the extension directly (the full proxy_recrypt package additionally
# needs the `cryptography` dependency, installed by `pip install .`).
$PYTHON -c "import sys; sys.path.insert(0, 'proxy_recrypt'); import _native; print('extension built OK:', _native.__file__)"
