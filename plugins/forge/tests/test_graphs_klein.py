#!/usr/bin/env python3
"""The FLUX 3 Image Klein graphs: the frozen text-to-image and edit contracts, built from the real profile."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import forge_config  # noqa: E402
import model_registry  # noqa: E402

PROFILE = "flux3-klein"
SEED = 2 ** 63
TEXT_TO_IMAGE = {
    "1": {"class_type": "UNETLoader", "inputs": {
        "unet_name": "flux3-image-klein-bf16.safetensors", "weight_dtype": "default"}},
    "2": {"class_type": "CLIPLoader", "inputs": {
        "clip_name": "qwen3vl_4b_bf16.safetensors", "type": "flux3", "device": "default"}},
    "3": {"class_type": "VAELoader", "inputs": {"vae_name": "flux3-klein-vae.safetensors"}},
    "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": "a lighthouse at dusk"}},
    "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": ""}},
    "6": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": 1024, "height": 1024, "batch_size": 1}},
    "7": {"class_type": "KSampler", "inputs": {
        "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["6", 0],
        "seed": SEED, "steps": 16, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
    "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
    "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": "forge/test"}},
}
SEED_SLOT_INPUTS = {"model", "positive", "negative", "latent_image", "seed", "steps", "cfg", "sampler_name",
                    "scheduler", "denoise"}


def build(prompt="a lighthouse at dusk", seed=SEED, **overrides):
    profile = model_registry.load_profile(PROFILE)
    return model_registry.build(profile, prompt, seed, "forge/test", overrides, quant="bf16")


def edit_contract(width, height, reference):
    graph = copy.deepcopy(TEXT_TO_IMAGE)
    graph["5"] = {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}}
    graph["6"]["inputs"].update({"width": width, "height": height})
    graph["7"]["inputs"].update({"positive": ["11", 0], "negative": ["11", 1]})
    graph["10"] = {"class_type": "LoadImage", "inputs": {"image": reference}}
    graph["11"] = {"class_type": "ReferenceMultiLatent", "inputs": {
        "positive": ["4", 0], "negative": ["5", 0], "vae": ["3", 0],
        "resolution": "resize", "resolution.megapixels": 1.0, "images.image0": ["10", 0]}}
    return graph


class KleinGraphTest(unittest.TestCase):
    def test_text_to_image_is_the_frozen_contract(self):
        self.assertEqual(build(ref_images=[]), TEXT_TO_IMAGE)

    def test_edit_takes_its_latent_from_the_configured_size_and_one_reference_at_one_megapixel(self):
        graph = build(width=1248, height=832, ref_images=["upload.png"])
        self.assertEqual(graph, edit_contract(1248, 832, "upload.png"))

    def test_more_than_one_reference_is_refused(self):
        with self.assertRaises(SystemExit):
            build(ref_images=["a.png", "b.png"])

    def test_only_the_prompt_and_seed_slots_vary_in_both_kinds(self):
        for references in ([], ["upload.png"]):
            with self.subTest(references=references):
                first, second = build(ref_images=references), build("a red kite", 7, ref_images=references)
                self.assertEqual(set(first["7"]["inputs"]), SEED_SLOT_INPUTS)
                self.assertEqual(set(first["4"]["inputs"]), {"text", "clip"})
                second["4"]["inputs"]["text"], second["7"]["inputs"]["seed"] = "a lighthouse at dusk", SEED
                self.assertEqual(first, second)

    def test_the_default_image_model_is_klein(self):
        profile = model_registry.load_profile(forge_config._DEFAULTS["FORGE_MODEL"])
        self.assertEqual((profile["family"], model_registry.modality_of(profile)), ("flux3_klein", "image"))


if __name__ == "__main__":
    unittest.main()
