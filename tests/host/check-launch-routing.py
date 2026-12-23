#!/usr/bin/env python3
"""WoW64 launch routing in WineProcessBridge.m; no Wine, no app build.

Compiles the production madeira_pe_machine and madeira_target_machine against synthetic
PE files and a fake bundle.
"""
from pathlib import Path
import subprocess, tempfile

root = Path(__file__).resolve().parents[2]
src = (root / "app/Madeira/WineProcessBridge.m").read_text().replace("\r\n", "\n")

def function(source, start):
    a = source.index(start); b = source.index("{", a); depth = 1; c = b + 1
    while depth:
        depth += (source[c] == "{") - (source[c] == "}"); c += 1
    return source[a:c]

# ---- the machine probe
pe_machine = function(src, "static uint16_t madeira_pe_machine(")
target = function(src, "static uint16_t madeira_target_machine(")
target = target.replace("NSString *bundle", "const char *bundle").replace("bundle.fileSystemRepresentation", "bundle")
code = r"""
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <limits.h>
#include <assert.h>
""" + pe_machine + "\n" + target + r"""
int main(int argc, char **argv)
{
    const char *d = argv[1];
    char prefix[PATH_MAX], bundle[PATH_MAX], p[PATH_MAX];
    snprintf(prefix, sizeof(prefix), "%s/prefix", d);
    snprintf(bundle, sizeof(bundle), "%s/bundle", d);
    snprintf(p, sizeof(p), "%s/pe32.exe", d);     assert(madeira_pe_machine(p) == 0x14c);
    snprintf(p, sizeof(p), "%s/pe64.exe", d);     assert(madeira_pe_machine(p) == 0x8664);
    snprintf(p, sizeof(p), "%s/text.exe", d);     assert(madeira_pe_machine(p) == 0);
    snprintf(p, sizeof(p), "%s/short.exe", d);    assert(madeira_pe_machine(p) == 0);
    snprintf(p, sizeof(p), "%s/badlfa.exe", d);   assert(madeira_pe_machine(p) == 0);
    snprintf(p, sizeof(p), "%s/missing.exe", d);  assert(madeira_pe_machine(p) == 0);
    assert(madeira_pe_machine(NULL) == 0 && madeira_pe_machine("") == 0);
    /* full paths under drive_c, backslashes and spaces */
    assert(madeira_target_machine("C:\\Program Files\\App Dir\\app32.exe", prefix, bundle) == 0x14c);
    assert(madeira_target_machine("c:\\Program Files\\App Dir\\app64.exe", prefix, bundle) == 0x8664);
    assert(madeira_target_machine("C:\\Program Files\\App Dir\\none.exe", prefix, bundle) == 0);
    /* other forms are not probed */
    assert(madeira_target_machine("D:\\app32.exe", prefix, bundle) == 0);
    assert(madeira_target_machine("\\Program Files\\App Dir\\app32.exe", prefix, bundle) == 0);
    /* bare names: a name in a 64-bit farm is 64-bit even if i386-windows has it too */
    assert(madeira_target_machine("both.exe", prefix, bundle) == 0);
    assert(madeira_target_machine("only32.exe", prefix, bundle) == 0x14c);
    assert(madeira_target_machine("nowhere.exe", prefix, bundle) == 0);
    puts("probe ok");
    return 0;
}
"""

def pe(machine, lfanew=0x80):
    b = bytearray(lfanew + 24)
    b[0:2] = b"MZ"; b[0x3c:0x40] = lfanew.to_bytes(4, "little")
    b[lfanew:lfanew + 4] = b"PE\0\0"; b[lfanew + 4:lfanew + 6] = machine.to_bytes(2, "little")
    return bytes(b)

with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    (t / "pe32.exe").write_bytes(pe(0x14c)); (t / "pe64.exe").write_bytes(pe(0x8664))
    (t / "text.exe").write_bytes(b"not a PE file at all, just some text" * 4)
    (t / "short.exe").write_bytes(b"MZ\0\0")
    bad = bytearray(pe(0x14c)); bad[0x3c:0x40] = (32 << 20).to_bytes(4, "little"); (t / "badlfa.exe").write_bytes(bad)
    app = t / "prefix/drive_c/Program Files/App Dir"; app.mkdir(parents=True)
    (app / "app32.exe").write_bytes(pe(0x14c)); (app / "app64.exe").write_bytes(pe(0x8664))
    for farm in ["aarch64-windows", "arm64ec-windows", "i386-windows"]:
        (t / "bundle" / farm).mkdir(parents=True)
    (t / "bundle/aarch64-windows/both.exe").write_bytes(pe(0xaa64))
    (t / "bundle/i386-windows/both.exe").write_bytes(pe(0x14c))
    (t / "bundle/i386-windows/only32.exe").write_bytes(pe(0x14c))
    c = t / "check.c"; exe = t / "check"; c.write_text(code)
    subprocess.run(["cc", "-std=gnu11", "-O1", "-g", "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                    "-Werror=implicit-function-declaration", str(c), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe), str(t)], check=True, capture_output=True, text=True)
    assert "probe ok" in out.stdout, out.stdout + out.stderr
print("PASS: PE machine probe: PE32/PE32+/non-PE/truncated/huge e_lfanew; drive_c paths; bare names prefer the 64-bit farms")
