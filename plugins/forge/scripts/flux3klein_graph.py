# Builds the FLUX 3 Image Klein (distilled) ComfyUI graph: the official
# image_flux3_klein_distilled_t2i and _image_edit templates (workflow_templates v0.11.111)
# with the prompt upsampler removed. Distilled Klein samples 16 steps at cfg 1.0 with
# euler/simple and has no guidance node. The Qwen3-VL encoder loads via the "flux3" CLIP type.
# params carries unet, clip, vae, width, height, steps, cfg, sampler, scheduler and optional
# ref_images (at most one filename in ComfyUI's input dir). With a reference the graph edits:
# ReferenceMultiLatent scales the image to 1.0 megapixel (aspect kept), VAE-encodes it and
# appends it to the positive and negative conditioning. The reference never reaches the text
# encoder, and the output size still comes from width/height, not from the reference.
import graph_util

REFERENCE_MEGAPIXELS = 1.0


def build(prompt, seed, prefix, params):
    references = params.get("ref_images") or []
    if len(references) > 1:
        raise SystemExit(f"flux3_klein edits with one reference image, not {len(references)}")
    graph = {
        "1": graph_util.unet_loader(params["unet"]),
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": params["clip"], "type": "flux3", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": params["vae"]}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["2", 0]}},
        "6": {"class_type": "EmptyFlux2LatentImage", "inputs": {
            "width": params["width"], "height": params["height"], "batch_size": 1}},
        "7": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["6", 0],
            "seed": seed, "steps": params["steps"], "cfg": params["cfg"], "sampler_name": params["sampler"],
            "scheduler": params["scheduler"], "denoise": 1.0}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix, "images": ["8", 0]}},
    }
    if references:
        _condition_on_reference(graph, references[0])
    return graph


def _condition_on_reference(graph, image):
    # The edit template zeroes the positive for its negative instead of encoding empty text.
    graph["5"] = {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}}
    graph["10"] = {"class_type": "LoadImage", "inputs": {"image": image}}
    graph["11"] = {"class_type": "ReferenceMultiLatent", "inputs": {
        "positive": ["4", 0], "negative": ["5", 0], "vae": ["3", 0],
        "resolution": "resize", "resolution.megapixels": REFERENCE_MEGAPIXELS, "images.image0": ["10", 0]}}
    graph["7"]["inputs"].update({"positive": ["11", 0], "negative": ["11", 1]})
