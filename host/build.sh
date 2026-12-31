#!/bin/sh
set -eu
engine=$(cd "${1:?Usage: sh host/build.sh PATH_TO_OPENBHD [OUTPUT_DIR]}/native" && pwd)
out=${2:-dist}
mkdir -p "$out"
out=$(cd "$out" && pwd)
cd "$(dirname "$0")"
cxx=${CXX:-g++}
tmp=$(mktemp -d "${TMPDIR:-/tmp}/openbhd-host.XXXXXXXX")
trap 'rm -f "$tmp"/*.o "$tmp"/*.d; rmdir "$tmp"' EXIT
flags='-std=c++17 -pthread -O2 -Wall -Wextra -ffp-contract=off'
case $("$cxx" -dumpmachine) in
    *mingw*) ext=.exe; libs='-static -lws2_32 -lwinmm -lgdi32 -Wl,--dynamicbase,--nxcompat,--high-entropy-va' ;;
    *) ext=; flags="$flags -fstack-protector-strong -fPIE"; libs='-pie -Wl,-z,relro,-z,now' ;;
esac
report_flags=
report_libs=
if [ "${OPENBHD_REPORTS:-1}" = 0 ]; then
    report_flags=-DOPENBHD_NO_REPORTS
elif [ "$ext" = .exe ]; then
    report_libs="-lwinhttp -lshell32"
else
    report_libs=-lcurl
    if [ -n "${SENTRY_NATIVE_DIR:-}" ]; then
        report_flags="-DOPENBHD_NATIVE_SDK -DSENTRY_BUILD_STATIC"
        export CPLUS_INCLUDE_PATH="$SENTRY_NATIVE_DIR/include${CPLUS_INCLUDE_PATH:+:$CPLUS_INCLUDE_PATH}"
        export LIBRARY_PATH="$SENTRY_NATIVE_DIR/lib${LIBRARY_PATH:+:$LIBRARY_PATH}"
        report_libs="$report_libs -lsentry -lunwind -ldl"
    fi
fi
make -C "$engine" -r -s -j "${JOBS:-2}" -f check.mk CXX="$cxx" CXXFLAGS="$flags" out="$tmp" \
    "$tmp/scene.o" "$tmp/runtime.o" "$tmp/events.o" "$tmp/routes.o" \
    "$tmp/landscape.o" "$tmp/wac.o" "$tmp/world.o"
# The only split arguments are fixed flags selected above.
# shellcheck disable=SC2086
"$cxx" $flags $report_flags -I"$engine" main.cpp "$tmp"/*.o $libs $report_libs -o "$out/openbhd-host$ext"
if [ "${BUILD_PEER:-0}" = 1 ]; then
    # shellcheck disable=SC2086
    "$cxx" $flags -I"$engine" bot_peer.cpp "$tmp"/*.o $libs -o "$out/bot-peer$ext"
    # shellcheck disable=SC2086
    "$cxx" $flags -I"$engine" "$engine/coop_tests.cpp" "$tmp"/*.o $libs -o "$out/test-peer$ext"
fi
