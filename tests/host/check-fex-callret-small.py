#!/usr/bin/env python3
"""Check the opt-in small call-ret region (MADEIRA_FEX_CALLRET_RESERVE_KB) in the committed ARM64EC FEX sources.

Reads build/src/fex-xtajit64 (tests/host/fex_chain.py) and needs a host C++ compiler; no Wine, FEX build or game.
1. The tree carries the elided call-ret stack and the small-region marker
   (callret-small-v1); no code in Core.cpp or CallRetStack.h sizes the region
   with the 8 MiB constant or places the default location with
   CALLRET_DEFAULT_OFFSET.
2. The MADEIRA_FEX_CALLRET_RESERVE_KB parsing (Module.cpp) and
   CallRetStackBytes/CallRetDefaultOffset (InternalThreadState.h), compiled on
   the host from the committed text: unset, 0, below 64, 8192 or more, or the
   stack kept (MADEIRA_FEX_CALLRET_ELIDE=0) give today's 8 MiB and 4 MiB; 64
   gives a 64 KiB reservation (56 KiB region, default in its middle), N rounds
   up to 64 KiB; every region with its two guard pages is a whole number of
   64 KiB granules and its default location lies inside it.
3. CI runs this check; catalog entry; list policy
   name and range.
"""
from pathlib import Path
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sys.path.insert(0, str(root / 'tests/host'))
import fex_chain

ev = load('fexpatch_eval', root / 'tests/host/fexpatch_eval.py')

HEADER = 'FEXCore/include/FEXCore/Debug/InternalThreadState.h'
MODULE = 'Source/Windows/ARM64EC/Module.cpp'
CORE = 'FEXCore/Source/Interface/Core/Core.cpp'
STACK = 'Source/Windows/Common/CallRetStack.h'
EMITTER = 'FEXCore/Source/Interface/Core/ArchHelpers/Arm64Emitter.cpp'
MARKER = 'callret-small-v1 madeira-bcd'

fex = fex_chain.source(root, 'ec')
patched = {rel: (fex / rel).read_text() for rel in (HEADER, MODULE, CORE, STACK, EMITTER)}

# 1. The elided stack and the small region are in the tree.
assert 'callret-elide-v1 madeira-bcd' in patched[MODULE]
assert MARKER in patched[MODULE]

# Every remaining use of the constants in the two files is a comment.
for rel in (CORE, STACK):
    code = ev.strip_comments(patched[rel])
    assert 'CALLRET_STACK_SIZE' not in code and 'CALLRET_DEFAULT_OFFSET' not in code, rel
    assert 'FEXCore::Core::CallRetStackBytes()' in code, rel
stack = ev.strip_comments(patched[STACK])
for needle in ('CallRetStackAllocSize = FEXCore::Core::CallRetStackBytes() + 2 * FEXCore::Utils::FEX_PAGE_SIZE',
               'VirtualName("FEXMem_CallRetStacks", CallRetStackAlloc, CallRetStackAllocSize)',
               'VirtualTHPControl(CallRetStackAlloc, CallRetStackAllocSize,',
               'VirtualAlloc(Thread->CallRetStackBase, FEXCore::Core::CallRetStackBytes(), MEM_COMMIT',
               'ZeroScrub(Thread->CallRetStackBase, FEXCore::Core::CallRetStackBytes())',
               'Base + FEXCore::Core::CallRetDefaultOffset()'):
    assert needle in stack, needle
core = ev.strip_comments(patched[CORE])
assert 'VirtualDontNeed(Thread->CallRetStackBase, FEXCore::Core::CallRetStackBytes())' in core
assert 'crend = crbase + FEXCore::Core::CallRetStackBytes()' in core
assert 'default_loc = crbase + FEXCore::Core::CallRetDefaultOffset()' in core
assert 'CREnd = CRBase + FEXCore::Core::CallRetStackBytes()' in core

# 2. The parsing and helpers, compiled on the host from the committed text.
module = patched[MODULE]
m = re.search(r'\n(  \{\n    /\* callret-small-v1 madeira-bcd:.*?\n  \}\n)#endif\n', module, re.S)
assert m, 'the Module.cpp block'
block = m.group(1)
header = patched[HEADER]
h = re.search(r'\n(inline size_t CallRetStackBytes\(\) \{.*?\n\}\n\ninline size_t CallRetDefaultOffset\(\) \{.*?\n\}\n)', header, re.S)
assert h, 'the InternalThreadState.h helpers'
size = int(re.search(r'CALLRET_STACK_SIZE \{(0x[0-9a-f]+)\}', header).group(1), 16)
default = int(re.search(r'CALLRET_DEFAULT_OFFSET \{(0x[0-9a-f]+)\}', header).group(1), 16)
assert size == 8 << 20 and default == 4 << 20
program = f'''
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#define FEX_IOS_HOST 1
#define ARCHITECTURE_arm64ec 1
extern "C" uint32_t IosCallRetReserveBytes = 0;
extern "C" uint32_t IosCallRetStackElided = 0;
namespace FEXCore::Utils {{ constexpr uint64_t FEX_PAGE_SIZE = 4096; }}
namespace LogMan::Msg {{ template <typename... A> void IFmt(const char*, A...) {{}} }}
namespace FEXCore::Core {{
struct InternalThreadState {{
  static constexpr size_t CALLRET_STACK_SIZE {{{size:#x}}};
  static constexpr size_t CALLRET_DEFAULT_OFFSET {{{default:#x}}};
}};
{h.group(1)}
}}
int main(int argc, char** argv) {{
  IosCallRetStackElided = (uint32_t)atoi(argv[1]);
{block}
  printf("%llu %llu\\n", (unsigned long long)FEXCore::Core::CallRetStackBytes(),
         (unsigned long long)FEXCore::Core::CallRetDefaultOffset());
  return 0;
}}
'''
cxx = shutil.which('clang++') or shutil.which('c++')
assert cxx, 'a host C++ compiler is needed'
with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / 'parse.cpp'
    exe = Path(tmp) / 'parse'
    src.write_text(program)
    r = subprocess.run([cxx, '-std=gnu++20', '-Wall', '-Werror', '-o', str(exe), str(src)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-3000:]

    def run(value, elided=1):
        env = {k: v for k, v in os.environ.items() if k != 'MADEIRA_FEX_CALLRET_RESERVE_KB'}
        if value is not None:
            env['MADEIRA_FEX_CALLRET_RESERVE_KB'] = value
        out = subprocess.run([str(exe), str(elided)], env=env, capture_output=True, text=True, check=True).stdout.split()
        return int(out[0]), int(out[1])

    today = (size, default)
    for value in (None, '', '0', '1', '16', '63', '-64', '8192', '9000', '65536', 'abc'):
        assert run(value) == today, value
    assert run('64', elided=0) == today and run('1024', elided=0) == today, 'kept stack must keep 8 MiB'
    page = 4096
    for kb, total in ((64, 64 << 10), (65, 128 << 10), (100, 128 << 10), (128, 128 << 10), (1000, 1024 << 10),
                      (8191, 8192 << 10)):
        got_size, got_default = run(str(kb))
        assert got_size == total - 2 * page, (kb, hex(got_size))
        assert (got_size + 2 * page) % (64 << 10) == 0
        assert got_default == got_size // 2 and got_default % 16 == 0
        # GetInfoThread: [Base - page, Base + size + page) holds the default location.
        base = 0x7d00001000
        alloc_base, alloc_end, location = base - page, base + got_size + page, base + got_default
        assert alloc_base <= base <= location < base + got_size < alloc_end
        assert alloc_end - alloc_base == total
    assert run('64') == ((64 << 10) - 2 * page, ((64 << 10) - 2 * page) // 2)

# 3. CI, catalog, list policy.
workflow = (root / 'build/obj/build-definition.txt').read_text()
assert 'python3 tests/host/check-fex-callret-small.py' in workflow
catalog = (root / 'build/tools/gen-config-catalog.py').read_text()
assert '"env.MADEIRA_FEX_CALLRET_RESERVE_KB"' in catalog
assert 'key: "env.MADEIRA_FEX_CALLRET_RESERVE_KB"' in (root / 'app/Madeira/ConfigCatalog.generated.swift').read_text()
policy = (root / 'app/Madeira/GameRecommendationsList.swift').read_text()
assert '"MADEIRA_FEX_CALLRET_RESERVE_KB",' in policy and '(64...8191).contains(n)' in policy

print('call-ret small region: elided stack and marker in the committed tree, no 8 MiB use left in Core.cpp/CallRetStack.h; '
      'host-compiled parsing: unset/0/<64/>=8192/stack kept = 8 MiB + 4 MiB, 64 KB = one 64 KiB granule (56 KiB region, '
      'middle default), N rounds up to 64 KiB; CI, catalog, list policy')
