# Builds the Stable Audio 3 Small-SFX text-to-audio ComfyUI graph: the medium template
# without its prompt upsampler. `prompt` goes straight to the positive text encode. A peak limit sits between the
# decode and the MP3 save.
import graph_util


def build(prompt, seed, prefix, params):
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": params["checkpoint"]}},
        "2": {"class_type": "CLIPLoader", "inputs": {
            "clip_name": params["clip"], "type": "stable_audio", "device": "default"}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": prompt}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": ""}},
        "5": {"class_type": "EmptyLatentAudio", "inputs": {"seconds": float(params["duration"]), "batch_size": 1}},
        "6": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["3", 0], "negative": ["4", 0], "latent_image": ["5", 0],
            "seed": seed, "steps": params["steps"], "cfg": params["cfg"],
            "sampler_name": params["sampler"], "scheduler": params["scheduler"], "denoise": 1.0}},
        "7": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
        **graph_util.peak_limit(["7", 0], "9", "10"),
        "8": {"class_type": "SaveAudioMP3", "inputs": {
            "filename_prefix": prefix, "audio": ["10", 0], "quality": params.get("quality", "V0")}},
    }
