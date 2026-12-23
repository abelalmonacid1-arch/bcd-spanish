#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 125hz
# Madeira Converter Exception: see LICENSE-EXCEPTION.md
"""First-run setup in the library (app/Madeira/Onboarding.swift), on the host."""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
app = root / 'app/Madeira'
SWIFTC = os.environ.get('SWIFTC') or shutil.which('swiftc') or str(Path.home() / '.local/share/swiftly/bin/swiftc')
failures = 0


def require(condition, label):
    global failures
    print(('PASS: ' if condition else 'FAIL: ') + label)
    if not condition:
        failures += 1


onboarding = (app / 'Onboarding.swift').read_text()

rules = onboarding[onboarding.index('// MARK: - Rules'):onboarding.index('// MARK: - Setup model')]

# ------------------------------------------------------------------ compiled rules
checks = r'''
import Foundation
@main struct Checks {
    static var failed = 0
    static func expect(_ condition: Bool, _ label: String) {
        print((condition ? "PASS: " : "FAIL: ") + label)
        if !condition { failed += 1 }
    }
    static func main() {
        typealias R = OnboardingRules
        let full: [R.Step] = [.welcome, .jit, .signIn, .dockClient, .done]

        // JIT is always present; Steam pages still follow their feature switches.
        expect(R.steps(signIn: true, dock: true) == full, "with Dock: JIT, sign-in, then Valve's client components")
        expect(R.steps(signIn: true, dock: false) == [.welcome, .jit, .signIn, .done],
               "without Dock: JIT and sign-in, no components page")
        expect(R.steps(signIn: false, dock: true) == full, "Dock keeps the sign-in page after JIT (it needs a sign-in)")
        expect(R.steps(signIn: true, dock: true, localDevVPN: true) == [.welcome, .localDevVPN, .jit, .signIn, .dockClient, .done]
               && R.steps(signIn: false, dock: false, localDevVPN: true) == [.welcome, .localDevVPN, .jit, .done],
               "LocalDevVPN missing: its page comes first, before JIT")
        expect(R.position(of: .localDevVPN, in: [.welcome, .localDevVPN, .jit, .done])! == (1, 2)
               && R.Step.localDevVPN.rawValue == "localdevvpn", "LocalDevVPN's page counts as step 1")
        expect(R.steps(signIn: false, dock: false) == [.welcome, .jit, .done],
               "JIT remains when Steam setup is unavailable")
        // Wine Mono (revision 3): offered when this device has none, before done; after an
        // update from revision 2 only it is shown.
        // The Visual C++ runtime (revision 4): only on builds without it; the owner's builds
        // bundle it, so an update to revision 4 opens nothing there.
        expect(R.Step.vcRuntime.rawValue == "vc-runtime" && R.Step.vcRuntime.introduced == 4
               && R.steps(signIn: true, dock: true, wineMono: true, vcRuntime: true) == [.welcome, .jit, .signIn, .dockClient, .wineMono, .vcRuntime, .done]
               && R.steps(signIn: true, dock: true, wineMono: true, vcRuntime: true, since: 3) == [.welcome, .vcRuntime, .done]
               && !R.shouldShow(seen: 3, enabled: true, steps: R.steps(signIn: true, dock: true, wineMono: false, vcRuntime: false, since: 3))
               && R.shouldShow(seen: 3, enabled: true, steps: R.steps(signIn: true, dock: true, vcRuntime: true, since: 3))
               && R.hasSetup([.welcome, .vcRuntime, .done]),
               "revision 4 adds the VC++ runtime page, shown after an update only where the runtime is missing")
        expect(R.steps(signIn: true, dock: true, wineMono: true) == [.welcome, .jit, .signIn, .dockClient, .wineMono, .done],
               "Wine Mono's page comes last, before done")
        expect(R.steps(signIn: true, dock: true, localDevVPN: true, wineMono: true, since: 2) == [.welcome, .wineMono, .done]
               && R.steps(signIn: true, dock: true, localDevVPN: true, wineMono: true, since: 1) == [.welcome, .localDevVPN, .wineMono, .done],
               "after an update only the pages added since the revision seen")
        expect(!R.shouldShow(seen: 2, enabled: true, steps: R.steps(signIn: true, dock: true, wineMono: false, since: 2))
               && R.shouldShow(seen: 2, enabled: true, steps: R.steps(signIn: true, dock: true, wineMono: true, since: 2))
               && R.hasSetup([.welcome, .wineMono, .done]),
               "an update shows setup only when a new page applies (Wine Mono missing)")
        expect(R.hasSetup(full) && R.hasSetup([.welcome, .jit, .done])
               && !R.hasSetup([.welcome, .done]), "hasSetup")

        // Night round 2026-11-11 (A1 S8; HZCYB2, C4X44R, WMCY7N): a copy signed without get-task-allow has the welcome page (with its message) and done.
        expect(R.steps(signIn: true, dock: true, localDevVPN: true, wineMono: true, vcRuntime: true, debuggable: false) == [.welcome, .done]
               && R.steps(signIn: true, dock: true, debuggable: false, since: 2) == [.welcome, .done]
               && R.steps(signIn: true, dock: true, debuggable: true) == full && R.steps(signIn: true, dock: true) == full,
               "no get-task-allow: only welcome and done (no LocalDevVPN, JIT, sign-in, Dock client, Wine Mono or VC++ page); a debuggable copy keeps its pages")
        expect(R.hasSetup([.welcome, .done], debuggable: false) && !R.hasSetup([.welcome, .done], debuggable: true) && !R.hasSetup([.welcome, .done])
               && R.hasSetup(full, debuggable: true), "hasSetup: a copy that cannot use JIT has a message to show")
        expect(R.shouldShow(seen: 0, enabled: true, steps: [.welcome, .done], debuggable: false)
               && R.shouldShow(seen: R.revision - 1, enabled: true, steps: [.welcome, .done], debuggable: false)
               && !R.shouldShow(seen: R.revision, enabled: true, steps: [.welcome, .done], debuggable: false)
               && !R.shouldShow(seen: 0, enabled: false, steps: [.welcome, .done], debuggable: false)
               && !R.shouldShow(seen: 0, enabled: true, steps: [.welcome, .done]),
               "no get-task-allow: setup opens once for the message (and MADEIRA_ONBOARDING = 0, or a finished revision, still keep it closed)")

        // First-run decision.
        expect(R.shouldShow(seen: 0, enabled: true, steps: full), "new install shows setup")
        expect(R.shouldShow(seen: R.revision - 1, enabled: true, steps: full),
               "an update that raised the revision shows setup once more")
        expect(!R.shouldShow(seen: R.revision, enabled: true, steps: full)
               && !R.shouldShow(seen: R.revision + 1, enabled: true, steps: full),
               "setup finished or skipped at this revision (or a later one, after a downgrade) stays closed")
        expect(!R.shouldShow(seen: 0, enabled: false, steps: full), "MADEIRA_ONBOARDING=0 never shows it")
        expect(!R.shouldShow(seen: 0, enabled: true, steps: [.welcome, .done]),
               "synthetic setup with no middle page never shows")

        // The revision in UserDefaults.
        let suite = "madeira-onboarding-check"
        let defaults = UserDefaults(suiteName: suite)!
        defaults.removePersistentDomain(forName: suite)
        expect(R.shouldShow(seen: defaults.integer(forKey: R.revisionKey), enabled: true, steps: full), "missing key (fresh install) shows setup")
        defaults.set(true, forKey: "madeiraOnboardingDone")
        expect(R.shouldShow(seen: defaults.integer(forKey: R.revisionKey), enabled: true, steps: full),
               "setup finished before revisions (only madeiraOnboardingDone) shows once more")
        defaults.set(R.revision, forKey: R.revisionKey)
        expect(!R.shouldShow(seen: defaults.integer(forKey: R.revisionKey), enabled: true, steps: full), "stored revision hides setup")
        defaults.removePersistentDomain(forName: suite)

        // Navigation and the step counter.
        var walked: [R.Step] = [.welcome]
        while let next = R.next(after: walked.last!, in: full) { walked.append(next) }
        expect(walked == full, "Next walks every page in order")
        expect(R.next(after: .done, in: full) == nil, "done is the last page")
        expect(R.next(after: .dockClient, in: [.welcome, .jit, .signIn, .done]) == nil,
               "a page not in the list ends setup")
        expect(R.next(after: .signIn, in: [.welcome, .jit, .signIn, .done]) == .done,
               "without Dock, sign-in leads to done")
        expect(R.position(of: .jit, in: full)! == (1, 3)
               && R.position(of: .signIn, in: full)! == (2, 3)
               && R.position(of: .dockClient, in: full)! == (3, 3), "step n of m with Dock")
        expect(R.position(of: .jit, in: [.welcome, .jit, .signIn, .done])! == (1, 2)
               && R.position(of: .signIn, in: [.welcome, .jit, .signIn, .done])! == (2, 2),
               "two steps without Dock")
        expect(R.position(of: .welcome, in: full) == nil && R.position(of: .done, in: full) == nil, "no counter on welcome and done")

        // The switch: default on; env.MADEIRA_ONBOARDING = 0 in bcd.cfg; the environment.
        let docs = MadeiraConfig.documents!
        try? FileManager.default.createDirectory(at: docs, withIntermediateDirectories: true)
        let cfg = docs.appendingPathComponent("bcd.cfg")
        try? FileManager.default.removeItem(at: cfg)
        unsetenv("MADEIRA_ONBOARDING")
        expect(R.enabled, "MADEIRA_ONBOARDING is on by default")
        setenv("MADEIRA_ONBOARDING", "0", 1)
        expect(!R.enabled, "MADEIRA_ONBOARDING=0 in the environment turns setup off")
        unsetenv("MADEIRA_ONBOARDING")
        try! "# notes\nenv.MADEIRA_ONBOARDING = 0\n".write(to: cfg, atomically: true, encoding: .utf8)
        expect(!R.enabled, "env.MADEIRA_ONBOARDING = 0 in bcd.cfg turns setup off")
        try! "env.MADEIRA_ONBOARDING = 1\n".write(to: cfg, atomically: true, encoding: .utf8)
        expect(R.enabled, "env.MADEIRA_ONBOARDING = 1 keeps it on")
        exit(failed == 0 ? 0 : 1)
    }
}
'''
with tempfile.TemporaryDirectory(prefix='madeira-onboarding-check-') as tmp:
    folder = Path(tmp)
    (folder / 'Rules.swift').write_text('import Foundation\n' + rules)
    (folder / 'Checks.swift').write_text(checks)
    home = folder / 'home'
    home.mkdir()
    exe = folder / 'check'
    build = subprocess.run([SWIFTC, '-parse-as-library', '-swift-version', '5', '-o', str(exe),
                            str(folder / 'Rules.swift'), str(app / 'MadeiraConfig.swift'), str(folder / 'Checks.swift')],
                           capture_output=True, text=True)
    require(build.returncode == 0, 'production onboarding rules and MadeiraConfig compile on the host')
    if build.returncode:
        sys.stdout.write(build.stderr[-4000:])
    else:
        env = dict(os.environ, HOME=str(home), CFFIXED_USER_HOME=str(home))
        env.pop('MADEIRA_ONBOARDING', None)
        run = subprocess.run([str(exe)], env=env, capture_output=True, text=True)
        sys.stdout.write(run.stdout)
        if run.returncode:
            sys.stdout.write(run.stderr[-4000:])
        require(run.returncode == 0, 'onboarding rule checks pass')

if failures:
    print(f'check-onboarding: {failures} FAILED')
    sys.exit(1)
print('check-onboarding: PASS')
