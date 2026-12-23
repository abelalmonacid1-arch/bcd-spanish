#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Steam for Windows (experimental).

Valve's own Steam client in a Wine desktop, off unless Settings > BCD Dock > Steam for Windows turns it on.
"""
import hashlib
import http.server
import io
import os
import random
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
app = root / 'app/Madeira'
SWIFTC = os.environ.get('SWIFTC') or shutil.which('swiftc') or str(Path.home() / '.local/share/swiftly/bin/swiftc')
failed = []


def check(name, ok, detail=''):
    print(('ok   ' if ok else 'FAIL ') + name + ('' if ok or not detail else '  [' + str(detail)[-1500:] + ']'))
    if not ok:
        failed.append(name)


def option(name):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else None


bridge = (app / 'WineProcessBridge.m').read_text()
harness = Path(__file__).with_name('steam_desktop_checks.swift')

# ---------------------------------------------------------------- fixtures: nothing of Valve's


def sha1(data):
    return hashlib.sha1(data).hexdigest()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def stand_in_program(tail=b''):
    """The headers SteamDesktop.isWindowsProgram64 reads (MZ, PE, machine AMD64) and nothing that could run."""
    data = bytearray(0x200)
    data[0:2] = b'MZ'
    struct.pack_into('<I', data, 60, 0x80)
    data[0x80:0x84] = b'PE\x00\x00'
    struct.pack_into('<H', data, 0x84, 0x8664)
    return bytes(data) + tail


def archive(items):
    """A ZIP archive with a fixed date, so the same items always give the same bytes (and the same file name on the host)."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in items:
            info = zipfile.ZipInfo(name, date_time=(2026, 11, 13, 18, 5, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    return out.getvalue()


class Host:
    """A folder that stands in for Valve's update host: a manifest in Valve's format and every file it names."""

    def __init__(self, folder, program, seed=7, version='1794536281', bootstrapper_items=None):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        rng = random.Random(seed)
        self.version = version
        self.program = program
        self.packages = []   # (name, zip name, zip bytes, vz name or None, vz bytes or None, bootstrapper)
        # The shape of Valve's win64 manifest of 2026-11-13: most packages have both forms, three have the archive alone,
        # and the bootstrapper has one variant per realm inside its block.
        for name, size, has_vz in [('tenfoot_images_all', 9000, True), ('strings_en_all', 2000, False),
                                   ('bins_win64', 60000, True), ('bins_cef_win64', 180000, True),
                                   ('steamui_websrc_movies_all', 12000, False), ('bins_hardware_win64', 7000, False)]:
            data = rng.randbytes(size)
            vz = rng.randbytes(size * 2 // 3) if has_vz else None
            self.packages.append((name, f'{name}.zip.{sha1(data)}', data,
                                  f'{name}.zip.vz.{sha1(vz)}_{len(vz)}' if vz else None, vz, False))
        boot = archive(bootstrapper_items if bootstrapper_items is not None else [('steam.exe', program)])
        boot_vz = rng.randbytes(len(boot) * 2 // 3 + 1)
        china = archive([('steam.exe', stand_in_program(b'china'))])
        self.boot = boot
        self.china = (f'steam_win64_steamchina.zip.{sha1(china)}', china)
        self.packages.append(('steam_win64', f'steam_win64_steamrow.zip.{sha1(boot)}', boot,
                              f'steam_win64_steamrow.zip.vz.{sha1(boot_vz)}_{len(boot_vz)}', boot_vz, True))
        self.write()

    def manifest(self):
        def fields(indent, zip_name, data, vz_name, vz, boot):
            t = '\t' * indent
            lines = [f'{t}"file"\t\t"{zip_name}"', f'{t}"size"\t\t"{len(data)}"', f'{t}"sha2"\t\t"{sha256(data)}"']
            if vz_name:
                lines += [f'{t}"zipvz"\t\t"{vz_name}"', f'{t}"sha2vz"\t\t"{sha256(vz)}"']
            if boot:
                lines.append(f'{t}"IsBootstrapperPackage"\t\t"1"')
            return lines
        out = ['"win64"', '{', f'\t"version"\t\t"{self.version}"', '\t"ostype"\t\t"win10"']
        for name, zip_name, data, vz_name, vz, boot in self.packages:
            out += [f'\t"{name}"', '\t{']
            if boot:
                out += ['\t\t"steamrow"', '\t\t{'] + fields(3, zip_name, data, vz_name, vz, True) + ['\t\t}']
                out += ['\t\t"steamchina"', '\t\t{'] + fields(3, self.china[0], self.china[1], None, None, True) + ['\t\t}']
                out += fields(2, zip_name.replace('_steamrow', ''), data, vz_name.replace('_steamrow', ''), vz, True)
            else:
                out += fields(2, zip_name, data, vz_name, vz, False)
            out.append('\t}')
        out += ['}', '"kvsign2"', '{', '\t"win64"\t\t"' + 'ab' * 64 + '"', '}', '"kvsignatures"', '{', '\t"win64"\t\t"' + 'cd' * 128 + '"', '}', '']
        return '\n'.join(out)

    def write(self):
        (self.folder / 'steam_client_win64').write_text(self.manifest())
        (self.folder / 'expected-steam.exe').write_bytes(self.program)
        for name, zip_name, data, vz_name, vz, boot in self.packages:
            (self.folder / zip_name).write_bytes(data)
            if vz_name:
                (self.folder / vz_name).write_bytes(vz)

    def download(self):
        """What the updater asks for: the compressed form where there is one."""
        return [(vz_name, vz) if vz_name else (zip_name, data) for _, zip_name, data, vz_name, vz, _ in self.packages]


def refused_manifests(good):
    """Manifests the reader must refuse, each one change away from the good one."""
    h = '0' * 40
    s = '0' * 64
    def one(name, block_text):
        return ('"win64"\n{\n\t"version"\t"1"\n\t"%s"\n\t{\n%s\n\t\t"IsBootstrapperPackage"\t"1"\n\t}\n}\n' % (name, block_text)).encode()
    ok = one('steam_win64', f'\t\t"file"\t"steam_win64.zip.{h}"\n\t\t"size"\t"10"\n\t\t"sha2"\t"{s}"')
    cases = {
        'empty': b'',
        'not-keyvalues': b'<html><body>404</body></html>',
        'binary': bytes(range(256)) * 4,
        'too-large': good.encode() + b'\n// ' + b'x' * (256 * 1024),
        'never-closes': good[:good.rindex('}', 0, good.index('"kvsign2"'))].encode(),
        'no-platform-block': good.replace('"win64"\n{', '"win32"\n{', 1).encode(),
        'platform-twice': (good + good).encode(),
        'no-version': good.replace('"version"', '"versi0n"', 1).encode(),
        'version-not-a-number': re.sub(r'"version"\t\t"\d+"', '"version"\t\t"1.2"', good, count=1).encode(),
        'unquoted-value': good.replace('"win10"', 'win10', 1).encode(),
        'file-with-a-folder': one('steam_win64', f'\t\t"file"\t"../steam_win64.zip.{h}"\n\t\t"size"\t"10"\n\t\t"sha2"\t"{s}"'),
        'file-of-another-package': one('steam_win64', f'\t\t"file"\t"bins_win64.zip.{h}"\n\t\t"size"\t"10"\n\t\t"sha2"\t"{s}"'),
        'file-without-its-hash': one('steam_win64', f'\t\t"file"\t"steam_win64.zip"\n\t\t"size"\t"10"\n\t\t"sha2"\t"{s}"'),
        'size-zero': one('steam_win64', f'\t\t"file"\t"steam_win64.zip.{h}"\n\t\t"size"\t"0"\n\t\t"sha2"\t"{s}"'),
        'size-not-a-number': one('steam_win64', f'\t\t"file"\t"steam_win64.zip.{h}"\n\t\t"size"\t"1e3"\n\t\t"sha2"\t"{s}"'),
        'size-too-large': one('steam_win64', f'\t\t"file"\t"steam_win64.zip.{h}"\n\t\t"size"\t"2147483648"\n\t\t"sha2"\t"{s}"'),
        'sha-too-short': one('steam_win64', f'\t\t"file"\t"steam_win64.zip.{h}"\n\t\t"size"\t"10"\n\t\t"sha2"\t"{s[:63]}"'),
        'sha-upper-case': one('steam_win64', f'\t\t"file"\t"steam_win64.zip.{h}"\n\t\t"size"\t"10"\n\t\t"sha2"\t"{"A" * 64}"'),
        'sha-missing': one('steam_win64', f'\t\t"file"\t"steam_win64.zip.{h}"\n\t\t"size"\t"10"'),
        'compressed-without-its-size': one('steam_win64', f'\t\t"file"\t"steam_win64.zip.{h}"\n\t\t"size"\t"10"\n\t\t"sha2"\t"{s}"\n\t\t"zipvz"\t"steam_win64.zip.vz.{h}"\n\t\t"sha2vz"\t"{s}"'),
        'compressed-without-its-sha': one('steam_win64', f'\t\t"file"\t"steam_win64.zip.{h}"\n\t\t"size"\t"10"\n\t\t"sha2"\t"{s}"\n\t\t"zipvz"\t"steam_win64.zip.vz.{h}_5"'),
        'a-key-twice': one('steam_win64', f'\t\t"file"\t"steam_win64.zip.{h}"\n\t\t"file"\t"steam_win64.zip.{h}"\n\t\t"size"\t"10"\n\t\t"sha2"\t"{s}"'),
        'package-name-with-a-dot': one('steam.win64', f'\t\t"file"\t"steam.win64.zip.{h}"\n\t\t"size"\t"10"\n\t\t"sha2"\t"{s}"'),
        'no-package-with-steam-exe': ok.replace(b'\t\t"IsBootstrapperPackage"\t"1"\n', b''),
        'two-packages-with-steam-exe': ok.replace(b'\n}\n', (f'\n\t"steam2_win64"\n\t{{\n\t\t"file"\t"steam2_win64.zip.{h}"\n\t\t"size"\t"10"\n\t\t"sha2"\t"{s}"\n'
                                                               '\t\t"IsBootstrapperPackage"\t"1"\n\t}\n}\n').encode()),
        'two-packages-one-file': ok.replace(b'\n}\n', (f'\n\t"steam_win64"\n\t{{\n\t\t"file"\t"steam_win64.zip.{h}"\n\t\t"size"\t"10"\n\t\t"sha2"\t"{s}"\n\t}}\n}}\n').encode()),
        'realm-not-a-block': one('steam_win64', f'\t\t"steamrow"\t"x"\n\t\t"file"\t"steam_win64.zip.{h}"\n\t\t"size"\t"10"\n\t\t"sha2"\t"{s}"'),
    }
    return ok, cases


# ---------------------------------------------------------------- a server on this Mac for the update host's rules

class Served(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    folder = None
    lock = threading.Lock()

    def log_message(self, *args):
        pass

    def do_GET(self):
        name = self.path.lstrip('/')
        with Served.lock:
            with open(Served.folder / 'requests.log', 'a') as log:
                log.write(f'GET {self.path} {self.headers.get("Range", "-")}\n')
        port = self.server.server_address[1]
        for prefix in ('moved-', 'away-'):
            if name.startswith(prefix):
                self.send_response(302)
                self.send_header('Location', (f'http://localhost:{port}/' if prefix == 'away-' else '/') + name[len(prefix):])
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
        kind = ''
        for prefix in ('norange-', 'badrange-', 'cut-', 'slow-', 'chunked-'):
            if name.startswith(prefix):
                kind, name = prefix, name[len(prefix):]
        path = Served.folder / name
        if '/' in name or not path.is_file() or name == 'requests.log':
            self.send_response(404)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        data = path.read_bytes()
        start = 0
        ranged = re.fullmatch(r'bytes=(\d+)-', self.headers.get('Range', ''))
        if ranged and kind != 'norange-':
            start = int(ranged.group(1))
            if start >= len(data):
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{len(data)}')
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            self.send_response(206)
            shown = start + 1 if kind == 'badrange-' else start
            self.send_header('Content-Range', f'bytes {shown}-{len(data) - 1}/{len(data)}')
        else:
            self.send_response(200)
        body = data[start:]
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Content-Type', 'application/octet-stream')
        self.end_headers()
        try:
            if kind == 'cut-':
                self.wfile.write(body[:50000])
                self.wfile.flush()
                time.sleep(0.3)
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            if kind == 'chunked-':
                # 16 KB at a time, 10 ms apart: the client gets the file in several reads however loaded this Mac is (written whole,
                # a busy build machine read it in one, and the progress was told once: builds 706 and 707).
                for at in range(0, len(body), 16384):
                    self.wfile.write(body[at:at + 16384])
                    self.wfile.flush()
                    time.sleep(0.01)
                return
            if kind == 'slow-':
                # 64 KB at once, then 1 KB every 100 ms for 20 s at most: never the whole file, however loaded this Mac is.
                self.wfile.write(body[:65536])
                self.wfile.flush()
                for step in range(200):
                    time.sleep(0.1)
                    self.wfile.write(body[65536 + step * 1024:65536 + (step + 1) * 1024])
                    self.wfile.flush()
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, OSError):
            self.close_connection = True


# ---------------------------------------------------------------- build and run

with tempfile.TemporaryDirectory(prefix='bcd-steam-desktop-') as tmp:
    tmp = Path(tmp)
    (tmp / 'module.modulemap').write_text('module zlib [system] { header "/usr/include/zlib.h" export * link "z" }'
                                          if Path('/usr/include/zlib.h').exists() else '')
    # The two session checks, the prefix seeder and the Steam log SteamRuntime.swift calls are the app's, not this host's.
    (tmp / 'stubs.swift').write_text('func wine_process_is_running() -> Int32 { 0 }\nfunc wineserver_is_running() -> Int32 { 0 }\n'
                                     'func madeira_seed_prefix_if_needed(_ path: UnsafePointer<CChar>?) {}\n'
                                     'enum SteamLog { static func event(_ m: String) {} }\n')
    shutil.copy(harness, tmp / 'main.swift')
    exe = tmp / 'check'
    built = subprocess.run([SWIFTC, '-swift-version', '5', '-I', str(tmp), str(app / 'SteamRuntime.swift'), str(app / 'SteamDesktop.swift'),
                            str(app / 'SteamKeyValues.swift'), str(app / 'ExternalStorage.swift'),
                            str(tmp / 'stubs.swift'), str(tmp / 'main.swift'), '-o', str(exe)], capture_output=True, text=True)
    check('the production code and the harness compile on the host, without a warning in SteamDesktop.swift',
          built.returncode == 0 and 'SteamDesktop.swift' not in built.stderr, built.stderr)
    if built.returncode:
        print('FAILED: Steam for Windows (the harness did not build)')
        sys.exit(1)

    def run(*args, timeout=180):
        r = subprocess.run([str(exe), *map(str, args)], capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout + r.stderr

    def stage(name, *args, timeout=180):
        code, out = run(*args, timeout=timeout)
        lines = [l for l in out.splitlines() if l.startswith(('ok   ', 'FAIL ', 'SKIP'))]
        for line in lines:
            print(line)
        bad = [l for l in lines if l.startswith('FAIL ')]
        check(f'{name}: {len(lines) - len(bad)} checks ran and passed', code == 0 and not bad and len(lines) > 0, out if code else '')
        return out

    # --- the manifest
    program = stand_in_program(b'BCD host check: a stand-in for steam.exe, not a program')
    host = Host(tmp / 'host', program)
    code, out = run('manifest', host.folder / 'steam_client_win64')
    expected = [f'version {host.version}']
    for name, zip_name, data, vz_name, vz, boot in host.packages:
        expected.append(f'package {name} {zip_name} {len(data)} {sha256(data)} '
                        + (f'{vz_name} {len(vz)} {sha256(vz)}' if vz_name else '- - -') + f' {1 if boot else 0}')
    expected.append(f'bootstrapper steam_win64 {host.packages[-1][1]}')
    expected.append(f'download {sum(len(d) for _, d in host.download())}')
    check('a manifest in Valve\'s format is read: version, every package with both forms, sizes and sums',
          code == 0 and out.splitlines() == expected, out)
    check('the package with steam.exe is its "steamrow" variant (not steamchina, not the block\'s own file line)',
          'steam_win64_steamrow.zip.' in expected[-2] and 'steamchina' not in out and 'steam_win64.zip.' not in out)
    ok_manifest, refused = refused_manifests(host.manifest())
    (tmp / 'ok-one.txt').write_bytes(ok_manifest)
    code, out = run('manifest', tmp / 'ok-one.txt')
    check('the smallest good manifest is read (so each refusal below is its one change)',
          code == 0 and out.startswith('version 1\npackage steam_win64 steam_win64.zip.' + '0' * 40 + ' 10 '), out)
    bad = tmp / 'refused'
    bad.mkdir()
    for name, data in refused.items():
        (bad / (name + '.txt')).write_bytes(data)
    stage('manifests that are refused', 'manifest-refuse', bad)
    if option('--manifest'):
        real = Path(option('--manifest')).read_text()
        code, out = run('manifest', option('--manifest'))
        files = re.findall(r'"file"\s+"([^"]+)"\s+"size"\s+"(\d+)"\s+"sha2"\s+"([0-9a-f]{64})"', real)
        listed = [l.split() for l in out.splitlines() if l.startswith('package ')]
        check(f'the real manifest given is read: {len(listed)} packages, version {out.splitlines()[0].split()[-1] if out else "?"}, '
              f'{out.splitlines()[-1] if out else ""} bytes for the updater',
              code == 0 and len(listed) >= 10 and all((l[2], l[3], l[4]) in files for l in listed)
              and sum(1 for l in listed if l[-1] == '1') == 1, out)

    # --- names, settings, registry, the log
    stage('rules', 'rules')
    stage('libraries', 'libraries')
    stage('dlc', 'dlc')
    stage('registry', 'registry')
    fixtures = root / 'tests/fixtures/autotune'
    stage('watch', 'watch', fixtures / 'steam-ui-jit-pool-exec-exhausted-77vqjk-2026-11-16.log',
          fixtures / 'steam-ui-not-windowed-game-76wzc7-2026-11-16.log')

    # --- the install
    work = tmp / 'work'
    work.mkdir()
    Host(work / 'host-not-a-program', b'MZ this is text, not a program' + bytes(600))
    Host(work / 'host-no-program', program, bootstrapper_items=[('readme.txt', b'no program here')])
    wrong = Host(work / 'host-bad-bootstrapper', program)
    flipped = bytearray(wrong.boot)
    flipped[len(flipped) // 2] ^= 1
    (wrong.folder / wrong.packages[-1][1]).write_bytes(bytes(flipped))
    short = Host(work / 'host-short-bootstrapper', program)
    (short.folder / short.packages[-1][1]).write_bytes(short.boot[:-9])
    (work / 'host-bad-manifest').mkdir()
    (work / 'host-bad-manifest/steam_client_win64').write_bytes(refused['no-version'])
    (work / 'host-empty').mkdir()
    extra = [option('--real-host')] if option('--real-host') else []
    out = stage('install', 'install', host.folder, work, *extra)
    check('the installer was run (not skipped) on this Mac', sys.platform != 'darwin' or 'SKIP' not in out, out)

    # --- the update host
    if sys.platform == 'darwin':
        served = tmp / 'served'
        served.mkdir()
        (served / 'file.bin').write_bytes(random.Random(11).randbytes(400_000))
        (served / 'small.txt').write_text(host.manifest())
        (served / 'requests.log').write_text('')
        Served.folder = served
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Served)
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        (tmp / 'cdn-work').mkdir()
        try:
            stage('cdn', 'cdn', server.server_address[1], served, tmp / 'cdn-work', timeout=240)
        finally:
            server.shutdown()
    else:
        print('SKIP: the update host is checked on macOS (URLSession)')

# ---------------------------------------------------------------- wiring: what the app does with it

# The session flag and the identity.
start = bridge.index('        const char *dock_session = getenv("MADEIRA_DOCK_SESSION");')
end = bridge.index('        unsetenv("MADEIRA_STEAM_APPPATH");', start) + len('        unsetenv("MADEIRA_STEAM_APPPATH");')
identity = bridge[start:end]
c_harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#define dprintf(fd, ...) printf(__VA_ARGS__)
static void show(void) {
    const char *names[] = {"SteamAppPath", "SteamGameId", "SteamAppId"};
    for (int i = 0; i < 3; i++) { const char *v = getenv(names[i]); printf("%s=%s\n", names[i], v ? v : "(unset)"); }
}
int main(void) {
    setenv("SteamAppId", "999", 1);
BLOCK
    show();
    return 0;
}
'''.replace('BLOCK', identity)
with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / 'h.c'
    src.write_text(c_harness)
    exe = Path(tmp) / 'h'
    b = subprocess.run(['cc', '-w', '-o', str(exe), str(src)], capture_output=True, text=True)
    check("the bridge's real identity block compiles in a harness", b.returncode == 0, b.stderr)
    if b.returncode == 0:
        def identity_of(env):
            e = {k: v for k, v in os.environ.items() if not k.startswith(('MADEIRA_', 'Steam'))}
            e.update(env)
            return subprocess.run([str(exe)], capture_output=True, text=True, env=e).stdout
        fixed = 'SteamAppPath=C:\\Program Files\\Thumper\nSteamGameId=356400\nSteamAppId=356400\n'
        none = 'SteamAppPath=(unset)\nSteamGameId=(unset)\nSteamAppId=(unset)\n'
        session = identity_of({'MADEIRA_STEAM_DESKTOP_SESSION': '1'})
        check('a Steam for Windows session publishes no Steam game identity (even one set earlier), and says so',
              session.endswith(none) and '[steam-env] Steam for Windows session: no fixed Steam game identity published' in session, session)
        check('every other launch is as before: unset and 0 give the fixed identity, a Dock session none with its own words',
              identity_of({}).endswith(fixed) and identity_of({'MADEIRA_STEAM_DESKTOP_SESSION': '0'}).endswith(fixed)
              and identity_of({'MADEIRA_STEAM_DESKTOP_SESSION': ''}).endswith(fixed)
              and 'fixed Steam identity published (app 356400)' in identity_of({})
              and identity_of({'MADEIRA_DOCK_SESSION': '1'}).endswith(none)
              and 'BCD Dock session: no fixed Steam game identity published' in identity_of({'MADEIRA_DOCK_SESSION': '1', 'MADEIRA_STEAM_DESKTOP_SESSION': '1'}))
        check("a direct Steam start keeps the game's own identity",
              identity_of({'MADEIRA_STEAM_APPID': '271590', 'MADEIRA_STEAM_APPPATH': 'C:\\Games\\GTAV'})
              .endswith('SteamAppPath=C:\\Games\\GTAV\nSteamGameId=271590\nSteamAppId=271590\n'))

if failed:
    print(f'FAILED: Steam for Windows ({len(failed)})')
    for name in failed:
        print('  - ' + name)
    sys.exit(1)
print('PASS: Steam for Windows')
