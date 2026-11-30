# Builds the Ming 3.0 TTS (0.5B) text-to-speech ComfyUI graph for the node pack ComfyUI-Ming-3-tts.
# The model loads from a folder that the pack reads (params model_folder) and is never downloaded.
# The built-in voice task speaks `prompt` in one voice of params["voices"], and the native SaveAudio node
# writes the result as FLAC. params carries model_folder, voices, optional voice (the first voice by default),
# cfg, flow_steps, sigma, temperature, max_steps and trim.


def task_inputs(voice):
    """The inputs of the `task` dynamic combo of MingGenerate: the built-in voice task and the name of its voice."""
    return {"task": "ip", "task.voice": voice}


def build(prompt, seed, prefix, params):
    voices = params["voices"]
    voice = params.get("voice") or voices[0]
    if voice not in voices:
        raise SystemExit(f"voice '{voice}' is not one of the voices of this model: {', '.join(voices)}")
    return {
        "1": {"class_type": "MingLoadModel", "inputs": {
            "model": params["model_folder"], "precision": "bf16", "device": "auto", "download_if_missing": False}},
        "2": {"class_type": "MingGenerate", "inputs": {
            "model": ["1", 0], "text": prompt, **task_inputs(voice), "seed": seed, "cfg": params["cfg"],
            "flow_steps": params["flow_steps"], "sigma": params["sigma"], "temperature": params["temperature"],
            "max_steps": params["max_steps"], "trim": params["trim"]}},
        "3": {"class_type": "SaveAudio", "inputs": {"audio": ["2", 0], "filename_prefix": prefix}},
    }
