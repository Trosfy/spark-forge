#!/usr/bin/env python3
"""The audio graphs: each built from its real profile and compared whole with the contract graph, and
each caller field shown to land in exactly the node inputs the contract names."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import graph_util  # noqa: E402
import model_registry  # noqa: E402

SEED = 2 ** 63 + 5


def peak_tail(decode, merge, volume):
    """The peak limit of the contract: the decode merged with itself by mean, then lowered by 2 dB."""
    return {merge: {"class_type": "AudioMerge", "inputs": {"audio1": [decode, 0], "audio2": [decode, 0],
                                                            "merge_method": "mean"}},
            volume: {"class_type": "AudioAdjustVolume", "inputs": {"audio": [merge, 0], "volume": -2}}}

OTHER_SEED = 12345

ACE_STEP = {
    "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "ace_step_1.5_turbo_aio.safetensors"}},
    "2": {"class_type": "TextEncodeAceStepAudio1.5", "inputs": {
        "clip": ["1", 1], "tags": "warm synth pads", "lyrics": "[Instrumental]", "seed": SEED,
        "bpm": 120, "duration": 60.0, "timesignature": "4", "language": "en", "keyscale": "C major",
        "generate_audio_codes": True, "cfg_scale": 2.0, "temperature": 0.85, "top_p": 0.9,
        "top_k": 0, "min_p": 0.0}},
    "3": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["2", 0]}},
    "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 3.0}},
    "5": {"class_type": "EmptyAceStep1.5LatentAudio", "inputs": {"seconds": 60.0, "batch_size": 1}},
    "6": {"class_type": "KSampler", "inputs": {
        "model": ["4", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["5", 0],
        "seed": SEED, "steps": 8, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
    "7": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
    **peak_tail("7", "9", "10"),
    "8": {"class_type": "SaveAudioMP3", "inputs": {"filename_prefix": "forge/test", "audio": ["10", 0], "quality": "V0"}},
}

STABLE_AUDIO_3 = {
    "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "stable_audio_3_small_sfx.safetensors"}},
    "2": {"class_type": "CLIPLoader", "inputs": {
        "clip_name": "t5gemma_b_b_ul2.safetensors", "type": "stable_audio", "device": "default"}},
    "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": "door slam"}},
    "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": ""}},
    "5": {"class_type": "EmptyLatentAudio", "inputs": {"seconds": 5.0, "batch_size": 1}},
    "6": {"class_type": "KSampler", "inputs": {
        "model": ["1", 0], "positive": ["3", 0], "negative": ["4", 0], "latent_image": ["5", 0],
        "seed": SEED, "steps": 8, "cfg": 1.0, "sampler_name": "lcm", "scheduler": "simple", "denoise": 1.0}},
    "7": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
    **peak_tail("7", "9", "10"),
    "8": {"class_type": "SaveAudioMP3", "inputs": {"filename_prefix": "forge/test", "audio": ["10", 0], "quality": "V0"}},
}

MINIMAX = {
    "1": {"class_type": "UNETLoader", "inputs": {
        "unet_name": "minimax_music3_dit_int8_convrot.safetensors", "weight_dtype": "default"}},
    "2": {"class_type": "CLIPLoader", "inputs": {
        "clip_name": "minimax_music3_text_encoder_pruned_int8_convrot.safetensors",
        "type": "minimax", "device": "default"}},
    "3": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_music3_dav.safetensors"}},
    "4": {"class_type": "MiniMaxMusic3TextEncode", "inputs": {
        "clip": ["2", 0], "caption": "lofi piano", "lyrics": "[verse]\nla la", "seed": SEED,
        "max_duration": 60, "cfg_scale": 1.7, "top_k": 50}},
    "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}},
    "6": {"class_type": "EmptyMiniMaxMusic3LatentAudio", "inputs": {"seconds": ["4", 1], "batch_size": 1}},
    "7": {"class_type": "KSampler", "inputs": {
        "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["6", 0],
        "seed": SEED, "steps": 30, "cfg": 1.7, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
    "8": {"class_type": "VAEDecodeAudioTiled", "inputs": {
        "samples": ["7", 0], "vae": ["3", 0], "tile_size": 1536, "overlap": 64}},
    **peak_tail("8", "10", "11"),
    "9": {"class_type": "SaveAudioMP3", "inputs": {"filename_prefix": "forge/test", "audio": ["11", 0], "quality": "V0"}},
}


def build(model, quant, prompt, seed=SEED, **overrides):
    profile = model_registry.load_profile(model)
    return model_registry.build(profile, prompt, seed, "forge/test", overrides, quant=quant)


def changed_inputs(before, after):
    assert before.keys() == after.keys()
    return {(node, name) for node in before for name in before[node]["inputs"]
            if before[node]["inputs"][name] != after[node]["inputs"].get(name)}


class AudioGraphTests(unittest.TestCase):
    def assert_same_graph(self, built, expected):
        self.assertEqual(built.keys(), expected.keys())
        for node in expected:
            self.assertEqual(built[node], expected[node], f"node {node}")

    def assert_field_lands_in(self, base, changed, expected_inputs):
        self.assertEqual(changed_inputs(base, changed), set(expected_inputs))
        for node in base:
            self.assertEqual(base[node]["class_type"], changed[node]["class_type"])

    def test_ace_step_graph_equals_the_contract(self):
        built = build("ace-step-1.5", "turbo-aio", "warm synth pads", lyrics="[Instrumental]", duration=60.0)
        self.assert_same_graph(built, ACE_STEP)

    def test_ace_step_fields_land_in_their_nodes(self):
        base = build("ace-step-1.5", "turbo-aio", "warm synth pads", lyrics="[Instrumental]", duration=60.0)
        self.assert_field_lands_in(base, build("ace-step-1.5", "turbo-aio", "other tags", lyrics="[Instrumental]",
                                               duration=60.0), {("2", "tags")})
        self.assert_field_lands_in(base, build("ace-step-1.5", "turbo-aio", "warm synth pads", lyrics="la",
                                               duration=60.0), {("2", "lyrics")})
        self.assert_field_lands_in(base, build("ace-step-1.5", "turbo-aio", "warm synth pads", OTHER_SEED,
                                               lyrics="[Instrumental]", duration=60.0),
                                   {("2", "seed"), ("6", "seed")})
        self.assert_field_lands_in(base, build("ace-step-1.5", "turbo-aio", "warm synth pads",
                                               lyrics="[Instrumental]", duration=120.0),
                                   {("2", "duration"), ("5", "seconds")})

    def test_stable_audio_3_graph_equals_the_contract(self):
        self.assert_same_graph(build("stable-audio-3-small-sfx", "fp32", "door slam"), STABLE_AUDIO_3)

    def test_stable_audio_3_fields_land_in_their_nodes(self):
        base = build("stable-audio-3-small-sfx", "fp32", "door slam")
        self.assert_field_lands_in(base, build("stable-audio-3-small-sfx", "fp32", "glass break"),
                                   {("3", "text")})
        self.assert_field_lands_in(base, build("stable-audio-3-small-sfx", "fp32", "door slam", OTHER_SEED),
                                   {("6", "seed")})
        self.assert_field_lands_in(base, build("stable-audio-3-small-sfx", "fp32", "door slam", duration=10.0),
                                   {("5", "seconds")})

    def test_stable_audio_3_has_no_prompt_upsampler(self):
        classes = {node["class_type"] for node in build("stable-audio-3-small-sfx", "fp32", "x").values()}
        self.assertFalse({"TextGenerate", "ComfySwitchNode"} & classes)

    def test_minimax_graph_equals_the_contract(self):
        built = build("minimax-music-3", "int8", "lofi piano", lyrics="[verse]\nla la")
        self.assert_same_graph(built, MINIMAX)

    def test_minimax_pairs_differ_only_in_unet_and_clip(self):
        base = build("minimax-music-3", "int8", "lofi piano")
        fp16 = build("minimax-music-3", "fp16-dit", "lofi piano")
        reference = build("minimax-music-3", "reference", "lofi piano")
        self.assert_field_lands_in(base, fp16, {("1", "unet_name")})
        self.assertEqual(fp16["1"]["inputs"]["unet_name"], "minimax_music3_dit_fp32.safetensors")
        self.assert_field_lands_in(base, reference, {("1", "unet_name"), ("2", "clip_name")})
        self.assertEqual(reference["2"]["inputs"]["clip_name"], "minimax_music3_text_encoder_bf16.safetensors")

    def test_minimax_fields_land_in_their_nodes(self):
        base = build("minimax-music-3", "int8", "lofi piano", lyrics="a")
        self.assert_field_lands_in(base, build("minimax-music-3", "int8", "jazz", lyrics="a"), {("4", "caption")})
        self.assert_field_lands_in(base, build("minimax-music-3", "int8", "lofi piano", lyrics="b"),
                                   {("4", "lyrics")})
        self.assert_field_lands_in(base, build("minimax-music-3", "int8", "lofi piano", OTHER_SEED, lyrics="a"),
                                   {("4", "seed"), ("7", "seed")})
        self.assert_field_lands_in(base, build("minimax-music-3", "int8", "lofi piano", lyrics="a", duration=120),
                                   {("4", "max_duration")})
        self.assert_field_lands_in(base, build("minimax-music-3", "int8", "lofi piano", lyrics="a", steps=1),
                                   {("7", "steps")})

    def test_minimax_decode_is_always_tiled(self):
        for quant in ("int8", "fp16-dit", "reference"):
            classes = [node["class_type"] for node in build("minimax-music-3", quant, "x").values()]
            self.assertIn("VAEDecodeAudioTiled", classes)
            self.assertNotIn("VAEDecodeAudio", classes)

    def test_the_peak_limit_merges_the_signal_with_itself_by_mean_and_lowers_it_by_the_named_headroom(self):
        self.assertEqual(graph_util.PEAK_HEADROOM_DB, -2)
        self.assertEqual(graph_util.peak_limit(["7", 0], "9", "10"), peak_tail("7", "9", "10"))

    def test_every_mp3_graph_saves_only_the_peak_limited_decode(self):
        tails = {("ace-step-1.5", "turbo-aio"): ("7", "VAEDecodeAudio", "9", "10", "8"),
                 ("stable-audio-3-small-sfx", "fp32"): ("7", "VAEDecodeAudio", "9", "10", "8")}
        tails.update({("minimax-music-3", quant): ("8", "VAEDecodeAudioTiled", "10", "11", "9")
                      for quant in ("int8", "fp16-dit", "reference")})
        for (name, quant), (decode, decoder, merge, volume, save) in tails.items():
            with self.subTest(pair=f"{name}/{quant}"):
                graph = build(name, quant, "a calm tune")
                self.assertEqual(graph[decode]["class_type"], decoder)
                self.assertEqual({k: graph[k] for k in (merge, volume)}, peak_tail(decode, merge, volume))
                self.assertEqual(graph[save]["class_type"], "SaveAudioMP3")
                self.assertEqual(graph[save]["inputs"]["audio"], [volume, 0])
                readers = [k for k, node in graph.items() if [decode, 0] in node["inputs"].values()]
                self.assertEqual(readers, [merge], "only the peak limit reads the decode")

    def test_audio_families_are_audio(self):
        for name in ("ace-step-1.5", "stable-audio-3-small-sfx", "minimax-music-3"):
            self.assertEqual(model_registry.modality_of(model_registry.load_profile(name)), "audio")

    def test_builders_do_not_mutate_params(self):
        profile = model_registry.load_profile("minimax-music-3")
        before = copy.deepcopy(profile)
        model_registry.build(profile, "x", 1, "forge/test", {}, quant="reference")
        self.assertEqual(profile, before)


if __name__ == "__main__":
    unittest.main()
