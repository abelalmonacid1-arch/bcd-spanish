#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Verify the exact COM flood is sampled without changing other PE debug writes.

Compiles unixcall_wine_dbg_write and ios_skip_repeated_com_log from the committed wine/dlls/ntdll/unix/debug.c, with and
without WINE_IOS, and replays the Great Ace Attorney flood and unrelated writes through them.
"""

from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
DEBUG_C = (ROOT / "wine/dlls/ntdll/unix/debug.c").read_text()
start = DEBUG_C.index("#ifdef WINE_IOS\n/* madeira-bcd: ios_steam_api_dbg_hook")
function = DEBUG_C.index("NTSTATUS unixcall_wine_dbg_write( void *args )\n{", start)
debug_write = DEBUG_C[start:DEBUG_C.index("\n}\n", function) + 3]
assert debug_write.count("ios_skip_repeated_com_log") == 2
assert "    if (ios_skip_repeated_com_log( params->str, params->len )) return params->len;\n" \
       "    int ret = write( 2, params->str, params->len );\n" \
       "    ios_steam_api_dbg_hook( params->str, params->len );" in debug_write
patched = debug_write

before = r"""
#include <assert.h>
#include <pthread.h>
#include <stdbool.h>
#include <string.h>
#define BOOL bool
#define FALSE false
typedef int NTSTATUS;
#define write check_write
struct wine_dbg_write_params { const char *str; unsigned int len; };
static unsigned int writes, calls, fail_write;
static int check_write(int fd, const char *str, unsigned int len)
{
    assert(fd == 2 && str && len);
    ++writes;
    return fail_write ? -1 : (int)len;
}
void ios_steam_api_dbg_hook(const char *str, unsigned int len)
{
    assert(str && len && calls < writes);
    ++calls;
}
"""
after = r"""
static int emit(const char *str)
{
    struct wine_dbg_write_params params = {str, (unsigned int)strlen(str)};
    return unixcall_wine_dbg_write(&params);
}
static void *fresh_thread(void *unused)
{
    (void)unused;
    for (unsigned int i = 0; i < 5; ++i)
        assert(emit("0110:err:ole:com_get_class_object apartment not initialised\n") > 0);
    return NULL;
}
int main(void)
{
    pthread_t thread;
    static const char original[] = "010c:err:ole:com_get_class_object apartment not initialised\n";
    static const char *const controls[] = {
        "010c:err:ole:CoGetContextToken apartment not initialised\n",
        "010c:fixme:ole:com_get_class_object apartment not initialised\n",
        "010c:err:ole:com_get_class_object apartment not initialised: 0x800401f0\n",
        "oops:err:ole:com_get_class_object apartment not initialised\n",
        "[exc] OutputDebugStringA: SteamAPI_Init()\n",
        "info\n010c:err:ole:com_get_class_object apartment not initialised\n",
    };
    for (unsigned int i = 0; i < 1751748; ++i)
        assert(emit(original) == (int)sizeof(original) - 1);
#ifdef WINE_IOS
    assert(writes == 22 && calls == 22);
#else
    assert(writes == 1751748 && calls == 0);
#endif
    const unsigned int before_thread = writes;
    assert(pthread_create(&thread, NULL, fresh_thread, NULL) == 0);
    assert(pthread_join(thread, NULL) == 0);
#ifdef WINE_IOS
    assert(writes == before_thread + 4);
#else
    assert(writes == before_thread + 5);
#endif
    for (unsigned int i = 0; i < sizeof(controls) / sizeof(controls[0]); ++i)
    {
        const unsigned int before = writes;
        assert(emit(controls[i]) == (int)strlen(controls[i]));
        assert(writes == before + 1);
    }
    fail_write = 1;
    assert(emit("unrelated write failure\n") == -1);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="bcd-com-log-") as temporary:
    source = Path(temporary) / "replay.c"
    program = source.with_suffix("")
    source.write_text(before + patched + after)
    for flags in ([], ["-DWINE_IOS"]):
        subprocess.run(["clang", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", "-pthread", *flags,
                        str(source), "-o", str(program)], check=True)
        subprocess.run([str(program)], check=True)

print("check-com-log-flood: PASS (22/1751748 repeated lines, other writes and return values preserved)")
