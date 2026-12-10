#!/usr/bin/env bash
# Installs DinoDedupe (the `dinodedupe` command) on macOS or Linux.
#
# Installs uv if it is missing, then installs DinoDedupe from this folder with
# exactly the package versions in uv.lock, in its own environment. uv also provides
# Python 3.12, so Python doesn't need to be installed first. No admin rights needed.
#
# Linux with an NVIDIA graphics card: asks whether to install the GPU version of
# PyTorch (about 2.5 GB, much faster) or the CPU version (about 200 MB).
# macOS: the standard version is installed; it uses the Apple GPU when available.
#
# Usage:  bash install.sh          (asks if there is a choice)
#         bash install.sh --gpu    (GPU version without asking)
#         bash install.sh --cpu    (CPU version without asking)

set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MIN_UV_MINOR=13   # uv 0.13 is the first version tested with --torch-backend for tool installs

fail() {
    echo "ERROR: $1" >&2
    exit 1
}

choice=""
for arg in "$@"; do
    case "$arg" in
        --gpu) [ -z "$choice" ] || fail "Choose either --gpu or --cpu, not both."; choice="gpu" ;;
        --cpu) [ -z "$choice" ] || fail "Choose either --gpu or --cpu, not both."; choice="cpu" ;;
        -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
        *) fail "Unknown option: $arg (use --gpu, --cpu or --help)" ;;
    esac
done
[ -f "$REPO/uv.lock" ] || fail "uv.lock not found next to install.sh. Run the installer from the DinoDedupe folder."

# ----------------------------------------------------------------- 1. uv
UV_HOME="$HOME/.local/bin"            # where uv's own installer puts uv
if ! command -v uv >/dev/null 2>&1 && [ -x "$UV_HOME/uv" ]; then
    export PATH="$UV_HOME:$PATH"       # installed before, but this shell doesn't know yet
fi
if ! command -v uv >/dev/null 2>&1; then
    echo "Installing uv, the program that installs DinoDedupe and its Python..."
    if command -v curl >/dev/null 2>&1; then
        curl -LsSf https://astral.sh/uv/install.sh | sh
    elif command -v wget >/dev/null 2>&1; then
        wget -qO- https://astral.sh/uv/install.sh | sh
    else
        fail "Neither curl nor wget is installed, so uv can't be downloaded."
    fi
    export PATH="$UV_HOME:$PATH"
    command -v uv >/dev/null 2>&1 || fail "uv could not be installed."
fi
uv_version="$(uv --version | cut -d' ' -f2)"
IFS=. read -r uv_major uv_minor _ <<< "$uv_version"
if [ "$uv_major" -eq 0 ] && [ "$uv_minor" -lt "$MIN_UV_MINOR" ]; then
    fail "uv $uv_version is too old (need 0.$MIN_UV_MINOR or newer). Update it with: uv self update"
fi
echo "Using uv $uv_version."

# ----------------------------------------------------------------- 2. GPU or CPU version of PyTorch
backend=""                             # empty on macOS: the standard build is used
if [ "$(uname -s)" = "Darwin" ]; then
    [ "$choice" != "gpu" ] || echo "Note: on macOS the standard version is installed; it uses the Apple GPU when available."
    use_gpu="mac"                      # standard PyPI build, nothing to choose
else
    has_nvidia="no"
    if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then
        has_nvidia="yes"
    fi
    if [ "$choice" = "gpu" ]; then
        use_gpu="yes"
        [ "$has_nvidia" = "yes" ] || echo "WARNING: no NVIDIA graphics card found; installing the GPU version anyway."
    elif [ "$choice" = "cpu" ]; then
        use_gpu="no"
    elif [ "$has_nvidia" = "yes" ]; then
        echo "An NVIDIA graphics card was found."
        while true; do
            read -r -p "Install the GPU version (about 2.5 GB, much faster) or the CPU version (about 200 MB)? [G/c] " answer
            case "$(echo "$answer" | tr '[:upper:]' '[:lower:]')" in
                ""|g|gpu) use_gpu="yes"; break ;;
                c|cpu) use_gpu="no"; break ;;
            esac
        done
    else
        echo "No NVIDIA graphics card found: installing the CPU version."
        use_gpu="no"
    fi
    # "auto" picks the CUDA build that matches the installed NVIDIA driver.
    if [ "$use_gpu" = "yes" ]; then backend="auto"; else backend="cpu"; fi
fi

# ----------------------------------------------------------------- 3. install with the locked versions
# uv tool install reads only pyproject.toml, so the exact versions from uv.lock are
# passed as constraints.
constraints="$(mktemp)"
trap 'rm -f "$constraints"' EXIT
uv export --project "$REPO" --frozen --no-hashes --no-dev --no-emit-project --quiet -o "$constraints"

case "$use_gpu" in
    yes) label="GPU" ;;
    no) label="CPU" ;;
    *) label="standard" ;;
esac
echo "Installing DinoDedupe ($label version). This can take a few minutes..."
if [ -n "$backend" ]; then
    uv tool install --python 3.12 --torch-backend "$backend" --constraints "$constraints" --reinstall "$REPO"
else
    uv tool install --python 3.12 --constraints "$constraints" --reinstall "$REPO"
fi

# ----------------------------------------------------------------- 4. make `dinodedupe` available
tool_bin="$(uv tool dir --bin)"
uv tool update-shell --quiet || true   # adds tool_bin to PATH in your shell's startup file
case ":$PATH:" in
    *":$tool_bin:"*) ;;
    *) export PATH="$tool_bin:$PATH" ;;
esac

# ----------------------------------------------------------------- 5. check the install
# Save the whole output first: grep -m1 stops reading early, which can make dinodedupe fail.
version_output="$("$tool_bin/dinodedupe" --version)"
version="$(echo "$version_output" | grep -m1 "^dinodedupe ")"
status_output="$("$tool_bin/dinodedupe" status || true)"
device_line="$(echo "$status_output" | grep -m1 "Embedding device" || true)"
echo
echo "Installed: $version"
echo
echo "$device_line"
if [ "$use_gpu" = "yes" ] && echo "$device_line" | grep -q "CPU"; then
    echo
    echo "WARNING: the GPU version is installed, but the graphics card can't be used, so DinoDedupe"
    echo "will run on the CPU. Update the NVIDIA driver, or install the CPU version: bash install.sh --cpu"
fi

# ----------------------------------------------------------------- 6. next steps
if [ "$(uname -s)" = "Darwin" ]; then data_dir="$HOME/Library/Application Support/DinoDedupe"
else data_dir="${XDG_DATA_HOME:-$HOME/.local/share}/dinodedupe"; fi
# Spacing like the program itself: one empty line between points, two between topics.
echo
echo
echo "Done. If 'dinodedupe' is not found, open a new terminal. A terminal inside an editor"
echo "such as VS Code only finds it after the editor is closed completely and opened again."
echo
echo "Then run for example:"
echo "    dinodedupe process \"/path/to/your/photos\""
echo "    dinodedupe review"
echo
echo "Help on every command: dinodedupe --help"
echo
echo
if [ "$(uname -s)" != "Darwin" ]; then
    echo "Switch between the GPU and CPU version: run this installer again with --gpu or --cpu."
    echo
fi
echo "Uninstall: uv tool uninstall dinodedupe, then delete \"$data_dir\""
echo "(that folder holds the downloaded models and what DinoDedupe stored about your photo folders)."
echo
