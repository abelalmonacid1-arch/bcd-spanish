#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Send logs to BCD (madeira-bcd FORK-ONLY: never in a pull request to upstream)."""
import argparse
import gzip
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
args = ap.parse_args()
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)) if detail and not cond else ""))
    ok = ok and bool(cond)


spec = importlib.util.spec_from_file_location("fixture", R / "tools/autotune-fixture.py")
fx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fx)

# ---- scrub and gzip, Swift against Python ---------------------------------------------
corpus = [
    "[game-cfg] /var/mobile/Containers/Data/Application/1D682E79-F361-4E2F-BF98-43786458BC4B/Library/x.cfg (read)",
    "unix=/private/var/mobile/Containers/Shared/AppGroup/0D682E79-F361-4E2F-BF98-43786458BC4B/fex",
    r"name=\??\C:\users\steamuser\AppData\Local\x C:\Users\Public\y c:\USERS\mobile\z \\users\\Bob\\q",
    "path=/Users/jane/Desktop/x and /Users/<user>/y",
    "account mail someone.name+tag@example.co.uk said hi, root@localhost not",
    "[jit-loopback] reachable via utun4 10.7.1.1 and 192.168.0.12, not 1.2.3 or 1.2.3.4.5",
    "uuid 1D682E79-F361-4E2F-BF98-43786458BC4B and 1d682e79-f361-4e2f-bf98-43786458bc4b",
    "sha " + "a" * 40 + " short " + "b" * 39 + " long " + "c" * 41,
    "D 24 Handled self-modifying code: pc: 1590D5560 fault: 71016B1F99",
    "[xp] 23:25:02.028 +970.32 dt=300 cpu=43 P=17 E=26 GHz P=1.90 E=1.84 IPC=2.86",
    "self-modifying - with - four - dashes - here",
    "Ünïcödé façade 東京 user users USERS Users",
    r"C:\Program Files (x86)\Steam\userdata\123456789\config\localconfig.vdf USERDATA/42/x",
    "steamid 76561198012345678 and 765611980123456789 (18 digits) and 1234567890123456",
    "mac a4:83:e7:12:34:56 and A4-83-E7-12-34-56, not 12:53:43.615",
    "addr 2a02:1234:5678:9abc:def0:1234:5678:9abc, fe80::1c2b:3d4e%en0, fd12:3456::1, std::thread dxmt::Presenter Face::Add",
    "keyboard connected: Ali's Keyboard; GameController connected: Jane’s DualSense Wireless Controller; it's a keyboard",
    "[xp-t] 23:25:02.028 m670405:17/20:1.9/2.0:214 m685463:0/2:2.4/1.1:9",
    "epic token eg1~eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJhIn0.c2lnbmF0dXJl and egoc1~eyJhbGci.abc.def, not eg1~ alone or PROGRA~1 or veg1~x",
    '{"redirectUrl":"https://localhost/launcher/authorized?code=x","authorizationCode":"0123456789abcdef0123456789abcdef","sid":null}',
    '"authorizationCode" : "short" and "authorizationCode":null',
    # Epic Games milestone 2: a signed-in start's command line (as the runtime prints it escaped, and plain), its masks, an address with a code.
    r'NtCreateUserProcess: image=L"C:\\Games\\a.exe" cmdline=L"\"C:\\Games\\a.exe\" -AUTH_LOGIN=unused -AUTH_PASSWORD=0123456789abcdef0123456789abcdef -AUTH_TYPE=exchangecode -epicapp=Sugar -epicusername=\"Some One\" -epicuserid=fedcba9876543210fedcba9876543210 -epiclocale=en"',
    'cmd -auth_password=ABCDEF0123456789ABCDEF0123456789 -EPICUSERID=fedcba9876543210fedcba9876543210 -epicusername=Plain',
    'masked: -AUTH_PASSWORD=* -epicuserid=* -epicusername=* and -AUTH_PASSWORD=<code> -epicuserid=<id> stay',
    'page https://www.epicgames.com/activate?userCode=ABCD1234&x=1 and https://localhost/cb?code=0123456789abcdef&state=2 and exchangeCode=abcdef0123456789abcdef; not exit code=0 or barcode=1 or -AUTH_PASSWORD alone',
    'short -epicuserid=12 and -epicusername="" and -epicusername= end',
    # PR #78 (RageMC): GitHub tokens, Bearer headers, and credential key-value pairs; hex/crash/exit-code lines stay intact.
    'gh ghp_0123456789abcdefghij gho_ABCDEFGHIJ0123456789 ghu_abcdefghij0123456789 ghs_0123456789ABCDEFGHIJ ghr_abcdefghij0123456789 github_pat_11ABCDEFG0123456789_xyz and short ghp_123',
    'auth Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig and Bearer <token> and bearer lowercase',
    'kv access_token=tok_abc123&refresh_token=ref_xyz456 api_key: secret_api_1 apikey=apik2 API-Key = k3 password=mysecretpass passwd: p4 cookie=sess_999; access_token=* Bearer tok',
    'safe exit code=0 entry=0x140000000 fault: 71016B1F99 handled',
    "",
    "x" * 20000,
]
sample = os.environ.get("LOG_UPLOAD_SAMPLE")
if sample and Path(sample).exists():
    with open(sample, "rb") as f:
        corpus += [l.decode("utf-8", "replace").rstrip("\r\n") for _, l in zip(range(200000), f)]

swiftc = shutil.which("swiftc")
if not swiftc:
    check("Swift compiler available", not args.require_swift)
else:
    with tempfile.TemporaryDirectory(prefix="madeira-logupload-") as tmp:
        t = Path(tmp)
        main = t / "main.swift"
        main.write_text(
            "import Foundation\n"
            "let a = CommandLine.arguments\n"
            "let trailer = a.count > 4 && !a[4].isEmpty ? a[4].split(separator: \"\\n\", omittingEmptySubsequences: false).map(String.init) : []\n"
            "do { let r = try LogUploadCore.pack(URL(fileURLWithPath: a[1]), to: URL(fileURLWithPath: a[2]),\n"
            "                                    comment: a.count > 3 ? a[3] : nil, trailer: trailer)\n"
            "     print(\"\\(r.raw) \\(r.packed)\") } catch { print(\"error \\(error)\"); exit(1) }\n")
        exe = t / "pack"
        b = subprocess.run([swiftc, "-O", "-o", str(exe), str(R / "app/Madeira/LogUploadCore.swift"), str(main)],
                           capture_output=True, text=True)
        check("LogUploadCore.swift builds on the host", b.returncode == 0, b.stderr[-2000:])
        if b.returncode == 0:
            for name, text in (("corpus", "\n".join(corpus) + "\n"), ("no-final-newline", "a 10.0.0.1\nb"), ("empty", "")):
                src, dst = t / (name + ".txt"), t / (name + ".gz")
                src.write_text(text)
                r = subprocess.run([str(exe), str(src), str(dst)], capture_output=True, text=True)
                got = gzip.decompress(dst.read_bytes()).decode("utf-8") if r.returncode == 0 else None
                want = "\n".join(fx.scrub(l) for l in text.split("\n"))
                check(f"{name}: one gzip stream, scrubbed line for line as SCRUB does", got == want,
                      next(((i, g, w) for i, (g, w) in enumerate(zip((got or "").split("\n"), want.split("\n"))) if g != w),
                           (r.stdout, len(got or ""), len(want))))
            # Send Log's comment box (2026-10-24): the sender's words go first, one "[user-comment] " line per line, scrubbed like
            # the log, control characters out, at most 2000 characters; no comment (or only spaces) adds nothing.
            src, dst = t / "c.txt", t / "c.gz"
            src.write_text("line one\nline two\n")
            comment = "  low FPS in the city\nfreezes when I open the map /var/mobile/Containers/Data/Application/AAAA\tx  "
            r = subprocess.run([str(exe), str(src), str(dst), comment], capture_output=True, text=True)
            got = gzip.decompress(dst.read_bytes()).decode("utf-8") if r.returncode == 0 else ""
            want_first = ["[user-comment] low FPS in the city",
                          fx.scrub("[user-comment] freezes when I open the map /var/mobile/Containers/Data/Application/AAAAx")]
            check("a comment goes first, one [user-comment] line per line, scrubbed, without control characters, then the log",
                  got.split("\n")[:4] == want_first + ["line one", "line two"], got[:400])
            for empty in ("", "   \n  "):
                r = subprocess.run([str(exe), str(src), str(dst), empty], capture_output=True, text=True)
                got = gzip.decompress(dst.read_bytes()).decode("utf-8") if r.returncode == 0 else ""
                check(f"an empty comment ({empty!r}) adds nothing", got == "line one\nline two\n", got[:200])
            r = subprocess.run([str(exe), str(src), str(dst), "x" * 5000], capture_output=True, text=True)
            got = gzip.decompress(dst.read_bytes()).decode("utf-8") if r.returncode == 0 else ""
            check("a comment is cut at 2000 characters", got.split("\n")[0] == "[user-comment] " + "x" * 2000)
            # Round 604: the performance trace goes after the log's last line (a trailer), scrubbed like the rest; no trailer adds nothing,
            # and a log that did not end with a newline gets its line ended first.
            trailer = "[trace] begin v1 rows=2\\n[trace] 0,,,,,,812,5100,0,25,0,0,\\n[trace] 1,58.1,17.2,33,41.0,22.3,1024,4890,0,40,0,0,71\\n[trace] end"
            trailer = trailer.replace("\\n", "\n")
            for name, text in (("ended", "line one\nline two\n"), ("unended", "line one\nline two")):
                src, dst = t / "t.txt", t / "t.gz"
                src.write_text(text)
                r = subprocess.run([str(exe), str(src), str(dst), "", trailer], capture_output=True, text=True)
                got = gzip.decompress(dst.read_bytes()).decode("utf-8") if r.returncode == 0 else ""
                check(f"a trailer follows the last line of a log that is {name}, one line each, with a final newline",
                      got == "line one\nline two\n" + trailer + "\n", got[:300])
            r = subprocess.run([str(exe), str(src), str(dst), "a comment", trailer], capture_output=True, text=True)
            got = gzip.decompress(dst.read_bytes()).decode("utf-8") if r.returncode == 0 else ""
            check("with a comment too: the comment first, the trace last (no line number of the log moves because of the trace)",
                  got.split("\n")[0] == "[user-comment] a comment" and got.split("\n")[1:3] == ["line one", "line two"]
                  and got.endswith("[trace] end\n"), got[:300])
            r = subprocess.run([str(exe), str(src), str(dst), "", ""], capture_output=True, text=True)
            got = gzip.decompress(dst.read_bytes()).decode("utf-8") if r.returncode == 0 else ""
            check("an empty trailer adds nothing (the log's own end is kept as it was)", got == "line one\nline two", got[:200])
            check("a line that needs no scrub passes byte for byte, and the prefilter misses nothing a rule changes",
                  all(fx.scrub(l) == l for l in corpus if "Handled self" in l or l.startswith("[xp]") or l.startswith("self-")))

if swiftc:
    with tempfile.TemporaryDirectory() as tmp2:
        t2 = Path(tmp2)
        (t2 / "main.swift").write_text("import Foundation\nprint(LogUploadCore.ownBuild(of: URL(fileURLWithPath: CommandLine.arguments[1])) ?? \"nil\")\n")
        exe2 = t2 / "own"
        b2 = subprocess.run([swiftc, "-O", "-o", str(exe2), str(R / "app/Madeira/LogUploadCore.swift"), str(t2 / "main.swift")], capture_output=True, text=True)
        check("ownBuild builds on the host", b2.returncode == 0, b2.stderr[-1500:])
        if b2.returncode == 0:
            cases = [("old", "[21:39:25] [INFO] [recs] in use\n[21:39:26.296] [INFO] [build] v0.1.633 (633)\nmore\n", "633"),
                     ("none", "no build line here\n", "nil"), ("late", "x" * (300 * 1024) + "\n[build] v0.1.665 (665)\n", "nil")]
            for name, text, want in cases:
                f = t2 / (name + ".txt"); f.write_text(text)
                got = subprocess.run([str(exe2), str(f)], capture_output=True, text=True).stdout.strip()
                check(f"ownBuild of a log ({name}) is {want}", got == want, got)

print("PASS: log upload" if ok else "FAILED: log upload")
sys.exit(0 if ok else 1)
