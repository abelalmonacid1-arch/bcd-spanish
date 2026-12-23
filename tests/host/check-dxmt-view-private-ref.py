#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""DXMT views hold their resource with a PRIVATE reference when env.MADEIRA_VIEW_PRIVATE_REF = 1 (night round 2026-11-11, G5 S15).

Hatred (Unreal Engine 4.10, PKJ7ZW, build 630) stops itself with "D3D11Viewport.cpp:(198): BackBuffer->GetResource() has 3 refs, expected
1": DXMT's RTV and SRV keep a PUBLIC `Com<RESOURCE_IMPL> resource;`, which raises the count AddRef/Release report. Windows' views (and
DXVK's, Com<T, false>) do not count. With the key (opt-in, default off) d3d11_resource.hpp turns the reference the view just took into a
private one in the constructor and back before the member lets go in the destructor.
"""
import os, pathlib, shutil, subprocess, sys, tempfile


R = pathlib.Path(__file__).resolve().parents[2]
ok = True


def check(name, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name)
    if not cond:
        ok = False
        if detail:
            print('     ' + str(detail)[:1500])


src = pathlib.Path(os.environ.get('DXMT_SRC_DIR', R / 'build/src/dxmt-d3d11-src')) / 'src'
if not (src / 'd3d11/d3d11_resource.hpp').exists():
    alt = pathlib.Path.home() / 'madeira-bcd/dxmt/src'
    src = alt if (alt / 'd3d11/d3d11_resource.hpp').exists() else src
target = src / 'd3d11/d3d11_resource.hpp'
if target.exists():
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        h = target.read_text()
        cls = h[h.index('class TResourceViewBase'):h.index('#pragma region Resource Factory')]
        # --- the host model: the bodies of the change, against the real Com / ComObject
        a = cls.index('/* madeira-bcd: views hold their resource privately: the public reference')
        ctor = cls[a:cls.index('~TResourceViewBase()')].rstrip()
        ctor = ctor[:ctor.rindex('}')]            # the constructor's own closing brace
        d0 = cls.index('~TResourceViewBase() {')
        dtor = cls[d0 + len('~TResourceViewBase() {'):cls.index('\n  }\n', d0)]
        prog = r'''
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <sstream>
#include <type_traits>
#include "com/com_object.hpp"
#include "com/com_pointer.hpp"
using namespace dxmt;
namespace env { std::string getEnvVar(const char *n) { const char *v = getenv(n); return v ? v : ""; } }
namespace str { template <typename... A> std::string format(const A &...a) { std::stringstream s; (s << ... << a); return s.str(); } }
#define ERR(...) std::printf("ERR %s\n", str::format(__VA_ARGS__).c_str())
struct ID3D11ShaderResourceView {}; struct ID3D11UnorderedAccessView {}; struct ID3D11RenderTargetView {}; struct ID3D11DepthStencilView {};
static bool g_alive = true;
struct Resource : ComObject<IUnknown> {
  HRESULT QueryInterface(REFIID, void **) override { return 0; }
  ULONG AddRef() override { return ComObject<IUnknown>::AddRef(); }
  ULONG Release() override { return ComObject<IUnknown>::Release(); }
  ~Resource() override { g_alive = false; }
  ULONG pub() { return m_refCount.load(); }
  ULONG priv() { return m_refPrivate.load(); }
};
struct Plain : IUnknown {   // a resource class without the private calls (a view on a plain ID3D11Resource): left alone
  std::atomic<unsigned> c{0};
  HRESULT QueryInterface(REFIID, void **) override { return 0; }
  ULONG AddRef() override { return ++c; }
  ULONG Release() override { return --c; }
};
inline bool MadeiraViewPrivateRefOn() {
  static const bool on = [] { const std::string env_v = env::getEnvVar("MADEIRA_VIEW_PRIVATE_REF"); return !env_v.empty() && env_v != "0"; }();
  return on;
}
inline unsigned MadeiraViewRefLogCount() { static std::atomic<unsigned> logged{0}; return ++logged; }
template <typename COMT, typename IMPL> struct tag { using COM = COMT; using RESOURCE_IMPL = IMPL; };
template <typename TAG> struct View {
  using tag = TAG;
  View(typename TAG::RESOURCE_IMPL *pResource) : resource(pResource) {
    ''' + ctor + r'''
  }
  ~View() {''' + dtor + r'''}
  Com<typename TAG::RESOURCE_IMPL> resource;
  bool priv_ = false;
};
int main() {
  Resource *res = new Resource;
  res->AddRef();                                               // the game's GetBuffer reference
  std::printf("start: public=%u private=%u\n", res->pub(), res->priv());
  {
    View<tag<ID3D11RenderTargetView, Resource>> rtv(res);
    View<tag<ID3D11ShaderResourceView, Resource>> srv(res);
    std::printf("two views: public=%u private=%u\n", res->pub(), res->priv());
    res->Release();                                            // the game lets go of its reference while the views live on
    std::printf("game released: public=%u private=%u alive=%d\n", res->pub(), res->priv(), (int)g_alive);
  }
  std::printf("views gone: alive=%d\n", (int)g_alive);
  Plain plain; plain.AddRef();
  { View<tag<ID3D11UnorderedAccessView, Plain>> uav(&plain); std::printf("plain: public=%u\n", plain.c.load()); }
  std::printf("plain after: public=%u\n", plain.c.load());
  return 0;
}
'''
        cc = shutil.which('clang++') or shutil.which('c++')
        (t / 'v.cpp').write_text(prog)
        inc = [f'-I{src / "util"}', f'-I{src / "util/com"}', f'-I{src.parent / "include/native/windows"}', f'-I{pathlib.Path.home() / "madeira-bcd/dxmt/include/native/windows"}']
        b = subprocess.run([cc, '-std=c++20', '-w', '-DNDEBUG'] + inc + ['-o', str(t / 'v'), str(t / 'v.cpp')], capture_output=True, text=True) if cc else None
        if b is None or b.returncode != 0:
            print('skip: the lifetime model did not build on this host: ' + ((b.stderr.strip().splitlines() or ['no C++ compiler'])[-1][:200] if b else 'no C++ compiler'))
        else:
            off = subprocess.run([str(t / 'v')], capture_output=True, text=True, env={**os.environ, 'MADEIRA_VIEW_PRIVATE_REF': '0'}).stdout
            on = subprocess.run([str(t / 'v')], capture_output=True, text=True, env={**os.environ, 'MADEIRA_VIEW_PRIVATE_REF': '1'}).stdout
            unset = subprocess.run([str(t / 'v')], capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k != 'MADEIRA_VIEW_PRIVATE_REF'}).stdout
            check('key off (0 and unset): every view adds a public reference, as today, and nothing is logged',
                  'two views: public=3 private=1' in off and 'game released: public=2 private=1 alive=1' in off and 'views gone: alive=0' in off
                  and off == unset and 'ERR' not in off, off)
            check('key on: two views leave the public count at the game\'s one reference (Unreal\'s check reads 1), the private count is 3',
                  'start: public=1 private=1' in on and 'two views: public=1 private=3' in on, on)
            check('key on: the resource outlives the game\'s own Release while a view holds it, and dies with the last view',
                  'game released: public=0 private=2 alive=1' in on and 'views gone: alive=0' in on, on)
            check('key on: a view on a resource class without the private calls is left alone',
                  'plain: public=2' in on and 'plain after: public=1' in on, on)
            check('key on: the first views are logged with the public count before -> after and the private count',
                  'ERR [view-ref] madeira-bcd #1 kind=RTV resource=' in on and 'public=2->1 private=2' in on
                  and 'ERR [view-ref] madeira-bcd #2 kind=SRV resource=' in on and 'public=2->1 private=3' in on, on)
else:
    print(f'SKIP the source part: no dxmt sources at {src} (check out the submodule or set DXMT_SRC_DIR)')

print('PASS: DXMT view private references' if ok else 'FAILED: DXMT view private references')
sys.exit(0 if ok else 1)
