# SPDX-License-Identifier: GPL-3.0-or-later
# The environment of every build step (mk/run.py sources it, then the step, from the repository root).
R="$(pwd)"
export GITHUB_WORKSPACE="$R"
# Homebrew's bison, llvm and lld before the system's (later entries win, as the build always had them).
export PATH="/opt/homebrew/opt/lld/bin:/opt/homebrew/opt/llvm/bin:/opt/homebrew/opt/bison/bin:$PATH"
MINGW_DIR="$R/toolchains/llvm-mingw-20260421-ucrt-macos-universal"
export MADEIRA_MSC_INCLUDE="$R/madeira-d3d12/third_party/metal-shader-converter/include"
NCPU="$(sysctl -n hw.ncpu)"

# A PATH on which CMake finds no Homebrew prefix: /opt/homebrew/bin replaced by a directory of links to its programs,
# /opt/homebrew/sbin left out, and a pip cmake (build/obj/cmake-venv) first. Homebrew's fmt otherwise ends up in FEX's
# mingw builds.
path_without_homebrew_prefix() {
    local shim="$R/build/obj/homebrew-shim/bin" venv="$R/build/obj/cmake-venv" n p out=""
    mkdir -p "$shim"
    for n in /opt/homebrew/bin/*; do
        [ -e "$shim/${n##*/}" ] || [ -L "$shim/${n##*/}" ] || ln -s "$n" "$shim/${n##*/}"
    done
    if [ ! -x "$venv/bin/cmake" ]; then
        uv venv -q "$venv"
        uv pip install -q --python "$venv/bin/python" cmake==4.5.1
    fi
    local IFS=:
    for p in $PATH; do
        case "$p" in
            /opt/homebrew/sbin) ;;
            /opt/homebrew/bin) out="$out:$shim" ;;
            *) out="$out:$p" ;;
        esac
    done
    PATH="$venv/bin${out}"
    export PATH
}
