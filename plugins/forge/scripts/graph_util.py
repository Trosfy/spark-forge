# Shared ComfyUI graph helpers.


def unet_loader(unet, dtype="default"):
    # GGUF weights need ComfyUI-GGUF's UnetLoaderGGUF, not the core UNETLoader, so the
    # loader is chosen by the quantization (file extension), not by the family.
    if unet.lower().endswith(".gguf"):
        return {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": unet}}
    return {"class_type": "UNETLoader", "inputs": {"unet_name": unet, "weight_dtype": dtype}}


# Decibels that the peak limit lowers the signal by after it bounds the peak at full scale. The MP3 encoder's
# overshoot then stays under full scale after decoding.
PEAK_HEADROOM_DB = -2


def peak_limit(source, merge_id, volume_id):
    """The two native nodes that bound the peak of the audio output `source` before an MP3 save. AudioMerge of the
    signal with itself by `mean` returns the same signal, and divides it by its peak when the peak is above 1.0.
    AudioAdjustVolume then lowers it by PEAK_HEADROOM_DB. The limited audio is output 0 of `volume_id`."""
    return {
        merge_id: {"class_type": "AudioMerge", "inputs": {"audio1": source, "audio2": source, "merge_method": "mean"}},
        volume_id: {"class_type": "AudioAdjustVolume", "inputs": {"audio": [merge_id, 0], "volume": PEAK_HEADROOM_DB}},
    }
