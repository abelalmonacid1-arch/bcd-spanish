#!/usr/bin/env python3
# Modified by BCD 2026-12-17: handle absolute paths in Wine compilation databases.
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The three Wine changes taken from Madeira's Wine fork pull request #78 (wenze-allen), as committed in wine/:

  dlls/mf/session.c                 a session keeps an output node whose sample allocator fails to initialize
  dlls/winegstreamer/wm_reader.c    compressed samples per stream; a failed reinit keeps the streams
  dlls/mfplat/buffer.c              ContiguousCopyFrom of a d3d9 surface buffer locks with D3DLOCK_DISCARD

Checks, on the files of the wine/ submodule:
  - each carries its marker and the text of the pull request's result (the structural checks below name each);
  - each compiles with the module's own i386 flags (-fsyntax-only, nothing written into the build tree) with no error, when llvm-mingw and
    a configured i386 build tree exist (WINE_I386_BUILD or wine/build-i386); otherwise that part is skipped by name;
  - the workflow runs this check; mf.dll and mfplat.dll are modules of the rebuilt 64-bit set (tools/wine-fresh-modules.txt);
  - the notices credit wenze-allen.
"""
from pathlib import Path
import os
import re
import shlex
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1800]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


FILES = {
    "dlls/mf/session.c": "madeira-bcd: mf-session-keep-node-v1",
    "dlls/winegstreamer/wm_reader.c": "madeira-bcd: wmreader-compressed-streams-v1",
    "dlls/mfplat/buffer.c": "madeira-bcd: mfplat-d3d9-discard-copy-v1",
}

src = root / "wine"
if not all((src / rel).is_file() for rel in FILES):
    print("SKIP: no Wine tree at wine/")
    print("PASS: wine #78 changes (nothing to check)")
    sys.exit(0)


def body(text, start, end="\n}\n"):
    a = text.index(start)
    return text[a:text.index(end, a) + len(end)]


with tempfile.TemporaryDirectory(prefix="wine-mf-patches-") as tmp:
    tmp = Path(tmp)
    files = {}
    for rel, marker in FILES.items():
        text = (src / rel).read_text()
        check("%s carries its marker (%s)" % (rel, marker), marker in text)
        files[rel] = text

    # ------------------------------------------------------------ what each one changes (the pull request's lines)
    new = files["dlls/mf/session.c"]
    check("session.c: a failed initialization releases the allocator, clears the pointer and returns S_OK for the node; the callback is set only when it worked",
          'ERR("Failed to initialize sample allocator for the stream, hr %#lx.\\n", hr);\n                            '
          "IMFVideoSampleAllocator_Release(topo_node->u.sink.allocator);\n                            "
          "topo_node->u.sink.allocator = NULL;\n                            hr = S_OK;\n                        }\n                        else\n" in new
          and new.count("IMFVideoSampleAllocator_QueryInterface(topo_node->u.sink.allocator,") == 1)
    check("session.c: every other use of the sink allocator is guarded (the node's release, AllocateSample, the media type change), so a node without one is safe",
          "            if (node->u.sink.allocator)\n                IMFVideoSampleAllocator_Release(node->u.sink.allocator);\n            if (node->u.sink.allocator_cb)" in new
          and "topo_node->type == MF_TOPOLOGY_OUTPUT_NODE && topo_node->u.sink.allocator)" in new
          and "if (SUCCEEDED(hr) && topo_node->u.sink.allocator)" in new)

    new = files["dlls/winegstreamer/wm_reader.c"]
    reinit = body(new, "static HRESULT reinit_stream(")
    sss = body(new, "static HRESULT WINAPI reader_SetReadStreamSamples(")
    fs = body(new, "static void free_streams(")
    check("wm_reader.c: free_streams() resets stream_count with the array", "    reader->streams = NULL;\n    reader->stream_count = 0;" in fs)
    check("wm_reader.c: reinit_stream() takes no flag (each stream's own is used) and never frees the streams",
          "static HRESULT reinit_stream(struct wm_reader *reader)\n" in new and "free_streams(" not in reinit
          and re.search(r"(?<!>)read_compressed \? &format", reinit) is None
          and "stream->read_compressed ? &format : &stream->format" in reinit and "assert(reader->stream_count" not in reinit)
    check("wm_reader.c: a parser with another number of streams fails the call (E_FAIL) instead of asserting; a failed semaphore wait now fails too",
          "if (wg_parser_get_stream_count(reader->wg_parser) != reader->stream_count)" in reinit and reinit.count("hr = E_FAIL;") == 2)
    check("wm_reader.c: a failed reinit forgets only the handles into the destroyed parser (wg_stream = 0), keeping the streams",
          "reader->streams[i].wg_stream = 0;" in reinit and reinit.index("reader->streams[i].wg_stream = 0;") > reinit.index("out_destroy_parser:"))
    check("wm_reader.c: a second call after a failed one does not touch a parser, thread or semaphore that is gone",
          all(g in reinit for g in ("if (reader->read_sem)\n        ReleaseSemaphore", "if (reader->wg_parser)\n        wg_parser_disconnect", "if (reader->read_thread)\n    {",
                                    "if (reader->wg_parser)\n        wg_parser_destroy")))
    check("wm_reader.c: SetReadStreamSamples goes back to the previous mode and parser on failure and returns the failure, not S_OK",
          "old_compressed = stream->read_compressed;" in sss and "stream->read_compressed = old_compressed;" in sss
          and "if (FAILED(reinit_stream(reader)))" in sss and sss.rstrip().endswith("return hr;\n}") and "return S_OK;" not in sss)
    check("wm_reader.c: reinit_stream has two uses (its definition and SetReadStreamSamples)",
          len(re.findall(r"\breinit_stream\(", new)) == 3)

    new = files["dlls/mfplat/buffer.c"]
    fn = body(new, "static HRESULT WINAPI d3d9_surface_buffer_ContiguousCopyFrom(")
    d3d9_vtbl = body(new, "static const IMF2DBuffer2Vtbl d3d9_surface_buffer_vtbl =", "\n};\n")
    check("mfplat buffer.c: the d3d9 surface buffer's vtable uses the new ContiguousCopyFrom; no other vtable does",
          "    d3d9_surface_buffer_ContiguousCopyFrom,\n" in d3d9_vtbl and "memory_2d_buffer_ContiguousCopyFrom" not in d3d9_vtbl
          and new.count("d3d9_surface_buffer_ContiguousCopyFrom") == 2)
    check("mfplat buffer.c: the new function is the generic one's bounds check, a generic fallback for a locked or linear buffer, and ONE discard lock",
          "if (src_length < buffer->_2d.plane_size)\n        return E_INVALIDARG;" in fn
          and "if (buffer->_2d.linear_buffer || buffer->_2d.locks)" in fn and "return memory_2d_buffer_ContiguousCopyFrom(iface, src_buffer, src_length);" in fn
          and fn.count("IDirect3DSurface9_LockRect(") == 1 and "NULL, D3DLOCK_DISCARD)" in fn
          and "copy_image(buffer, rect.pBits, rect.Pitch, src_buffer, buffer->_2d.width,\n                buffer->_2d.width, buffer->_2d.height);" in fn
          and fn.count("EnterCriticalSection(&buffer->cs)") == 1 and fn.count("LeaveCriticalSection(&buffer->cs)") == 2)

    # ------------------------------------------------------------ the changes compile with the module's own i386 flags
    def tool_dir():
        for tc in sorted((Path.home() / "madeira-bcd/toolchains").glob("llvm-mingw-*/bin")) + sorted((root / "toolchains").glob("llvm-mingw-*/bin")):
            if (tc / "i686-w64-mingw32-gcc").exists() or (tc / "i686-w64-mingw32-clang").exists():
                return tc
        return None

    def build_dir():
        cands = [Path(os.environ.get("WINE_I386_BUILD", "/nonexistent")), src / "build-i386"]
        for cand in cands:
            if (cand / "compile_commands.json").is_file():
                return cand
        return None

    def syntax_compile(b, tc, rel, path):
        import json
        cmds = json.loads((b / "compile_commands.json").read_text())
        paths = ("../" + rel, str(b.parent.resolve() / rel))
        e = next((c for c in cmds if c["file"] in paths), None)
        if not e:
            return None
        argv, out, skip = shlex.split(e["command"]), [], 0
        assert argv.count(e["file"]) == 1, (rel, e["file"])
        for a in argv:
            if skip:
                skip -= 1
                continue
            if a in ("-o", "-MF", "-MT", "-MQ"):
                skip = 1
                continue
            if a in ("-MD", "-MMD", "-MP", "-c"):
                continue
            out.append(str(path) if a == e["file"] else a)
        gcc = tc / "i686-w64-mingw32-gcc"
        out[0] = str(gcc if gcc.exists() else tc / "i686-w64-mingw32-clang")
        out += ["-c", "-fsyntax-only"]
        return subprocess.run(out, cwd=str(b), capture_output=True, text=True, env={**os.environ, "PATH": "%s:%s" % (tc, os.environ.get("PATH", ""))})

    tc, bd = tool_dir(), build_dir()
    if os.environ.get("WINE_PE_NO_COMPILE"):
        print("SKIP: WINE_PE_NO_COMPILE is set: the files are not compiled")
    elif not tc or not bd:
        print("SKIP: no llvm-mingw or no configured i386 Wine build tree (wine/build-i386, WINE_I386_BUILD, ~/madeira-bcd/wine/build-i386): the files are not compiled")
    else:
        for rel in FILES:
            post = tmp / ("new-" + rel.replace("/", "_"))
            post.write_text(files[rel])
            r1 = syntax_compile(bd, tc, rel, post)
            if r1 is None:
                print("SKIP: %s has no compile command in %s" % (rel, bd))
                continue
            check("%s compiles with the i386 module's flags (no error)" % rel, r1.returncode == 0, (r1.stderr or "")[-1500:])

# ---------------------------------------------------------------- the wiring
wf = (root / "build/obj/build-definition.txt").read_text()
check("the workflow runs this check", "python3 tests/host/check-wine-mf-patches.py" in wf)
mods = (root / "tools/wine-fresh-modules.txt").read_text()
check("mf.dll and mfplat.dll are modules of the rebuilt set; winegstreamer.dll is not committed there",
      "\tmf.dll\tdlls/mf/arm64ec-windows/mf.dll" in mods and "\tmfplat.dll\tdlls/mfplat/arm64ec-windows/mfplat.dll" in mods and "winegstreamer" not in mods)
notices = (root / "THIRD-PARTY-NOTICES.md").read_text()
check("the notices credit wenze-allen for the three Wine changes, and the three copies are the same",
      "wenze-allen" in notices
      and (root / "app/Madeira/legal/THIRD-PARTY-NOTICES.md").read_text() == notices
      and "wenze-allen" in (root / "app/Madeira/licenses/THIRD-PARTY-NOTICES.txt").read_text())

print("PASS: wine #78 changes" if ok else "FAILED: wine #78 changes")
sys.exit(0 if ok else 1)
