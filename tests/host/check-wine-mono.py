#!/usr/bin/env python3
"""Wine Mono's first-use download (app/Madeira/WineMono.swift).

Run from anywhere; needs `swiftc` (Xcode) on PATH. The real-tarball run is skipped,
with a note, on a checkout without build/wine-mono/wine-mono-<ver>-x86.tar.xz.
"""
from pathlib import Path
import hashlib
import io
import lzma
import os
import re
import subprocess
import sys
import tarfile
import tempfile

root = Path(__file__).resolve().parents[2]
swift = (root / 'app/Madeira/WineMono.swift').read_text()
pin = (root / 'build/wine-mono/pin.sh').read_text()
failures = 0


def check(cond, what):
    global failures
    print(('PASS: ' if cond else 'FAIL: ') + what)
    if not cond:
        failures += 1


def shell_value(name):
    m = re.search(r'^%s=(\S+)$' % name, pin, re.M)
    return m.group(1) if m else None


version = shell_value('WINE_MONO_VER')

# ------------------------------------------------------------------ the installer, compiled
installer = swift[swift.index('// MARK: - Pin and installer'):swift.index('// MARK: - Model')]
driver = r'''
import Foundation
import Compression
import CryptoKit
''' + installer + r'''
let args = CommandLine.arguments
do {
    switch args[1] {
    case "unpack":
        let n = try WineMonoInstaller.unpack(tarXZ: URL(fileURLWithPath: args[2]), into: URL(fileURLWithPath: args[3]))
        if args.count > 4 { try WineMonoInstaller.patchMscorlib(in: URL(fileURLWithPath: args[3])) }
        print("files \(n)")
    case "paths":
        for p in args.dropFirst(2) { print(WineMonoInstaller.relativePath(p) ?? "<skip>") }
    default: exit(2)
    }
} catch {
    print("error: \((error as? LocalizedError)?.errorDescription ?? "\(error)")")
    exit(1)
}
'''

def tar_xz(entries, fmt):
    """entries: list of (name, bytes or None for a directory)"""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode='w', format=fmt) as t:
        for name, data in entries:
            info = tarfile.TarInfo(name)
            if data is None:
                info.type = tarfile.DIRTYPE
                t.addfile(info)
            else:
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))
    return lzma.compress(raw.getvalue(), format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC64)


with tempfile.TemporaryDirectory(prefix='madeira-wine-mono-') as tmp:
    tmp = Path(tmp)
    (tmp / 'driver.swift').write_text(driver)
    built = subprocess.run(['xcrun', 'swiftc', '-O', str(tmp / 'driver.swift'), '-o', str(tmp / 'driver')],
                           capture_output=True, text=True)
    check(built.returncode == 0, 'the installer part of WineMono.swift compiles on the host (Foundation, Compression, CryptoKit only)'
          + ('' if built.returncode == 0 else '\n' + built.stderr[-2000:]))
    if built.returncode == 0:
        run = lambda *a: subprocess.run([str(tmp / 'driver'), *a], capture_output=True, text=True)

        paths = run('paths', 'wine-mono-%s/bin/x.dll' % version, 'wine-mono-%s/' % version, '/etc/passwd',
                    'wine-mono-%s/../escape' % version, 'wine-mono-%s/lib/mono/4.5-api/a.dll' % version,
                    'wine-mono-%s/lib/mono/4.5/a.dll' % version, 'wine-mono-%s/support/x.msi' % version).stdout.split('\n')
        check(paths[:7] == ['bin/x.dll', '<skip>', '<skip>', '<skip>', '<skip>', 'lib/mono/4.5/a.dll', 'support/x.msi'],
              'paths: the top folder is dropped, *-api, absolute and .. paths are skipped (%s)' % paths[:7])

        long_name = 'wine-mono-%s/lib/mono/gac/' % version + 'A' * 90 + '/' + 'B' * 60 + '.dll'
        entries = [('wine-mono-%s/' % version, None), ('wine-mono-%s/bin/' % version, None),
                   ('wine-mono-%s/bin/one.dll' % version, b'one' * 1000),
                   ('wine-mono-%s/lib/mono/4.5-api/ref.dll' % version, b'ref' * 700),
                   (long_name, b'long' * 333), ('wine-mono-%s/empty.txt' % version, b''),
                   ('wine-mono-%s/../escape.txt' % version, b'no')]
        for fmt, label in ((tarfile.GNU_FORMAT, 'GNU long names'), (tarfile.PAX_FORMAT, 'pax paths')):
            (tmp / 'a.tar.xz').write_bytes(tar_xz(entries, fmt))
            out = tmp / ('out-' + label.split()[0])
            r = run('unpack', str(tmp / 'a.tar.xz'), str(out))
            got = sorted(str(p.relative_to(out)) for p in out.rglob('*') if p.is_file())
            want = sorted(['bin/one.dll', long_name.split('/', 1)[1], 'empty.txt'])
            check(r.returncode == 0 and got == want
                  and (out / 'bin/one.dll').read_bytes() == b'one' * 1000
                  and (out / long_name.split('/', 1)[1]).read_bytes() == b'long' * 333
                  and not (tmp / 'escape.txt').exists(),
                  'synthetic archive (%s): files, a %d-character name, -api skipped, nothing escapes %s'
                  % (label, len(long_name), '' if r.returncode == 0 else r.stdout))
        whole = tar_xz(entries, tarfile.GNU_FORMAT)
        (tmp / 'bad.tar.xz').write_bytes(whole[:len(whole) // 2])
        r = run('unpack', str(tmp / 'bad.tar.xz'), str(tmp / 'out-bad'))
        check(r.returncode != 0 and 'error:' in r.stdout, 'a cut-off download fails with a message (%s)' % r.stdout.strip())

        tarball = root / ('build/wine-mono/wine-mono-%s-x86.tar.xz' % version)
        if not tarball.exists():
            print('NOTE: %s is absent (run build/wine-mono/fetch.sh); the real-tarball run is skipped' % tarball.relative_to(root))
        else:
            out = tmp / 'real'
            r = run('unpack', str(tarball), str(out), 'patch')
            check(r.returncode == 0, 'WineHQ\'s tarball unpacks and mscorlib is patched (%s)' % r.stdout.strip())
            ref = tmp / 'ref'
            ref.mkdir()
            subprocess.run(['tar', '-xJf', str(tarball), '-C', str(ref)], check=True)
            ref = ref / ('wine-mono-%s' % version)
            want = {str(p.relative_to(ref)) for p in ref.rglob('*') if p.is_file()
                    and not re.match(r'lib/mono/[^/]*-api/', str(p.relative_to(ref)))}
            got = {str(p.relative_to(out)) for p in out.rglob('*') if p.is_file()}
            check(got == want, 'every file but lib/mono/*-api, and nothing else (%d files; missing %s, extra %s)'
                  % (len(got), sorted(want - got)[:3], sorted(got - want)[:3]))
            mscorlib = 'lib/mono/4.5/mscorlib.dll'
            same = all((out / f).read_bytes() == (ref / f).read_bytes() for f in want if f != mscorlib and f in got)
            check(same, 'every file is byte-identical to tar\'s unpacking')
            patched = hashlib.sha256((out / mscorlib).read_bytes()).hexdigest() if (out / mscorlib).exists() else ''
            check(patched == shell_value('WINE_MONO_MSCORLIB_PATCHED_SHA256'), 'mscorlib.dll carries the ml1281 patch')
            size = sum((out / f).stat().st_size for f in got)
            print('NOTE: installed size %.0f MB' % (size / 1e6))

print('check-wine-mono:', 'FAIL' if failures else 'PASS')
sys.exit(1 if failures else 0)
