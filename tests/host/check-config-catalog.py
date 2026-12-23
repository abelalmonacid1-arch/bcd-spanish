#!/usr/bin/env python3
"""Every option the code reads must be in Settings › All settings.

Regenerates the catalog in memory from the sources (build/tools/gen-config-catalog.py)
and fails when app/Madeira/ConfigCatalog.generated.swift differs, so a new
bcd.cfg key or env switch cannot be added without appearing in Settings.
"""
import os, subprocess, sys
R = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
rc = subprocess.run([sys.executable, os.path.join(R, "build/tools/gen-config-catalog.py"), "--check"]).returncode
ok = rc == 0
print("PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)
