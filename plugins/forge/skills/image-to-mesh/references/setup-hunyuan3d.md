Read this file when `gen_model.py` reports that Hunyuan3D-2.1 is not installed in the ComfyUI container, or after the container is rebuilt.

# Set up Hunyuan3D-2.1 (image-to-3D)

`/forge:image-to-mesh` runs Hunyuan3D-2.1 inside the ComfyUI container. This installs it there
(clone + Python deps). The ~7 GB shape weights download from Hugging Face on the first
`/forge:image-to-mesh` run.

## Run

Run this from a checkout of the repo. The script belongs to the `forge-setup` plugin.

    plugins/forge-setup/scripts/setup_hunyuan.sh

Idempotent — skips the clone if already present, and safe to re-run after a container
rebuild.

## Config (env or forge config)
- `FORGE_COMFY_CONTAINER` (default `comfyui`) — the container to install into.
- `FORGE_HUNYUAN_REPO` (default `/root/work/Hunyuan3D-2.1`) and `FORGE_HY3D_CACHE`
  (default `/root/.cache/hy3dgen`).

## Notes
- Requires the ComfyUI container running + internet access (clone + weight download).
- **Durability:** the repo and weight cache live in the container's writable layer, so a
  `docker rm`/recreate wipes them — just re-run this. To persist, bind-mount those paths.
- FLUX.2 image weights are separate — those come with your ComfyUI install (see
  `setup/models.manifest`), not this file.
