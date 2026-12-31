#!/bin/sh
# No network. Test the fatal signal path in an isolated child.
set -eu
ulimit -c 0
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export XDG_STATE_HOME="$tmp/state" HOME="$tmp/home" OPENBHD_CRASH_REPORTS=1
unset STATE_DIRECTORY
cat > "$tmp/probe.cpp" <<'CPP'
#include "crash.hpp"
#include <cassert>
#include <csignal>
#include <sys/prctl.h>
int main(int argc, char **) {
    assert(prctl(PR_SET_DUMPABLE, 0) == 0);
    crash::start();
#ifndef OPENBHD_NO_REPORTS
    if (argc == 2) {
        raise(SIGABRT);
        return 9;
    }
    if (argc == 3) {
        assert(crash::pending());
        assert(crash::preview().find("abort") != std::string::npos);
        const auto data = crash::payload();
        for (auto word : {"PRIVATE_VALUE", "HOME", "server_name", "ip_address", "stacktrace",
                          "user", "breadcrumbs", "PRIVATE_PATH"})
            assert(data.find(word) == std::string::npos);
        return crash::review();
    }
#else
    (void)argc;
#endif
    assert(!crash::pending());
}
CPP
cxx="${CXX:-g++}"
"$cxx" -std=c++17 -Wall -Wextra -Werror -I"$1" "$tmp/probe.cpp" -lcurl -o "$tmp/probe"
"$cxx" -std=c++17 -Wall -Wextra -Werror -I"$1" -DOPENBHD_NO_REPORTS "$tmp/probe.cpp" -o "$tmp/off"
"$tmp/off"
if grep -aFq 'sentry.io' "$tmp/off"; then exit 1; fi
OPENBHD_CRASH_REPORTS=0 "$tmp/probe"
test ! -e "$XDG_STATE_HOME"
mkdir "$tmp/other"
ln -s "$tmp/other" "$tmp/redirect"
XDG_STATE_HOME="$tmp/redirect/state" "$tmp/probe"
XDG_STATE_HOME="$tmp/other/../escape" "$tmp/probe"
test ! -e "$tmp/other/state"
test ! -e "$tmp/escape"
status=0
"$tmp/probe" fault || status=$?
test "$status" = 134
record="$XDG_STATE_HOME/OpenBHD/$2.fault"
test "$(stat -c '%a:%s' "$record")" = 600:1
OPENBHD_CRASH_REPORTS=0 "$tmp/probe"
printf 'PRIVATE_VALUE' >> "$record"
printf '\n' | PRIVATE_VALUE=PRIVATE_PATH "$tmp/probe" review PRIVATE_VALUE
printf 'DELETE\n' | "$tmp/probe" review PRIVATE_VALUE
"$tmp/probe"
printf '\377' > "$record"
"$tmp/probe"
mv "$record" "$tmp/target"
ln -s "$tmp/target" "$record"
"$tmp/probe"
echo "Crash privacy and local review passed for $2"
