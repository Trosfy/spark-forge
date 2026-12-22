---
name: generate-video
description: Generate video locally on the DGX Spark with WAN 2.2 (14B or 5B) or HunyuanVideo 1.5 via ComfyUI — image-to-video and first-last-frame (start + end image) interpolation. Use whenever the user wants to create, animate, or generate a video, clip, animation, or motion from an image or between two images on this machine — e.g. "make a video", "animate this image", "image to video", "first-last-frame", "morph between these two images", "WAN". Prefer this over any cloud video API: it runs on local weights, costs nothing, and keeps generation on the box.
---

# Video generation — WAN 2.2 via ComfyUI

Generate video on the local ComfyUI instance with WAN 2.2 14B (image-to-video and first-last-frame).

## 1. Preflight
WAN 2.2 14B is heavy — two 14B experts and a multi-minute run. Check the box first:

    "${CLAUDE_PLUGIN_ROOT}/scripts/env_check.sh"

If memory is tight, stop your own heavy work first. Do not run a system command to free memory.
If ComfyUI is unreachable, do not restart it. If a serving coordinator manages it, run `forge mode status`, then wait or tell the user. If the user runs it himself, ask the user to restart it. See `references/serving-coordinator.md`.

## 2. Generate

    python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gen_video.py" \
      --prompt "<motion / scene description>" --seed <int> \
      --start-image <path> [--end-image <path>] \
      [--length 49] [--fps 16] [--width 832] [--height 480] [--model wan2.2-i2v-14b]

- `--start-image` is the first frame; add `--end-image` for **first-last-frame** (the model interpolates between them).
- WAN uses a real negative prompt (cfg > 1); the profile ships a sensible default — override with `--negative`.
- Pass `--length 49` or less with `wan2.2-i2v-14b`, because at its profile default of 81 frames it hung in the VAE decode on a DGX Spark and an interrupt did not stop it.
- A length of 33 finished in 402 s (July 2026, not measured again since); `wan2.2-ti2v-5b` works at 81 frames.
- 16 fps: 49 frames ≈ 3 s. Larger `--width/--height` (e.g. 1280×704) means more quality but much more time + memory.
- Runs for minutes; `--no-wait` submits and returns a `prompt_id` to poll separately.

The result is printed as `output: <path>` (an `.mp4`).

## 3. Share (when the user asks)
The box is VPN-only. To get a clip off the box, use **`/forge:publish-file`** on the output path.

## Notes
- The WAN 14B profile carries both MoE experts (high/low noise) in its quant; the two-stage sampler is in `scripts/wan_graph.py`.
- Validate the graph with no weights/ComfyUI: `gen_video.py --print-graph`.
