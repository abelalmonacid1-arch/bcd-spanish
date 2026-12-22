#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Six more words Direct3D 9 allows as names are names in Wine's HLSL compiler (night round 2026-11-11, G11 S2).

`line`, `lineadj`, `triangle`, `triangleadj`, `linear` and `centroid` as a variable name fail in stock vkd3d with "E5000: syntax error,
unexpected KW_<WORD>" (vkd3d reserves the Shader Model 4/5 words); Microsoft's Direct3D 9 compiler does not. The wine submodule's
libs/vkd3d/libs/vkd3d-shader/hlsl.l carries the change. Checks:
  - the build runs this check;
  - with a Wine tree (wine/ of this tree, WINE_SRC or ~/madeira-bcd/wine; skipped without it): each of the six words has a keyword rule that
    needs white space and a letter or underscore after the word, before a name rule that resolves the identifier, and the stock rule is gone;
    flex turns the lexer into a scanner with no warning.
"""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


FILE = "libs/vkd3d/libs/vkd3d-shader/hlsl.l"
WORDS = [("centroid", "KW_CENTROID"), ("line", "KW_LINE"), ("lineadj", "KW_LINEADJ"), ("linear", "KW_LINEAR"),
         ("triangle", "KW_TRIANGLE"), ("triangleadj", "KW_TRIANGLEADJ")]


def stock_rule(word, token):
    """vkd3d's own rule: the word is always the keyword."""
    return "%-24s{return %s;%s}\n" % (word, token, " " * (31 - len("return ;") - len(token)))


def keyword_rule(word, token):
    return "%s/({WS}|{NEWLINE})+[A-Za-z_] {return %s;}\n" % (word, token)


def name_rule(word):
    return ("%-24s{\n                            struct hlsl_ctx *ctx = yyget_extra(yyscanner);\n"
            "                            return resolve_identifier(ctx, yytext, &yylval->identifier);\n                        }\n" % word)


wf = (root / "build/obj/build-definition.txt").read_text()
check("the build runs this check", "python3 tests/host/check-vkd3d-keyword-names.py" in wf)

cands = [root / "wine", Path(os.environ["WINE_SRC"]) if os.environ.get("WINE_SRC") else None, Path.home() / "madeira-bcd/wine"]
wine = next((c for c in cands if c and (c / FILE).is_file()), None)
if not wine:
    print("skip: no Wine tree here (wine/, WINE_SRC or ~/madeira-bcd/wine); the CI and the Mac run the source part")
    print("PASS: six more words are names in the HLSL compiler" if ok else "FAILED: vkd3d keyword names")
    sys.exit(0 if ok else 1)

lex = (wine / FILE).read_text()
for w, tok in WORDS:
    check("`%s`: the keyword needs white space and a letter or underscore after it; the stock rule is gone; the name rule resolves the identifier" % w,
          lex.count(keyword_rule(w, tok) + name_rule(w)) == 1 and stock_rule(w, tok) not in lex)
flex = shutil.which("flex")
if not flex:
    print("skip: no flex here")
else:
    with tempfile.TemporaryDirectory(prefix="madeira-vkd3d-kwnames-") as tmp:
        tmp = Path(tmp)
        (tmp / "p.l").write_text(lex)
        fp = subprocess.run([flex, "-o", str(tmp / "hlsl.yy.c"), str(tmp / "p.l")], capture_output=True, text=True)
        check("flex builds the scanner with no warning", fp.returncode == 0 and not fp.stderr, fp.stderr)

print("PASS: six more words are names in the HLSL compiler" if ok else "FAILED: vkd3d keyword names")
sys.exit(0 if ok else 1)
