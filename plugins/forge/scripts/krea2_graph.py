# Builds the Krea 2 (Turbo) ComfyUI graph (official krea2 native template).
# Krea 2 is a 12B DiT that pairs a Qwen3-VL text encoder (loaded via the "krea2" CLIP type)
# with the qwen_image VAE. Turbo is an 8-step distilled model: cfg 1, er_sde/simple, a zeroed
# negative, and NO model-sampling shift node -- the sampler consumes the diffusion model directly.
import graph_util


def build(prompt, seed, prefix, params):
    return {
        "1": graph_util.unet_loader(params["unet"]),
        "2": {"class_type": "CLIPLoader", "inputs": {
            "clip_name": params["clip"], "type": params.get("clip_type", "krea2"), "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": params["vae"]}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
        "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}},
        "6": {"class_type": "EmptyLatentImage", "inputs": {
            "width": params["width"], "height": params["height"], "batch_size": 1}},
        "7": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["6", 0],
            "seed": seed, "steps": params.get("steps", 8), "cfg": params.get("cfg", 1.0),
            "sampler_name": params.get("sampler", "er_sde"),
            "scheduler": params.get("scheduler", "simple"), "denoise": 1.0}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix, "images": ["8", 0]}},
    }
