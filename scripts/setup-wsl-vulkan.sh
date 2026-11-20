#!/usr/bin/env bash
set -euo pipefail

runtime="$HOME/.local/share/failguard-setup/vulkan"
mkdir -p "$runtime/packages" "$runtime/root"
cd "$runtime/packages"
apt-get download libvulkan1 mesa-vulkan-drivers
for package in ./*.deb; do
  dpkg-deb --extract "$package" "$runtime/root"
done

python3 - "$runtime/root" <<'PY'
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
icd = root / "usr/share/vulkan/icd.d/lvp_icd.x86_64.json"
metadata = json.loads(icd.read_text())
metadata["ICD"]["library_path"] = str(root / "usr/lib/x86_64-linux-gnu/libvulkan_lvp.so")
icd.write_text(json.dumps(metadata))
print(icd)
PY
ldd "$runtime/root/usr/lib/x86_64-linux-gnu/libvulkan_lvp.so"
