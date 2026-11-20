#!/usr/bin/env bash
set -euo pipefail

setup_dir="$HOME/.local/share/failguard-setup"
runtime="$setup_dir/vulkan/root"
export LD_LIBRARY_PATH="$runtime/usr/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH:-}"
export VK_ICD_FILENAMES="$runtime/usr/share/vulkan/icd.d/lvp_icd.x86_64.json"
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/tmp}"
workspace_root="$(cd "$(dirname "$0")/.." && pwd)"
export PYTHONPATH="$workspace_root/src${PYTHONPATH:+:$PYTHONPATH}"
exec "$setup_dir/venv/bin/python" "$@"
