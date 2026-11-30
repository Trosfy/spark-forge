# Model registry. A profile (models/<name>.json) maps a model to a family (its graph),
# shared weights/params, and a `quants` map whose entries each override the weights that
# change for one quantization (often just the diffusion file). Add a quant = an entry;
# add a model = a profile JSON; add an architecture = a family builder in FAMILIES below.
import json
import os

import acestep_graph
import flux2_graph
import flux2klein_graph
import flux3klein_graph
import hunyuan_graph
import krea2_graph
import minimaxmusic3_graph
import ming3_tts_graph
import pixal3d_graph
import qwen_image_graph
import stableaudio3_graph
import trellis2_graph
import wan5b_graph
import wan_graph
import zimage_graph

_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "models")

# family -> graph builder(prompt, seed, prefix, params)
FAMILIES = {
    "flux2": flux2_graph.build,
    "flux2_klein": flux2klein_graph.build,
    "flux3_klein": flux3klein_graph.build,
    "z_image": zimage_graph.build,
    "krea2": krea2_graph.build,
    "qwen_image": qwen_image_graph.build,
    "ace_step": acestep_graph.build,
    "stable_audio_3": stableaudio3_graph.build,
    "minimax_music3": minimaxmusic3_graph.build,
    "wan_video": wan_graph.build,
    "wan_ti2v": wan5b_graph.build,
    "hunyuan_video": hunyuan_graph.build,
    "trellis2": trellis2_graph.build,
    "pixal3d": pixal3d_graph.build,
    "ming3_tts": ming3_tts_graph.build,
}
# non-image families, so each CLI handles (and lists) only its own modality
AUDIO_FAMILIES = {"ace_step", "stable_audio_3", "minimax_music3"}
VIDEO_FAMILIES = {"wan_video", "wan_ti2v", "hunyuan_video"}
MESH_FAMILIES = {"trellis2", "pixal3d"}
# speech families have the modality audio, and only the speech command accepts them
SPEECH_FAMILIES = {"ming3_tts"}


def modality_of(profile):
    family = profile.get("family")
    if family in AUDIO_FAMILIES or family in SPEECH_FAMILIES:
        return "audio"
    if family in VIDEO_FAMILIES:
        return "video"
    if family in MESH_FAMILIES:
        return "3d"
    return "image"


# what runs the profiles of each modality
GENERATORS = {"image": "gen_image.py", "audio": "gen_audio.py", "video": "gen_video.py", "3d": "the forge mesh command"}


def wrong_modality_message(name, modality):
    return f"'{name}' has modality {modality}, use {GENERATORS[modality]}"


def available():
    try:
        return sorted(f[:-5] for f in os.listdir(_DIR) if f.endswith(".json"))
    except FileNotFoundError:
        return []


def load_profile(name):
    path = os.path.join(_DIR, name + ".json")
    if not os.path.isfile(path):
        raise SystemExit(f"unknown model '{name}'. available: {', '.join(available()) or '(none)'}")
    with open(path) as fh:
        profile = json.load(fh)
    if profile.get("family") not in FAMILIES:
        raise SystemExit(f"model '{name}': unknown family '{profile.get('family')}' (have: {', '.join(FAMILIES)})")
    return profile


def quants_of(profile):
    return sorted(profile.get("quants", {}))


def effective_quant(profile, quant=None):
    quants = profile.get("quants")
    if not quants:
        if quant:
            raise SystemExit("model has no quant variants; drop --quant")
        return None
    name = quant or profile.get("default_quant")
    if not name and len(quants) == 1:
        name = next(iter(quants))
    if not name:
        raise SystemExit(f"model has multiple quants ({', '.join(sorted(quants))}); pass --quant")
    if name not in quants:
        raise SystemExit(f"unknown quant '{name}'. available: {', '.join(sorted(quants))}")
    return name


def resolve_params(profile, quant=None):
    params = {k: v for k, v in profile.items() if k not in ("quants", "default_quant")}
    name = effective_quant(profile, quant)
    if name:
        params.update(profile["quants"][name])
    return params


def build(profile, prompt, seed, prefix, overrides, quant=None):
    params = resolve_params(profile, quant)
    for key, val in overrides.items():
        if val is not None:
            params[key] = val
    return FAMILIES[profile["family"]](prompt, seed, prefix, params)
