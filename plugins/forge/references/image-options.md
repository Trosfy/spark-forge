# Image options and the direct script

## Options of `forge image`

- `--model` selects a profile from `models/`. The default is `FORGE_MODEL`, which is `flux3-klein`. `--quant` selects a quant. Each profile holds its weights and default parameters. The flags override them.
- `flux3-klein` receives the prompt as written. Write a complete scene caption: subject, setting, light, style, composition.
- FLUX.2 is guidance-distilled, and `flux3-klein` runs at a fixed cfg. Neither takes a negative prompt. Phrase exclusions as positive words.
- Only the FLUX.2 profiles (`flux2-dev`, `flux2-klein`) read `--guidance`. Only `flux2-dev` reads `--lora <file>`. Other profiles ignore both.
- `--ref <image>` conditions the model on a reference image. `flux2-dev` takes several, and you repeat the flag. `flux3-klein` takes exactly one (image edit, the reference is scaled to 1 megapixel). The command refuses a reference for any other model with `reference_unsupported`.
- The seed is explicit and required. Reuse it to reproduce a result. Change it to explore.

## Direct script, for a ComfyUI that the user runs himself

    "${CLAUDE_PLUGIN_ROOT}/scripts/env_check.sh"
    python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gen_image.py" --prompt "<prompt>" --seed <int> \
      [--model <name>] [--width <n>] [--height <n>] [--steps <n>] [--guidance <x>] [--ref <image> ...] [--prefix forge/image]

The script has no licence check, no job id and no fetch. Read the licence record yourself, and take the SHA-256 of the output file. It prints each result as `output: <path>`. `--list-models` lists the profiles. `--print-graph` builds the graph with no ComfyUI.

`env_check.sh` belongs to this path only. If it reports that ComfyUI is unreachable or that a CUDA context is stale, ask the user to restart ComfyUI. Do not restart it yourself.
