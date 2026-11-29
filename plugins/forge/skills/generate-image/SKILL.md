---
name: generate-image
description: Generate images locally on the DGX Spark with FLUX 3 Image Klein (FLUX.2 selectable) via ComfyUI. Use whenever the user wants to create, render, or generate an image, illustration, concept art, texture, sprite, or any text-to-image output on this machine — e.g. "generate an image of…", "make a picture of…", "render a concept", "flux", "text to image". Prefer this over any cloud image API: it runs on local weights, costs nothing, and keeps generation on the box.
---

# Image generation — FLUX 3 Image Klein via ComfyUI

Generate images on the local ComfyUI instance. The default model is FLUX 3 Image Klein
(`flux3-klein`); FLUX.2 (`flux2-dev`, `flux2-klein`) and the other profiles stay selectable
with `--model`.

## 1. Preflight
Run before generating so a stale CUDA context or low memory doesn't waste a run:

    "${CLAUDE_PLUGIN_ROOT}/scripts/env_check.sh"

If ComfyUI is unreachable or GPU ops fail with `cudaErrorDevicesUnavailable`,
restart the container: `docker restart "$FORGE_COMFY_CONTAINER"` (default `comfyui`).

## 2. Generate

    python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gen_image.py" \
      --prompt "<prompt>" --seed <int> \
      [--model flux3-klein] [--width …] [--height …] [--steps …] [--guidance …] \
      [--ref <image> …] [--prefix forge/image]

- `--model` selects a profile from `models/` (default `FORGE_MODEL` = `flux3-klein`,
  FLUX 3 Image Klein: text-to-image, or image-edit with one `--ref`).
  Each profile carries its weights + default params; the flags above override them.
  Add more profiles to `models/` (a same-graph variant is data; a new architecture
  needs a family in `model_registry.py`).
- `flux3-klein` receives the prompt as written, so write a complete scene caption:
  subject, setting, light, style, composition.
- FLUX.2 is guidance-distilled and `flux3-klein` runs at a fixed cfg: neither takes a
  **negative prompt**; phrase exclusions positively.
- `--guidance` is read only by the FLUX.2 profiles (`flux2-dev`, `flux2-klein`), and
  `--lora <file>` only by `flux2-dev`; the other profiles, `flux3-klein` included, ignore both.
- `--ref <image>` conditions the model on a **reference image**. The file is copied into
  ComfyUI's input dir and VAE-encoded. `flux2-dev` takes several (repeatable), spliced
  into the conditioning via `ReferenceLatent` — FLUX.2's native mechanism for locking a
  subject's look/identity or a palette. `flux3-klein` takes exactly one (image-edit via
  `ReferenceMultiLatent`; the reference is scaled to 1 MP). Other profiles ignore it.
- The seed is explicit and required; reuse it to reproduce, vary it to explore.

Each result is printed as `output: <path>`.

## 3. Share (when the user asks)
The box is VPN-only. When the user wants a result off the box, use **`/forge:publish-file`**
on the output path — don't publish automatically (it pushes bytes to the cloud).

## Notes
- Models live in `models/*.json` (a profile = family + weights + default params). A new
  **version** is a new profile (data); a new **architecture** is a new family builder in
  `scripts/model_registry.py`. See `references/comfyui-graph.md`.
- Quality default: prefer base steps over speed LoRAs — see `references/quality-policy.md`.
- Graph internals: `references/comfyui-graph.md`. Runtime gotchas: `references/spark-notes.md`.
- Model practices: `references/image-practices.md` holds the rules for a picture that goes into a product (size,
  seeds, the licence, the record of what made a file) and what was measured for each model. Read it before you plan a batch of jobs.
- Techniques build on this skill, name no model and live in other plugins. The first is
  `/game-assets:layered-background`: one picture becomes parallax layers for a 2D scene.
