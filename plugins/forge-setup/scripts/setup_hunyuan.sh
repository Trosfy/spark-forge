#!/usr/bin/env bash
# Provision Hunyuan3D-2.1 (image-to-3D) inside the ComfyUI container: clone the repo and
# install the Python deps. The ~7GB shape weights (tencent/Hunyuan3D-2.1) auto-download
# from Hugging Face on the first /forge:image-to-mesh run. Idempotent; re-run after a rebuild.
set -euo pipefail

# config: env > ~/.config/forge/config > /etc/forge/config
for cfg in "${FORGE_CONFIG:-}" "${XDG_CONFIG_HOME:-$HOME/.config}/forge/config" /etc/forge/config; do
  if [ -n "$cfg" ] && [ -f "$cfg" ]; then
    set -a
    # shellcheck disable=SC1090
    . "$cfg"
    set +a
    break
  fi
done

container="${FORGE_COMFY_CONTAINER:-comfyui}"
repo="${FORGE_HUNYUAN_REPO:-/root/work/Hunyuan3D-2.1}"
cache="${FORGE_HY3D_CACHE:-/root/.cache/hy3dgen}"
upstream="https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1.git"
work="$(dirname "$repo")"

docker exec "$container" true 2>/dev/null || {
  echo "ComfyUI container '$container' not available" >&2
  exit 1
}

if docker exec "$container" test -d "$repo/hy3dshape"; then
  echo "Hunyuan3D already present: $container:$repo"
else
  echo "cloning Hunyuan3D-2.1 -> $container:$repo"
  docker exec "$container" bash -lc "mkdir -p '$work' && git clone --depth=1 '$upstream' '$repo'"
fi

echo "installing python deps in $container ..."
docker exec "$container" pip install -q \
  diffusers trimesh pymeshlab pygltflib accelerate rembg onnxruntime omegaconf scikit-image \
  opencv-python-headless

# pymeshlab links against Qt/GL system libraries that slim ComfyUI images don't ship —
# without these, `import pymeshlab` (and its x3d io plugin) dies at runtime (libGL.so.1,
# libharfbuzz.so.0, libOpenGL.so.0) even though the pip install itself succeeds. Caught on a
# fresh container 2026-07-05 — the full set below was reached by fixing each missing lib in turn.
echo "installing system libs (pymeshlab runtime) in $container ..."
docker exec "$container" bash -lc \
  "apt-get update -qq && apt-get install -y -qq libgl1 libglib2.0-0 libharfbuzz0b libfontconfig1 libxkbcommon0 libdbus-1-3 libopengl0 libegl1"

# gen_model.py's provisioning preflight checks BOTH the repo and this cache dir, but the dir is
# only created by the first successful weight download — on a fresh container that's a
# chicken-and-egg deadlock (preflight refuses, so the first run never happens). Create it here.
docker exec "$container" mkdir -p "$cache"

echo "Hunyuan3D ready in $container. Shape weights (~7GB) auto-download to $cache on the first /forge:image-to-mesh run."
