# SPDX-License-Identifier: GPL-3.0-or-later
# The build of BCD on a Mac (see AGENTS.md):
#
#   make build    TEAM_ID=<team> BUNDLE_ID=<bundle id> [MSC_PKG=<Metal Shader Converter pkg>]
#                 every build step whose inputs changed (mk/run.py, mk/steps), then the signed archive and build/out/BCD.ipa
#   make install  DEVICE=<udid or name>, and what make build needs: build, then install on the device
#   make steps    the build steps only (no signing)
#   make list     the build steps, and why each would run
#   make check    the checks of mk/checks.txt (mk/check.py); CHECK=<name substring> runs only those
#   make sources  the worktrees of build/pins.txt (build/src)
#   make pristine the submodules back at their pinned commits, without changes to tracked files (build directories stay)
#   make clean    the steps' state, logs and output (build/stamps, build/logs, build/out)
#
# REDO=<step,...> runs those steps again; ONLY=<step,...> runs only those.

SHELL := /bin/bash
RUN := python3 mk/run.py $(if $(REDO),--redo $(REDO)) $(if $(ONLY),--only $(ONLY))

.PHONY: build install steps list check sources pristine clean

steps:
	$(RUN)

build: steps
	bash mk/archive.sh

install: build
	bash mk/install.sh

list:
	python3 mk/run.py --list

check:
	python3 mk/check.py $(CHECK)

sources:
	tools/src.sh --all

pristine:
	git submodule update --init --recursive --force
	git submodule foreach --recursive 'git reset -q --hard'

clean:
	rm -rf build/stamps build/logs build/out
