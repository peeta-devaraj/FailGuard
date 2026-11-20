#!/usr/bin/env bash
set -euo pipefail

setup_dir="$HOME/.local/share/failguard-setup"
mkdir -p "$setup_dir"
uv_bin="$setup_dir/tooling/bin/uv"
if [ ! -x "$uv_bin" ]; then
  python3 -m pip --isolated install --disable-pip-version-check --no-cache-dir \
    --target "$setup_dir/tooling" uv==0.12.3
fi
export UV_CACHE_DIR="$setup_dir/cache" UV_HTTP_TIMEOUT=120 UV_HTTP_RETRIES=4
if [ ! -x "$setup_dir/venv/bin/python" ]; then
  "$uv_bin" venv --python /usr/bin/python3 "$setup_dir/venv"
fi
workspace_root="$(cd "$(dirname "$0")/.." && pwd)"
"$uv_bin" pip install --python "$setup_dir/venv/bin/python" \
  --index https://download.pytorch.org/whl/cpu \
  --find-links "$workspace_root/.setup/wheelhouse" \
  --find-links "$workspace_root/.setup/linux-wheelhouse" \
  --requirements "$workspace_root/scripts/requirements-wsl.txt"
"$setup_dir/venv/bin/python" -c 'import mplib, torch, sapien; print("Motion planner available with Torch", torch.__version__)'
