# Builds the MiniMax Music 3 text-to-music ComfyUI graph. The template's seed node is a
# frontend node, so the seed goes into both the text encoder and the sampler. The decode
# is always the tiled one: an untiled decode of a long song does not fit in memory. A peak limit sits between the
# decode and the MP3 save.
import graph_util


def build(prompt, seed, prefix, params):
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": params["unet"], "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {
            "clip_name": params["clip"], "type": "minimax", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": params["vae"]}},
        "4": {"class_type": "MiniMaxMusic3TextEncode", "inputs": {
            "clip": ["2", 0], "caption": prompt, "lyrics": params.get("lyrics", ""), "seed": seed,
            "max_duration": params["duration"], "cfg_scale": params["cfg_scale"], "top_k": params["top_k"]}},
        "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}},
        "6": {"class_type": "EmptyMiniMaxMusic3LatentAudio", "inputs": {"seconds": ["4", 1], "batch_size": 1}},
        "7": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["6", 0],
            "seed": seed, "steps": params["steps"], "cfg": params["cfg"],
            "sampler_name": params["sampler"], "scheduler": params["scheduler"], "denoise": 1.0}},
        "8": {"class_type": "VAEDecodeAudioTiled", "inputs": {
            "samples": ["7", 0], "vae": ["3", 0],
            "tile_size": params["tile_size"], "overlap": params["overlap"]}},
        **graph_util.peak_limit(["8", 0], "10", "11"),
        "9": {"class_type": "SaveAudioMP3", "inputs": {
            "filename_prefix": prefix, "audio": ["11", 0], "quality": params.get("quality", "V0")}},
    }
