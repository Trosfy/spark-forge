# Third-party components & model licenses

This repository contains **code only**. It does **not** include or distribute any
model weights. To use it you download models from their upstream sources, and you
must accept their licenses — **several are non-commercial**.

| Component | Source | License | Notes |
|---|---|---|---|
| FLUX.2-dev | black-forest-labs (Hugging Face) | FLUX.2-dev Non-Commercial License | Review current terms before any commercial use. |
| FLUX 3 Image Klein | black-forest-labs (Hugging Face, `black-forest-labs/flux-3-image-klein`) | FLUX Kommunity License v1.0 | Commercial use of outputs only as a Qualifying User; see [LICENSE.md](https://huggingface.co/black-forest-labs/flux-3-image-klein/blob/main/LICENSE.md). forge cannot check that condition, so it treats the model as non-commercial and runs it only with `--allow-non-commercial`. |
| ACE-Step 1.5 | ACE-Step (`ACE-Step/Ace-Step1.5`) | MIT | Read in the upstream LICENSE file. Runs without a flag. |
| MiniMax-Music3 | MiniMax (`MiniMaxAI/MiniMax-Music3`) | MiniMax-Music3 Community License | Display "MiniMax-Music3" in a commercial product's interface, get written authorisation above US$20M yearly revenue, and keep safeguards when third parties generate. See the [LICENSE](https://huggingface.co/MiniMaxAI/MiniMax-Music3/blob/main/LICENSE). forge cannot check these, so it treats the model as non-commercial and runs it only with `--allow-non-commercial`. |
| Stable Audio 3 Small-SFX | Stability AI (`stabilityai/stable-audio-3-small-sfx`) | Stability AI Community License, and Gemma Terms of Use for the T5Gemma text encoder | Free below US$1M yearly revenue, with registration for a commercial purpose and "Powered by Stability AI" displayed. The repository is gated, so forge could not read its licence files and marks the record unverified. forge treats the model as non-commercial and runs it only with `--allow-non-commercial`. |
| Mistral text encoder (FLUX.2) | Mistral AI | Per upstream | Bundled as the FLUX.2 text encoder. |
| Hunyuan3D-2.1 | Tencent (`Tencent-Hunyuan/Hunyuan3D-2.1`) | Tencent Hunyuan3D Community License | Review usage/territory restrictions. |
| ComfyUI | comfyanonymous | GPL-3.0 | Runs the FLUX.2 graph; not bundled here. |

NVFP4 weights are a Blackwell-specific quantization of the upstream models — the
upstream license still governs them.

You are responsible for complying with each upstream license. This repository's own
code is MIT (see `LICENSE`).
