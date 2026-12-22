#!/usr/bin/env python3
"""Size, index and end-of-file queries from one fstat, in wine's dlls/ntdll/unix/file.c
(the submodule or $WINE_SRC); no Wine runs.

NtQueryInformationFile answers FileStandardInformation (GetFileSizeEx),
FileInternalInformation and FileEndOfFileInformation through madeira_fd_stat_only under
WINE_IOS, an fstat alone, instead of fd_get_file_info, which also reads two extended
attributes (each an flistxattr first on Apple) these classes never use. madeira-d3d12's
shader cache asks for the size of every file it reads, ~940 a second in Horizon Zero
Dawn's menu (build 493, 2026-10-11).

1. In file.c, the three cases call madeira_fd_stat_only, and fill_file_info's three
   cases do not read the attributes.
2. Compiles the real fd_get_file_info, its helpers (with the one-list xattr helpers it
   calls) and madeira_fd_stat_only on this host (Linux xattrs; the Apple-only flistxattr
   pre-check is the same "does it exist" question) and runs both on real descriptors - a
   file, an empty file, a directory, a file and a directory carrying user.DOSATTRIB and
   user.WINEREPARSE where the filesystem allows it, a closed descriptor - with and
   without FILE_OPEN_REPARSE_POINT: the same return value, the same errno on failure and
   the same struct stat. With MADEIRA_FILE_INFO_FULL=1 it is fd_get_file_info itself
   (attributes included).
3. The catalog documents the kill switch; CI runs this check.
"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
WINE = Path(os.environ.get("WINE_SRC", ROOT / "wine"))
REAL = WINE / "dlls/ntdll/unix/file.c"
CI = (ROOT / "build/obj/build-definition.txt").read_text(encoding="utf-8")
CAT = (ROOT / "app/Madeira/ConfigCatalog.generated.swift").read_text(encoding="utf-8")

failures = []


def check(cond, what):
    print(("PASS " if cond else "FAIL ") + what)
    if not cond:
        failures.append(what)


def func_body(src, signature):
    i = src.find(signature)
    if i < 0:
        return ""
    j = src.find("{", i)
    depth = 0
    for k in range(j, len(src)):
        if src[k] == "{":
            depth += 1
        elif src[k] == "}":
            depth -= 1
            if depth == 0:
                return src[i:k + 1]
    return ""


with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    real_src = None
    if REAL.exists():
        src = REAL.read_text()
        q = func_body(src, "NTSTATUS WINAPI NtQueryInformationFile( HANDLE handle, IO_STATUS_BLOCK *io,")
        check(q.count("madeira_fd_stat_only( handle, fd, options, &st, &attr ) == -1") == 3,
              "wine's NtQueryInformationFile answers the three classes through madeira_fd_stat_only")
        ff = func_body(src, "static NTSTATUS fill_file_info( const struct stat *st, ULONG attr, void *ptr,")
        for cls in ("FileStandardInformation", "FileInternalInformation", "FileEndOfFileInformation"):
            i = ff.find("    case %s:" % cls)
            j = ff.find("break;", i)
            check(i > 0 and "attr" not in ff[i:j], "fill_file_info's %s case does not read the attributes" % cls)
        real_src = src
    else:
        check(False, "wine's file.c is there (%s; set WINE_SRC to check another tree)" % REAL)

    # ---- behaviour: the real fd_get_file_info against madeira_fd_stat_only ----
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")
    if real_src and cc:
        pieces = []
        xe = func_body(real_src, "static BOOL xattr_exists( const char **path, int *filedes, const char *name )")
        check(bool(xe), "extracted: static BOOL xattr_exists (the Apple pre-check)")
        pieces.append("#ifdef __APPLE__\n" + xe + "\n#endif")
        # fd_get_file_info calls the one-list xattr helpers: they come along, as file.c has them (their #ifdef WINE_IOS block).
        mark = "/* madeira-bcd: madeira_xattr_pair"
        if mark in real_src:
            start = real_src.rindex("#ifdef WINE_IOS\n", 0, real_src.index(mark))
            end = real_src.index("\n#endif\n", start) + len("\n#endif\n")
            helper = real_src[start:end]
            check("madeira_xattr_pair_get(" in helper and helper.count("#ifdef") == 1,
                  "extracted: the one-list xattr helpers")
        else:
            helper = None
        sigs = ["static inline ULONG get_file_attributes( const struct stat *st )",
                "static int parse_samba_dos_attrib_data( char *data, int len )",
                "static BOOL fd_is_mount_point( int fd, const struct stat *st )",
                "static int xattr_fget( int filedes, const char *name, void *value, size_t size )",
                "static int fd_get_file_info( HANDLE handle, int fd, unsigned int options,",
                "static int madeira_fd_stat_only( HANDLE handle, int fd, unsigned int options, struct stat *st, ULONG *attr )"]
        if helper:   # the helpers read through xattr_get and xattr_fget: after both, before fd_get_file_info
            sigs.insert(sigs.index("static int xattr_fget( int filedes, const char *name, void *value, size_t size )"),
                        "static int xattr_get( const char *path, const char *name, void *value, size_t size )")
            sigs.insert(sigs.index("static int fd_get_file_info( HANDLE handle, int fd, unsigned int options,"), helper)
        for sig in sigs:
            if sig is helper:
                pieces.append(helper)
                continue
            body = func_body(real_src, sig)
            check(bool(body), "extracted: " + sig.split("(")[0])
            pieces.append(body)
        harness = r'''
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/xattr.h>
#include <unistd.h>
#define HAVE_SYS_XATTR_H 1
#define WINE_IOS 1
#ifdef __APPLE__
#define XATTR_ADDITIONAL_OPTIONS 1   /* fgetxattr/fsetxattr take position and options here */
#define FSETX( fd, n, v, s ) fsetxattr( fd, n, v, s, 0, 0 )
#else
#define FSETX( fd, n, v, s ) fsetxattr( fd, n, v, s, 0 )
#endif
typedef void *HANDLE;
typedef unsigned int ULONG;
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define FILE_ATTRIBUTE_READONLY 0x1
#define FILE_ATTRIBUTE_HIDDEN 0x2
#define FILE_ATTRIBUTE_SYSTEM 0x4
#define FILE_ATTRIBUTE_DIRECTORY 0x10
#define FILE_ATTRIBUTE_ARCHIVE 0x20
#define FILE_ATTRIBUTE_REPARSE_POINT 0x400
#define XATTR_ATTRIBS_MASK (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM)
#define IO_REPARSE_TAG_MOUNT_POINT 0xA0000003
#define FILE_OPEN_REPARSE_POINT 0x00200000
#define MAXIMUM_REPARSE_DATA_BUFFER_SIZE (16 * 1024)
#define XATTR_USER_PREFIX "user."
#define XATTR_USER_PREFIX_LEN (sizeof(XATTR_USER_PREFIX) - 1)
#define SAMBA_XATTR_DOS_ATTRIB XATTR_USER_PREFIX "DOSATTRIB"
#define XATTR_REPARSE XATTR_USER_PREFIX "WINEREPARSE"
#define WARN(...) do {} while (0)
#define FIXME(...) do {} while (0)
@PIECES@
static int bad;
static void same( int fd, unsigned int options, const char *what )
{
    struct stat a, b;
    ULONG attr_a = 0, attr_b = 0x55;
    int ra, rb, ea, eb;
    memset( &a, 0x11, sizeof(a) ); memset( &b, 0x11, sizeof(b) );
    errno = 0; ra = fd_get_file_info( NULL, fd, options, &a, &attr_a, NULL ); ea = errno;
    errno = 0; rb = madeira_fd_stat_only( NULL, fd, options, &b, &attr_b ); eb = errno;
    if (ra != rb || (ra == -1 && ea != eb) || (ra == 0 && memcmp( &a, &b, sizeof(a) )) || (ra == 0 && attr_b != 0))
    {
        printf( "FAIL: %s (ret %d/%d errno %d/%d attr %x)\n", what, ra, rb, ea, eb, attr_b );
        bad = 1;
    }
    else printf( "PASS: %s: same %s\n", what, ra ? "failure and errno" : "struct stat" );
}
int main( int argc, char **argv )
{
    char dir[] = "/tmp/fstatXXXXXX", path[4096];
    int f1, f2, d1, d2, closed, xattrs;
    if (!mkdtemp( dir )) return 2;
    snprintf( path, sizeof(path), "%s/a.bin", dir ); f1 = open( path, O_CREAT | O_RDWR, 0644 );
    if (write( f1, "0123456789", 10 ) != 10) return 2;
    snprintf( path, sizeof(path), "%s/empty", dir ); f2 = open( path, O_CREAT | O_RDWR, 0444 );
    snprintf( path, sizeof(path), "%s/sub", dir ); mkdir( path, 0755 ); d1 = open( path, O_RDONLY | O_DIRECTORY );
    d2 = open( dir, O_RDONLY | O_DIRECTORY );
    xattrs = !FSETX( f1, SAMBA_XATTR_DOS_ATTRIB, "0x2", 3 ) && !FSETX( d1, XATTR_REPARSE, "\x03\x00\x00\xa0", 4 );
    closed = dup( f1 ); close( closed );
    if (argc > 1)   /* MADEIRA_FILE_INFO_FULL=1: it is fd_get_file_info */
    {
        struct stat a, b; ULONG x = 0, y = 0;
        fd_get_file_info( NULL, f1, 0, &a, &x, NULL );
        madeira_fd_stat_only( NULL, f1, 0, &b, &y );
        printf( "%s: MADEIRA_FILE_INFO_FULL=1 gives fd_get_file_info's attributes (%x)\n", x == y ? "PASS" : "FAIL", y );
        return x != y;
    }
    same( f1, 0, "a file" );
    same( f1, FILE_OPEN_REPARSE_POINT, "a file opened as a reparse point" );
    same( f2, 0, "an empty read-only file" );
    same( d1, 0, "a directory" );
    same( d1, FILE_OPEN_REPARSE_POINT, "a directory opened as a reparse point (mount-point check)" );
    same( d2, FILE_OPEN_REPARSE_POINT, "the parent directory as a reparse point" );
    same( closed, 0, "a closed descriptor" );
    same( -1, 0, "descriptor -1" );
    printf( "%s: user xattrs %s on this filesystem\n", "NOTE", xattrs ? "set" : "not supported" );
    return bad;
}
'''.replace("@PIECES@", "\n".join(pieces))
        (t / "h.c").write_text(harness)
        b = subprocess.run([cc, "-std=gnu11", "-O1", "-Wall", "-Wno-unused-function", "-Wno-unused-variable",
                            "-Wno-sign-compare", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                            str(t / "h.c"), "-o", str(t / "h")], capture_output=True, text=True)
        check(b.returncode == 0, "the real fd_get_file_info and madeira_fd_stat_only compile on this host" +
              ("" if not b.returncode else ": " + b.stderr[-1500:]))
        if not b.returncode:
            env = dict(os.environ)
            env.pop("MADEIRA_FILE_INFO_FULL", None)
            r = subprocess.run([str(t / "h")], capture_output=True, text=True, env=env, timeout=60)
            print("\n".join("    " + l for l in r.stdout.strip().splitlines()))
            check(r.returncode == 0, "fstat alone answers every case as fd_get_file_info does" +
                  ("" if not r.returncode else ": " + r.stderr[-800:]))
            r = subprocess.run([str(t / "h"), "full"], capture_output=True, text=True,
                               env=dict(env, MADEIRA_FILE_INFO_FULL="1"), timeout=60)
            print("\n".join("    " + l for l in r.stdout.strip().splitlines()))
            check(r.returncode == 0, "MADEIRA_FILE_INFO_FULL=1 restores fd_get_file_info")

check("python3 tests/host/check-file-info-fstat.py" in CI, "CI runs this check")
check(re.search(r'key: "env.MADEIRA_FILE_INFO_FULL", title: "[^"]+", kind: \.bool, defaultValue: "0"', CAT) is not None,
      "the catalog documents env.MADEIRA_FILE_INFO_FULL (kill switch, default 0)")

print()
if failures:
    print("%d check(s) failed" % len(failures))
    sys.exit(1)
print("all checks passed")
