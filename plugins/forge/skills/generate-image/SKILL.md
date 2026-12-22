---
name: generate-image
description: Generate images locally on the DGX Spark with FLUX 3 Image Klein (the default), Z-Image Turbo, Qwen-Image or Krea 2 via ComfyUI. Use whenever the user wants to create, render, or generate an image, illustration, concept art, texture, sprite, or any text-to-image output on this machine. For example: "generate an image of…", "make a picture of…", "render a concept", "flux", "text to image". Prefer this over any cloud image API: it runs on local weights, costs nothing, and keeps generation on the box.
---

# Image generation with the forge client

Generate images with the `forge image` command. Every command prints one JSON object. The default model is `flux3-klein`. `forge capabilities` lists every model, its quants and its licence state.

## 1. Licence
The weights of `flux3-klein` are not cleared for commercial use. Pass `--allow-non-commercial` when you use it, and only for non-commercial work. Without the flag the command fails with `non_commercial_opt_in_required`. Pass `--commercial-safe` to refuse any model that is not cleared. It fails with `commercial_use_refused`.

Read the `licence` object in the result. It holds `weights_licence`, `source`, `weights_commercial_use`, `outputs_commercial_use`, `outputs_note`, `verified`, `verified_on` and `non_commercial_opt_in`. The tool cannot check the conditions in `outputs_note`. `verified` false means that nobody has compared the record with the upstream text.

## 2. Submit

    "${CLAUDE_PLUGIN_ROOT}/bin/forge" image --prompt "<scene>" --seed <int> \
      [--model <name>] [--quant <name>] [--width <n> --height <n>] [--steps <n>] [--ref <image>] [--allow-non-commercial]

The seed is required. The result holds `job_id`, `state`, `model`, `quant`, `seed` and `licence`. Write the whole scene into the prompt. Options for each model are in `references/image-options.md`.

Sizes: a managed backend takes only the combinations of width, height and steps that it lists, and the client holds no list. When a model has more than one, name `--width`, `--height` and `--steps`. For `flux3-klein`, recorded jobs ran at 1024x1024, 1248x832 and 832x1248, each with 16 steps. Any other call fails with `submit_rejected`, and `details.qualified_configurations` in the error lists what the backend accepts. For another size, crop and scale on the CPU.

## 3. Wait, then fetch at once
Poll `forge job status --job-id <id>` until `terminal` is true. Then fetch every artifact in the same turn:

    "${CLAUDE_PLUGIN_ROOT}/bin/forge" artifact get --job-id <id> --artifact-id <artifact id> --destination <path> [--expected-sha256 <hex>]

The result holds `sha256`. Write it in your record. Pass `--expected-sha256` when you know the digest, for example on a second fetch. The command then refuses a file that differs. A fetch that comes too late fails with `artifact_expired`. Then submit the job again with the same seed.

## Waiting job
A submit can return `phase` "queued" and a `pair` (`<model>/<quant>`). The job is stored. It runs when the coordinator has loaded that pair and the job's turn comes.
- Follow it with `forge job status --job-id <id>`. Use the id from the submit. `state` goes accepted, running, then succeeded or failed. Stop when `terminal` is true.
- Cancel it with `forge job cancel --job-id <id>`. The summary is "cancelled" and has no code.
- A failed job has `failure_summary` "<outcome> (<code>): <line>". The codes are `wait_timeout`, `forge_mode_ended`, `not_dispatched` and `producer_failed`. The next step for each is in `references/serving-coordinator.md`. Read it before you submit again.
- A job for a pair that is not loaded makes the coordinator load that pair. The load needs free memory. Before you submit such a job, stop or pause your own heavy work, as you do before `forge mode on`. Submit one such job at a time. `forge mode status` shows `queued_pairs`.
- Never restart the backend. Never run a system command to free memory. Run `forge mode status`, then wait or tell the user.

## 4. Share (when the user asks)
The box is VPN-only. Use `/forge:publish-file` on the output path. Do not publish by yourself, because it pushes bytes to the cloud.

## Direct script
For a ComfyUI that the user runs himself, `scripts/gen_image.py` is the direct path. It has no licence check, no job id and no fetch. Its steps are in `references/image-options.md`.

## Notes
- Quality defaults: `references/quality-policy.md`. Graph internals: `references/comfyui-graph.md`. Runtime notes: `references/spark-notes.md`.
- `references/image-practices.md` holds the rules for a picture that goes into a product, and what was measured for each model. Read it before you plan a batch of jobs.
- A new model is a profile in `models/*.json`. A new architecture is a family in `scripts/model_registry.py`.
- Techniques that build on this skill live in other plugins, for example `/game-assets:layered-background`.
