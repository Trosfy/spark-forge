# FLUX 3 Image Klein ComfyUI graph

`flux3klein_graph.py` builds the official `image_flux3_klein_distilled` templates as a ComfyUI API graph, without the prompt upsampler:

```
UNETLoader ─────────────────────────────── model ────┐
CLIPLoader(flux3) ─ CLIPTextEncode(prompt) ─ positive ┤
                 └─ CLIPTextEncode("") ───── negative ┤  KSampler ─ VAEDecode ─ SaveImage
EmptyFlux2LatentImage(w,h) ──────────────── latent ───┘
VAELoader ───────────────────────────────── vae for VAEDecode
```

With a reference image the graph edits it:

- `LoadImage` feeds `ReferenceMultiLatent`, which scales the image to 1.0 megapixel (aspect kept), encodes it and appends it to the positive and negative conditioning. `KSampler` takes both from this node.
- The negative is `ConditioningZeroOut` of the positive.
- The output size comes from `width` and `height`, not from the reference. The text encoder never sees the reference.
- The graph takes one reference image.

Notes:

- The model is distilled and the graph has no guidance node. The profile sets steps, cfg, sampler and scheduler.
- There is no negative prompt. Phrase exclusions as positive words.
- The weight file names come from the model profile (`models/flux3-klein.json`) and must exist in ComfyUI's `diffusion_models/`, `text_encoders/` and `vae/` dirs.
