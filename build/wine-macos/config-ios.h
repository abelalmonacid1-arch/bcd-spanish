/* SPDX-License-Identifier: GPL-3.0-or-later
 * Appended to wine/build-macos/include/config.h after configure (mk/steps/2690-wine-macos.sh). */

/* iOS SDK fixups appended by CI */
#undef HAVE_GETATTRLIST
/* pipe2() is new in iOS 27's libc: with the iOS 27 SDK configure finds it, the app
 * imports it weakly, and on iOS 26 and older the call goes to address 0 and every game
 * launch crashes in server_pipe (0.1.682, iPadOS 26.6.2 crash reports). The app runs
 * on iOS 18 and later: use pipe() + FD_CLOEXEC, as Wine does without pipe2. */
#undef HAVE_PIPE2
#ifndef D_TAPE
#define D_TAPE 1
#endif
#ifndef D_DISK
#define D_DISK 2
#endif
#ifndef D_TTY
#define D_TTY 3
#endif

/* Wine configure runs --without-gnutls here (the host has no
 * gnutls for the iOS sysroot), so config.h defines neither of
 * these. But dlls/bcrypt/gnutls.c is wrapped head-to-toe in
 * #ifdef HAVE_GNUTLS_CIPHER_INIT and dlls/secur32/schannel_gnutls.c
 * in #ifdef SONAME_LIBGNUTLS -- undefined, both compile to an
 * EMPTY object, __wine_unix_call_funcs is never emitted, and the
 * app link dies on _bcrypt_unix_call_funcs / _secur32_unix_call_funcs.
 * We link toolchains/gnutls-ios statically and ios_gnutls_shim.h
 * rewrites dlopen/dlsym onto a static symtab, so the soname string
 * is only ever pattern-matched, never actually dlopen()ed. */
#ifndef SONAME_LIBGNUTLS
#define SONAME_LIBGNUTLS "libgnutls.so.30"
#endif
#ifndef HAVE_GNUTLS_CIPHER_INIT
#define HAVE_GNUTLS_CIPHER_INIT 1
#endif
