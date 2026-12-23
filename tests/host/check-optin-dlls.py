#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_OPTIN_DLLS = sapi: the link the app makes for the opt-in SAPI DLL; no Wine runs.

madeira_link_sapi_optin from app/Madeira/WineProcessBridge.m is compiled on macOS and run on a temporary directory: it
installs Speech/Common/sapi.dll as a link to sapi-optin.dll, points a link of an older app at the current one, removes
only its own link, and leaves a user's own file or link alone.
"""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what)
    ok = ok and bool(cond)


bridge = (root / 'app/Madeira/WineProcessBridge.m').read_text()
if sys.platform == 'darwin' and shutil.which('clang'):
    function = re.search(r'static BOOL madeira_link_sapi_optin\(.*?\n\}', bridge, re.S)
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / 'sapi-path'
        harness = '#import <Foundation/Foundation.h>\n' + function.group() + r'''
int main(int argc, char **argv)
{
    @autoreleasepool {
        NSFileManager *fm = NSFileManager.defaultManager;
        NSString *root = [NSString stringWithUTF8String:argv[1]];
        NSString *sys = [root stringByAppendingPathComponent:@"system32"];
        NSString *src = [root stringByAppendingPathComponent:@"New.app/arm64ec-windows/sapi-optin.dll"];
        NSString *old = [root stringByAppendingPathComponent:@"Old.app/arm64ec-windows/sapi-optin.dll"];
        NSString *dst = [sys stringByAppendingPathComponent:@"Speech/Common/sapi.dll"];
        NSData *file = [@"payload" dataUsingEncoding:NSUTF8StringEncoding];
        [fm createDirectoryAtPath:src.stringByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:nil];
        if (![file writeToFile:src atomically:YES]) return 1;
        if (madeira_link_sapi_optin(fm, sys, src, NO) || [fm fileExistsAtPath:sys]) return 2;
        if (!madeira_link_sapi_optin(fm, sys, src, YES) ||
            ![[fm destinationOfSymbolicLinkAtPath:dst error:nil] isEqualToString:src]) return 3;
        if (madeira_link_sapi_optin(fm, sys, src, NO) || [fm destinationOfSymbolicLinkAtPath:dst error:nil]) return 4;
        if (![file writeToFile:dst atomically:YES]) return 5;
        if (madeira_link_sapi_optin(fm, sys, src, YES) || madeira_link_sapi_optin(fm, sys, src, NO) ||
            [fm destinationOfSymbolicLinkAtPath:dst error:nil] ||
            ![[NSData dataWithContentsOfFile:dst] isEqualToData:file]) return 6;
        if (![fm removeItemAtPath:dst error:nil] ||
            ![fm createSymbolicLinkAtPath:dst withDestinationPath:@"user-library.dll" error:nil]) return 7;
        if (madeira_link_sapi_optin(fm, sys, src, YES) || madeira_link_sapi_optin(fm, sys, src, NO) ||
            ![[fm destinationOfSymbolicLinkAtPath:dst error:nil] isEqualToString:@"user-library.dll"]) return 8;
        if (![fm removeItemAtPath:dst error:nil] ||
            ![fm createSymbolicLinkAtPath:dst withDestinationPath:old error:nil]) return 9;
        if (!madeira_link_sapi_optin(fm, sys, src, YES) ||
            ![[fm destinationOfSymbolicLinkAtPath:dst error:nil] isEqualToString:src]) return 10;
    }
    return 0;
}
'''
        b = subprocess.run(['clang', '-fobjc-arc', '-x', 'objective-c', '-', '-framework', 'Foundation', '-o', str(exe)],
                           input=harness, capture_output=True, text=True)
        check('the production SAPI link helper compiles on macOS', b.returncode == 0)
        if b.returncode:
            print(b.stderr[-1800:])
        else:
            result = subprocess.run([str(exe), tmp], capture_output=True, text=True)
            check('SAPI opt-in installs and removes its own link but preserves user files and links', result.returncode == 0)
            if result.returncode:
                print('     link harness exit status', result.returncode)
else:
    check('macOS with clang is here to run the SAPI link helper', False)
print('PASS: opt-in DLLs' if ok else 'FAILED: opt-in DLLs')
sys.exit(0 if ok else 1)
