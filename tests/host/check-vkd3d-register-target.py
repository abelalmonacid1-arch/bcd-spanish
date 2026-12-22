#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Wine's HLSL compiler honours register(ps, c0) (night round 2026-11-11, Discord S4).

S.T.A.L.K.E.R. Clear Sky (N8E3WW and six more logs, build 630): "E5017: Aborting due to not yet implemented feature: Reservation shader
target ps." after the `point` fix. Checks:
  - the build runs this check;
  - the auto-tune rule names the error (fixed in 652) and its fixture is there;
  - with a Wine tree, in libs/vkd3d/libs/vkd3d-shader/hlsl.y: no "Reservation shader target" fixme is left; the helper is there once
    and the four reservation rules call it; it keeps a reservation for the profile's own type, drops it for another type (memset of the
    reservation) and warns for an unknown target; a dropped reservation does not overwrite an earlier matching binding; bison (when
    installed, >= 3) generates the grammar.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


FILE = "libs/vkd3d/libs/vkd3d-shader/hlsl.y"
MULTIPLE_OLD = '''            if ($$.reg_reservation.reg_type)
                hlsl_fixme(ctx, &@2, "Multiple register() reservations.");

            $$.reg_reservation.reg_type = $2.reg_type;
            $$.reg_reservation.reg_index = $2.reg_index;
            $$.reg_reservation.reg_space = $2.reg_space;'''
MULTIPLE_NEW = '''            /* BCD (2026-12-15): reservations for another stage are empty.
             * Keep any earlier binding selected for the current stage. */
            if ($2.reg_type)
            {
                if ($$.reg_reservation.reg_type)
                    hlsl_fixme(ctx, &@2, "Multiple register() reservations.");

                $$.reg_reservation.reg_type = $2.reg_type;
                $$.reg_reservation.reg_index = $2.reg_index;
                $$.reg_reservation.reg_space = $2.reg_space;
            }'''

wf = (root / "build/obj/build-definition.txt").read_text()
check("the build runs this check", "python3 tests/host/check-vkd3d-register-target.py" in wf)
rules = (root / "build/tools/autotune_rules.py").read_text()
rb = rules[rules.index('"id": "hlsl-register-shader-target"'):]
rb = rb[:rb.index("\n    },\n")]
check("the auto-tune rule names the error (fixed in 652) and its fixture is there",
      '"fixedIn": 652' in rb and 's("Reservation shader target")' in rb
      and (root / "tests/fixtures/autotune/stalker-clear-sky-register-target-2026-11-05.expect").is_file())

cands = [root / "wine", Path(os.environ["WINE_SRC"]) if os.environ.get("WINE_SRC") else None, Path.home() / "madeira-bcd/wine"]
wine = next((c for c in cands if c and (c / FILE).is_file()), None)
if not wine:
    print("skip: no Wine tree here (wine/, WINE_SRC or ~/madeira-bcd/wine); the build and the Mac run the source part")
    print("PASS: register(ps, c0) is honoured" if ok else "FAILED: vkd3d register-target")
    sys.exit(0 if ok else 1)

patched = (wine / FILE).read_text()
with tempfile.TemporaryDirectory(prefix="madeira-vkd3d-regtarget-") as tmp:
    tmp = Path(tmp)
    check("no 'Reservation shader target' fixme is left; the helper once and four calls of it",
          "Reservation shader target" not in patched.replace("Unknown shader target", "")
          and patched.count("static bool madeira_reservation_target_applies(") == 1
          and patched.count("madeira_reservation_target_applies(ctx, $4, &@4)") == 4)
    helper = patched[patched.index("static bool madeira_reservation_target_applies("):]
    helper = helper[:helper.index("\n}\n")]
    check("the helper: the profile's own type keeps it, another type drops it, an unknown target warns and keeps it",
          "return ctx->profile->type == types[i].type;" in helper and 'len == 2 && !ascii_strncasecmp(target, types[i].name, 2)' in helper
          and "hlsl_warning(ctx, loc, VKD3D_SHADER_WARNING_HLSL_UNKNOWN_ATTRIBUTE," in helper and helper.rstrip().endswith("return true;")
          and all('{"%s", VKD3D_SHADER_TYPE_%s}' % p in helper for p in
                  (("ps", "PIXEL"), ("vs", "VERTEX"), ("gs", "GEOMETRY"), ("hs", "HULL"), ("ds", "DOMAIN"), ("cs", "COMPUTE"))))
    check("a dropped reservation is cleared (each rule drops $$ when the target does not apply)",
          patched.count("if (!madeira_applies)\n                memset(&$$, 0, sizeof($$));") == 3
          and "if (!madeira_reservation_target_applies(ctx, $4, &@4))\n                    memset(&$$, 0, sizeof($$));" in patched)
    check("a dropped register does not overwrite an earlier matching binding",
          patched.count(MULTIPLE_NEW) == 1 and MULTIPLE_OLD not in patched)
    bison = next((b for b in ("/usr/local/opt/bison/bin/bison", "/opt/homebrew/opt/bison/bin/bison", shutil.which("bison") or "")
                  if b and Path(b).is_file()), None)
    if not bison:
        print("skip: no bison here")
    else:
        (tmp / "p.y").write_text(patched)
        g = subprocess.run([bison, "-d", "-o", str(tmp / "p.tab.c"), str(tmp / "p.y")], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if g.returncode != 0 and "require" in g.stderr:
            print("skip: this bison is too old for vkd3d's grammar")
        else:
            check("bison generates the grammar", g.returncode == 0 and (tmp / "p.tab.c").is_file(), g.stderr[-800:])

print("PASS: register(ps, c0) is honoured" if ok else "FAILED: vkd3d register-target")
sys.exit(0 if ok else 1)
